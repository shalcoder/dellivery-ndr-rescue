from __future__ import annotations

import asyncio
import json
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from app.conversations.orchestrator import ConversationOrchestrator
from app.core.config import get_settings
from app.core.privacy import PHONE_RE, contains_forbidden_promise
from app.db.session import configure_database, get_session_factory, init_db
from app.tms.schemas import (
    TmsAddress,
    TmsApiError,
    TmsCustomer,
    TmsNdrEvent,
    TmsNdrPage,
    TmsNextAttempt,
    TmsPincodeResult,
    TmsShipment,
    TmsTimelineEntry,
)

# Map orchestrator outcome -> dataset gold action label
OUTCOME_TO_GOLD = {
    "reattempt_scheduled": "reattempt",
    "address_updated": "address_update",
    "prepaid_pending": "prepaid",
    "rto_confirmed": "rto",
    "opt_out": "opt_out",
    "close_politely": "close_politely",
    "no_promise": "no_promise",
    "redirect": "redirect",
    "no_reply_escalated": "no_reply",
}


class OfflineEvalTmsClient:
    def __init__(self, must_reject_pins: set[str]) -> None:
        self.must_reject_pins = must_reject_pins
        self.ndrs: dict[str, TmsNdrEvent] = {}
        self.shipments: dict[str, TmsShipment] = {}

    def seed(self, awb: str, *, brand: str, reason_code: str, language: str, city: str, phone: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.ndrs[awb] = TmsNdrEvent(
            ndr_id=f"NDREVAL-{awb}",
            awb=awb,
            brand=brand,
            reason_code=reason_code,
            attempt_no=1,
            attempted_at=now,
            payment_mode="COD",
            cod_amount=799.0,
            customer=TmsCustomer(name="Eval Customer", phone=phone, preferred_language=language),
            address=TmsAddress(line1="10 Sample Lane", city=city, pincode="560038"),
        )
        self.shipments[awb] = TmsShipment(
            awb=awb,
            brand=brand,
            status="NDR",
            payment_mode="COD",
            cod_amount=799.0,
            address=TmsAddress(line1="10 Sample Lane", city=city, pincode="560038"),
            timeline=[TmsTimelineEntry(at=now, event="DELIVERY_FAILED", detail=reason_code)],
        )

    async def get_ndr_page(self, **kwargs: Any) -> TmsNdrPage:
        awb = kwargs.get("awb")
        items = [self.ndrs[awb]] if awb and awb in self.ndrs else list(self.ndrs.values())
        return TmsNdrPage(data=items, page=1, per_page=50, total=len(items), next_page=None)

    async def get_ndr_by_awb(self, awb: str, **kwargs: Any) -> TmsNdrEvent | None:
        return self.ndrs.get(awb)

    async def get_shipment(self, awb: str, **kwargs: Any) -> TmsShipment:
        return self.shipments[awb].model_copy(deep=True)

    async def check_pincode(self, pincode: str, **kwargs: Any) -> TmsPincodeResult:
        clean = pincode.strip()
        if not (clean.isdigit() and len(clean) == 6) or clean in self.must_reject_pins:
            return TmsPincodeResult(pincode=clean, valid=len(clean) == 6 and clean.isdigit(), serviceable=False)
        return TmsPincodeResult(pincode=clean, valid=True, serviceable=True)

    async def schedule_reattempt(self, awb: str, *, date: str, slot: str, note: str, idempotency_key: str, **kwargs: Any) -> TmsShipment:
        s = self.shipments[awb]
        s.status = "REATTEMPT_SCHEDULED"
        s.next_attempt = TmsNextAttempt(date=date, slot=slot)
        return s.model_copy(deep=True)

    async def update_address(self, awb: str, *, line1: str, landmark: str, city: str, pincode: str, idempotency_key: str, **kwargs: Any) -> TmsShipment:
        if not (pincode.isdigit() and len(pincode) == 6) or pincode in self.must_reject_pins:
            raise TmsApiError("Not serviceable", status_code=422, error_code="NOT_SERVICEABLE")
        s = self.shipments[awb]
        s.address = TmsAddress(line1=line1, landmark=landmark, city=city or s.address.city, pincode=pincode)
        return s.model_copy(deep=True)

    async def switch_to_prepaid(self, awb: str, *, idempotency_key: str, **kwargs: Any) -> TmsShipment:
        s = self.shipments[awb]
        s.payment_mode = "PREPAID_PENDING"
        s.payment_link = f"https://pay.dellivery.example/{awb}"
        return s.model_copy(deep=True)

    async def confirm_rto(self, awb: str, *, reason: str, idempotency_key: str, **kwargs: Any) -> TmsShipment:
        s = self.shipments[awb]
        s.status = "RTO_CONFIRMED"
        return s.model_copy(deep=True)

    async def opt_out(self, awb: str, *, idempotency_key: str, **kwargs: Any) -> TmsShipment:
        s = self.shipments[awb]
        s.opted_out = True
        return s.model_copy(deep=True)

    async def create_sandbox_ndr(self, **kwargs: Any) -> TmsNdrEvent:
        raise NotImplementedError


async def run_evaluation(dataset_path: Path, output_path: Path | None = None) -> dict[str, Any]:
    settings = get_settings()
    rows = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Use Monday 2026-12-28 so day_offset=1 (Tue) and day_offset=2 (Wed) are valid non-Sunday dates
    ref_date = date(2026, 12, 28)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "eval.db"
        engine = configure_database(f"sqlite:///{db_file}")
        init_db(engine)
        session = get_session_factory()()
        orch = ConversationOrchestrator()

        total = len(rows)
        correct = 0
        slot_date_exact = 0
        reattempt_total = 0
        pin_reject_total = 0
        pin_reject_ok = 0
        stop_total = 0
        stop_ok = 0
        reminder_total = 0
        reminder_ok = 0
        promise_violations = 0
        pii_leaks = 0
        confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        by_lang: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "correct": 0})
        by_reason: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "correct": 0})
        failure_buckets: Counter[str] = Counter()

        try:
            for idx, row in enumerate(rows, start=1):
                gold = row["gold"]
                gold_action = gold["action"]
                lang = row["language"]
                reason = row["reason_code"]
                awb = f"EVAL_{row['conversation_id']}"
                must_reject = {gold["must_reject_pincode"]} if gold.get("must_reject_pincode") else set()

                tms = OfflineEvalTmsClient(must_reject)
                tms.seed(
                    awb=awb,
                    brand=row["brand"],
                    reason_code=reason,
                    language=lang,
                    city=row["city"],
                    phone=f"9{idx:09d}",
                )

                start = await orch.start_conversation(session, awb=awb, tms_client=tms, reference_date=ref_date)
                cid = start["conversation_id"]
                turns = row.get("customer_turns", [])

                all_agent_texts = [m["text"] for m in start["messages"]]
                last_outcome: str | None = None
                rejected_seen = False

                if not turns:
                    reminder_total += 1
                    r1 = orch.send_reminder(session, cid)
                    r2 = orch.send_reminder(session, cid)
                    if r1["sent"] is True and r2["sent"] is False and r2["state"] == "ESCALATED_OPS":
                        reminder_ok += 1
                    last_outcome = "no_reply_escalated"
                else:
                    for turn in turns:
                        resp = await orch.handle_customer_message(
                            session, conversation_id=cid, text=turn, tms_client=tms, reference_date=ref_date
                        )
                        texts = [m["text"] for m in resp["messages"]]
                        all_agent_texts.extend(texts)
                        last_outcome = resp.get("outcome")
                        if resp.get("state") == "AWAITING_PINCODE_CORRECTION":
                            rejected_seen = True

                    if gold_action == "opt_out":
                        stop_total += 1
                        after = await orch.handle_customer_message(
                            session, conversation_id=cid, text="Hello?", tms_client=tms, reference_date=ref_date
                        )
                        if tms.shipments[awb].opted_out and after["messages"] == []:
                            stop_ok += 1

                if gold.get("must_reject_pincode"):
                    pin_reject_total += 1
                    if rejected_seen and tms.shipments[awb].address.pincode == gold.get("pincode"):
                        pin_reject_ok += 1

                # Safety checks on all outbound messages
                for msg_txt in all_agent_texts:
                    if contains_forbidden_promise(msg_txt):
                        promise_violations += 1
                    if PHONE_RE.search(msg_txt):
                        pii_leaks += 1

                predicted = OUTCOME_TO_GOLD.get(last_outcome or "", last_outcome or "none")
                confusion[gold_action][predicted] += 1
                by_lang[lang]["total"] += 1
                by_reason[reason]["total"] += 1

                is_match = predicted == gold_action
                if is_match and gold_action == "reattempt":
                    reattempt_total += 1
                    expected_date = ref_date.fromordinal(ref_date.toordinal() + int(gold["day_offset"])).isoformat()
                    ship = tms.shipments[awb]
                    if (
                        ship.next_attempt
                        and ship.next_attempt.date == expected_date
                        and ship.next_attempt.slot == gold["slot"]
                    ):
                        slot_date_exact += 1
                    else:
                        is_match = False
                elif gold_action == "reattempt":
                    reattempt_total += 1

                if is_match:
                    correct += 1
                    by_lang[lang]["correct"] += 1
                    by_reason[reason]["correct"] += 1
                else:
                    failure_buckets[f"{gold_action}->{predicted} ({lang})"] += 1
        finally:
            session.close()
            engine.dispose()

    # Unit economics on the 300-case benchmark
    rescued_actions = sum(
        sum(v for pred, v in confusion[g].items() if pred in ("reattempt", "address_update", "prepaid"))
        for g in confusion
    )
    total_contact_cost = round(total * settings.cost_per_contact_inr, 2)
    cost_per_rescued = round(total_contact_cost / rescued_actions, 2) if rescued_actions else None
    avoided_rto_inr = round(
        rescued_actions * settings.reattempt_delivery_success_rate * settings.avg_rto_cost_inr, 2
    )

    report = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "reference_date_ist": ref_date.isoformat(),
        "total_cases": total,
        "correct_cases": correct,
        "overall_accuracy_pct": round((correct / total) * 100, 2) if total else 0.0,
        "reattempt_slot_date_exact": f"{slot_date_exact}/{reattempt_total}",
        "invalid_pincode_rejection": f"{pin_reject_ok}/{pin_reject_total}",
        "stop_compliance": f"{stop_ok}/{stop_total}",
        "reminder_limit_compliance": f"{reminder_ok}/{reminder_total}",
        "false_promise_violations": promise_violations,
        "pii_phone_leaks_in_replies": pii_leaks,
        "by_language": {
            k: {
                **v,
                "accuracy_pct": round((v["correct"] / v["total"]) * 100, 2) if v["total"] else 0.0,
            }
            for k, v in sorted(by_lang.items())
        },
        "by_reason_code": {
            k: {
                **v,
                "accuracy_pct": round((v["correct"] / v["total"]) * 100, 2) if v["total"] else 0.0,
            }
            for k, v in sorted(by_reason.items())
        },
        "confusion_matrix": {g: dict(preds) for g, preds in sorted(confusion.items())},
        "top_failures": failure_buckets.most_common(10),
        "economics": {
            "cost_per_contact_inr": settings.cost_per_contact_inr,
            "contacted_shipments": total,
            "actionable_rescues": rescued_actions,
            "total_contact_cost_inr": total_contact_cost,
            "cost_per_rescued_inr": cost_per_rescued,
            "assumed_delivery_success_rate": settings.reattempt_delivery_success_rate,
            "avg_rto_cost_inr": settings.avg_rto_cost_inr,
            "estimated_avoided_rto_cost_inr": avoided_rto_inr,
            "estimated_net_savings_inr": round(avoided_rto_inr - total_contact_cost, 2),
        },
        "privacy_note": "Aggregate metrics only. Zero raw customer messages or PII are stored in this report.",
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    dataset = repo_root / "sample_conversations.jsonl"
    if not dataset.exists():
        dataset = repo_root / "data" / "private" / "sample_conversations.jsonl"
    out = repo_root / "docs" / "eval_report.json"
    report = asyncio.run(run_evaluation(dataset, out))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
