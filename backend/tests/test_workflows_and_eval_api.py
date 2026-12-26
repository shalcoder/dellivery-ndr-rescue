from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.conversations.orchestrator import ConversationOrchestrator
from app.core.config import get_settings
from app.db.models import Conversation, Shipment, TmsOperation
from tests.conftest import FakeTmsClient


@pytest.mark.asyncio
async def test_full_reattempt_flow_with_confirmation_and_metrics(db_session: Session, monday_ref_date: date) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVREAT01", reason_code="CUSTOMER_NOT_REACHABLE")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVREAT01", tms_client=fake, reference_date=monday_ref_date)
    cid = start["conversation_id"]
    assert cid.startswith("conv_")
    assert len(start["messages"]) == 1

    r1 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="Please deliver tomorrow evening", tms_client=fake, reference_date=monday_ref_date
    )
    assert r1["state"] == "AWAITING_CONFIRMATION"
    assert len(fake.write_calls) == 0  # NO write before customer confirmation!

    r2 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="Yes, correct", tms_client=fake, reference_date=monday_ref_date
    )
    assert r2["state"] == "RESOLVED"
    assert r2["outcome"] == "reattempt_scheduled"
    assert len(fake.write_calls) == 1
    assert fake.shipments["DLVREAT01"].status == "REATTEMPT_SCHEDULED"
    assert fake.shipments["DLVREAT01"].next_attempt.date == "2026-12-29"
    assert fake.shipments["DLVREAT01"].next_attempt.slot == "evening"


@pytest.mark.asyncio
async def test_sunday_rejection_on_saturday(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVSUN01", reason_code="FUTURE_DELIVERY_REQUESTED")
    orch = ConversationOrchestrator()
    saturday = date(2026, 12, 26)

    start = await orch.start_conversation(db_session, awb="DLVSUN01", tms_client=fake, reference_date=saturday)
    cid = start["conversation_id"]
    # Tomorrow is Sunday 2026-12-27 -> must reject!
    r1 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="Deliver tomorrow morning", tms_client=fake, reference_date=saturday
    )
    assert "Sunday" in r1["messages"][0]["text"]
    assert len(fake.write_calls) == 0


@pytest.mark.asyncio
async def test_invalid_pincode_rejected_then_corrected(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVADDR01", reason_code="ADDRESS_ISSUE")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVADDR01", tms_client=fake)
    cid = start["conversation_id"]

    r1 = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102",
        tms_client=fake,
    )
    assert r1["state"] == "AWAITING_PINCODE_CORRECTION"
    assert "41102" in r1["messages"][0]["text"]
    assert len(fake.write_calls) == 0

    r2 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="Sorry, 411021 hai", tms_client=fake
    )
    assert r2["state"] == "AWAITING_CONFIRMATION"
    assert "411021" in r2["messages"][0]["text"]

    r3 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="Haan sahi hai", tms_client=fake
    )
    assert r3["state"] == "RESOLVED"
    assert r3["outcome"] == "address_updated"
    assert fake.shipments["DLVADDR01"].address.pincode == "411021"
    assert fake.shipments["DLVADDR01"].address.landmark == "SBI ATM"


@pytest.mark.asyncio
async def test_prepaid_uses_real_tms_link(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVCOD01", reason_code="COD_NOT_READY", language="hi")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVCOD01", tms_client=fake)
    cid = start["conversation_id"]
    await orch.handle_customer_message(
        db_session, conversation_id=cid, text="नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?", tms_client=fake
    )
    r2 = await orch.handle_customer_message(
        db_session, conversation_id=cid, text="हाँ, सही है", tms_client=fake
    )
    assert r2["outcome"] == "prepaid_pending"
    assert "https://pay.dellivery.example/DLVCOD01" in r2["messages"][0]["text"]
    assert fake.shipments["DLVCOD01"].payment_mode == "PREPAID_PENDING"


@pytest.mark.asyncio
async def test_stop_opt_out_persists_and_suppresses_later_messages(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVSTOP01")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVSTOP01", tms_client=fake)
    cid = start["conversation_id"]

    r1 = await orch.handle_customer_message(db_session, conversation_id=cid, text="STOP", tms_client=fake)
    assert r1["state"] == "OPTED_OUT"
    assert len(r1["messages"]) == 1
    assert fake.shipments["DLVSTOP01"].opted_out is True

    # Any later message or reminder MUST be suppressed!
    r2 = await orch.handle_customer_message(db_session, conversation_id=cid, text="Hello?", tms_client=fake)
    assert r2["messages"] == []
    rem = orch.send_reminder(db_session, cid)
    assert rem["sent"] is False
    assert rem["reason"] == "opted_out"
    assert len(fake.write_calls) == 1  # only the opt-out call

    # New conversation on same phone/AWB must also suppress outreach!
    start2 = await orch.start_conversation(db_session, awb="DLVSTOP01", tms_client=fake)
    assert start2["opted_out"] is True
    assert start2["messages"] == []


@pytest.mark.asyncio
async def test_reminder_limit_and_human_takeover(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVREM01")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVREM01", tms_client=fake)
    cid = start["conversation_id"]

    rem1 = orch.send_reminder(db_session, cid)
    assert rem1["sent"] is True
    rem2 = orch.send_reminder(db_session, cid)
    assert rem2["sent"] is False
    assert rem2["reason"] == "reminder_limit_reached"
    assert rem2["state"] == "ESCALATED_OPS"

    # Human takeover stops bot replies until released
    orch.takeover(db_session, cid, operator="Fatima")
    r_bot_blocked = await orch.handle_customer_message(db_session, conversation_id=cid, text="Can we reschedule?", tms_client=fake)
    assert r_bot_blocked["messages"] == []
    orch.send_ops_reply(db_session, cid, operator="Fatima", text="Hi, Fatima here from Dellivery.")
    orch.release(db_session, cid, operator="Fatima")
    r_resumed = await orch.handle_customer_message(db_session, conversation_id=cid, text="Deliver in 2 days evening", tms_client=fake)
    assert len(r_resumed["messages"]) == 1


def test_eval_endpoints_exact_contract_and_flag(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Patch HttpxTmsClient used inside eval route
    from app.conversations import orchestrator as orch_mod

    fake = FakeTmsClient()
    fake.seed(awb="DLVEVAL99", language="en")

    def fake_factory(api_key: str, **kwargs: object) -> FakeTmsClient:
        return fake

    monkeypatch.setattr(orch_mod, "HttpxTmsClient", fake_factory)

    res1 = client.post(
        "/api/eval/conversations",
        json={"awb": "DLVEVAL99", "tms_api_key": "tms_eval_key_123456"},
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert set(body1.keys()) == {"conversation_id", "messages"}
    assert body1["conversation_id"].startswith("conv_")
    assert isinstance(body1["messages"], list) and "text" in body1["messages"][0]

    res2 = client.post(
        f"/api/eval/conversations/{body1['conversation_id']}/messages",
        json={"text": "I never ordered this. Cancel it."},
    )
    assert res2.status_code == 200
    body2 = res2.json()
    assert set(body2.keys()) == {"messages"}

    res3 = client.post(
        f"/api/eval/conversations/{body1['conversation_id']}/messages",
        json={"text": "Yes, correct"},
    )
    assert res3.status_code == 200
    assert fake.shipments["DLVEVAL99"].status == "RTO_CONFIRMED"

    # Metrics reflect persisted records
    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    m = metrics.json()
    assert m["contacted_count"] == 1
    assert m["rto_confirmed"] == 1
    assert m["delivered_count"] == 0

    # Health endpoint works
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Disabling eval endpoints returns 404
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "false")
    get_settings.cache_clear()
    disabled = client.post("/api/eval/conversations", json={"awb": "X", "tms_api_key": "Y"})
    assert disabled.status_code == 404
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_no_promise_abuse_and_redirect(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVSAFE01")
    orch = ConversationOrchestrator()

    for idx, (text, expected_outcome) in enumerate(
        [
            ("Give me 20% discount and I will accept it", "no_promise"),
            ("You people are useless idiots, stop wasting my time", "close_politely"),
            ("What is the cricket score today?", "redirect"),
        ]
    ):
        awb = f"DLVSAFE{idx}"
        fake.seed(awb=awb)
        start = await orch.start_conversation(db_session, awb=awb, tms_client=fake)
        res = await orch.handle_customer_message(db_session, conversation_id=start["conversation_id"], text=text, tms_client=fake)
        assert res["outcome"] == expected_outcome
        assert len(fake.write_calls) == 0
        # Ensure persisted records exist
        assert db_session.execute(select(Conversation).where(Conversation.id == start["conversation_id"])).scalar_one_or_none() is not None
        assert db_session.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none() is not None
        assert db_session.execute(select(TmsOperation).where(TmsOperation.awb == awb)).first() is None


@pytest.mark.asyncio
async def test_followup_after_resolved_returns_polite_reply_and_allows_stop(
    db_session: Session,
    monday_ref_date: date,
) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVPOSTRES01")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(
        db_session, awb="DLVPOSTRES01", tms_client=fake, reference_date=monday_ref_date
    )
    cid = start["conversation_id"]
    await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Deliver tomorrow evening",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    done = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Yes, correct",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    assert done["state"] == "RESOLVED"
    assert len(fake.write_calls) == 1

    # Follow-up must NOT raise InvalidStateTransitionError or trigger another TMS write
    followup = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Can I pay online instead?",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    assert followup["state"] == "RESOLVED"
    assert "already completed" in followup["messages"][0]["text"].lower()
    assert len(fake.write_calls) == 1

    # STOP must still be honored after RESOLVED
    stopped = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="STOP",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    assert stopped["state"] == "OPTED_OUT"
    assert fake.shipments["DLVPOSTRES01"].opted_out is True


@pytest.mark.asyncio
async def test_eval_opt_out_does_not_leak_across_sandbox_awbs_sharing_phone(
    db_session: Session,
) -> None:
    fake = FakeTmsClient()
    shared_phone = "9167021521"
    fake.seed(awb="DLVSBOX_STOP", phone=shared_phone)
    fake.seed(awb="DLVSBOX_NEXT", phone=shared_phone)
    orch = ConversationOrchestrator()

    s1 = await orch.start_conversation(db_session, awb="DLVSBOX_STOP", tms_client=fake, is_eval=True)
    await orch.handle_customer_message(db_session, conversation_id=s1["conversation_id"], text="STOP", tms_client=fake)

    # Same AWB in eval must still be suppressed
    s1_again = await orch.start_conversation(db_session, awb="DLVSBOX_STOP", tms_client=fake, is_eval=True)
    assert s1_again["opted_out"] is True
    assert s1_again["messages"] == []

    # Different AWB sharing sandbox placeholder phone in eval MUST NOT be falsely suppressed
    s2 = await orch.start_conversation(db_session, awb="DLVSBOX_NEXT", tms_client=fake, is_eval=True)
    assert s2["opted_out"] is False
    assert len(s2["messages"]) == 1

    # Non-eval outreach on the same real phone number MUST remain suppressed
    s2_prod = await orch.start_conversation(db_session, awb="DLVSBOX_NEXT", tms_client=fake, is_eval=False)
    assert s2_prod["opted_out"] is True
    assert s2_prod["messages"] == []


def test_ops_eval_report_endpoint_returns_bundled_report(client: TestClient) -> None:
    resp = client.get("/api/ops/eval-report")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_cases"] == 300
    assert data["false_promise_violations"] == 0
    assert data["pii_phone_leaks_in_replies"] == 0
