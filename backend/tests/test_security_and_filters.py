from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.logging import _pii_scrubber
from app.core.privacy import scrub_for_logs
from app.db.models import Conversation, OutboxJob, Shipment
from app.db.session import configure_database, get_session_factory, init_db
from app.main import create_app, validate_production_config
from tests.conftest import TEST_OPS_TOKEN

PROTECTED_GET_ROUTES = [
    "/api/metrics",
    "/api/shipments",
    "/api/shipments/DLVTEST01",
    "/api/ops/eval-report",
    "/api/ops/outbox",
]

PROTECTED_POST_ROUTES = [
    ("/api/tms/poll", {"max_pages": 1}),
    ("/api/conversations/conv_x/takeover", {"operator": "Ops"}),
    ("/api/conversations/conv_x/release", {"operator": "Ops"}),
    ("/api/conversations/conv_x/ops-reply", {"operator": "Ops", "text": "Hi"}),
    ("/api/conversations/conv_x/reminder", {}),
]


def _make_app_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, ops_token: str, env: str = "test") -> TestClient:
    db_file = tmp_path / f"auth_{abs(hash((ops_token, env)))}.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("OPS_API_TOKEN", ops_token)
    get_settings.cache_clear()
    engine = configure_database(f"sqlite:///{db_file}")
    init_db(engine)
    return TestClient(create_app())


def test_auth_matrix_fail_closed_A_through_F(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A. Valid token -> 200
    tc = _make_app_client(tmp_path, monkeypatch, ops_token=TEST_OPS_TOKEN)
    with tc:
        assert tc.get("/api/health").status_code == 200
        assert tc.get("/api/metrics", headers={"Authorization": f"Bearer {TEST_OPS_TOKEN}"}).status_code == 200

        # B. Missing request token -> 401
        for path in PROTECTED_GET_ROUTES:
            assert tc.get(path).status_code == 401, f"Expected 401 for unauth GET {path}"

        # C. Invalid request token -> 401
        bad = {"Authorization": "Bearer wrong-token-value"}
        for path in PROTECTED_GET_ROUTES:
            assert tc.get(path, headers=bad).status_code == 401, f"Expected 401 for bad token GET {path}"

        # F. Unauthorized mutation attempts -> 401
        for path, body in PROTECTED_POST_ROUTES:
            assert tc.post(path, json=body).status_code == 401, f"Expected 401 for unauth POST {path}"
            assert tc.post(path, json=body, headers=bad).status_code == 401, f"Expected 401 for bad POST {path}"

    # D. Missing server-side OPS_API_TOKEN -> MUST fail closed (401)
    tc_empty = _make_app_client(tmp_path, monkeypatch, ops_token="")
    with tc_empty:
        assert tc_empty.get("/api/health").status_code == 200
        assert tc_empty.get("/api/metrics").status_code == 401
        assert tc_empty.get("/api/metrics", headers={"Authorization": "Bearer anything"}).status_code == 401
        assert tc_empty.post("/api/conversations/c/takeover", json={"operator": "X"}).status_code == 401

    # E. Whitespace-only server-side OPS_API_TOKEN -> MUST fail closed (401)
    tc_ws = _make_app_client(tmp_path, monkeypatch, ops_token="    \t  ")
    with tc_ws:
        assert tc_ws.get("/api/health").status_code == 200
        assert tc_ws.get("/api/shipments").status_code == 401
        assert tc_ws.get("/api/ops/eval-report").status_code == 401

    get_settings.cache_clear()


def test_production_startup_rejects_missing_or_weak_ops_token() -> None:
    class FakeSettings:
        is_production = True
        secret_key = "strong-prod-secret"

        def __init__(self, token: str) -> None:
            self.ops_api_token = token

    for bad in ("", "   ", "short", "123456789012345"):
        with pytest.raises(RuntimeError, match="OPS_API_TOKEN"):
            validate_production_config(FakeSettings(bad))

    # Strong token passes
    validate_production_config(FakeSettings("a" * 24))


def test_log_and_privacy_scrubber_redacts_secrets_and_payment_links() -> None:
    sample = (
        "call 9876543210 email a@b.com "
        "bearer abcdefgh12345 tms_0123456789abcdef "
        "AIzaSyABCDEFGHIJKLMNOPQRSTUV vcp_1234567890abcdefgh rnd_1234567890abcdefgh "
        "https://pay.dellivery.example/DLV123?sig=secret"
    )
    scrubbed = scrub_for_logs(sample)
    assert "9876543210" not in scrubbed
    assert "a@b.com" not in scrubbed
    assert "abcdefgh12345" not in scrubbed
    assert "tms_0123456789abcdef" not in scrubbed
    assert "AIzaSyABCDEFGHIJKLMNOPQRSTUV" not in scrubbed
    assert "vcp_1234567890abcdefgh" not in scrubbed
    assert "rnd_1234567890abcdefgh" not in scrubbed
    assert "https://pay.dellivery.example" not in scrubbed

    event = _pii_scrubber(
        None,
        "info",
        {
            "event": "test",
            "payment_link": "https://pay.example/x",
            "customer_name": "Priya",
            "landmark": "Near Temple",
            "ops_api_token": "secret-tok",
            "nested": {"address_line1": "Flat 42", "note": sample},
        },
    )
    assert event["payment_link"] == "[REDACTED]"
    assert event["customer_name"] == "[REDACTED]"
    assert event["landmark"] == "[REDACTED]"
    assert event["ops_api_token"] == "[REDACTED]"
    assert event["nested"]["address_line1"] == "[REDACTED]"
    assert "9876543210" not in event["nested"]["note"]


def test_shipments_state_filter_sql_pagination_and_multi_conversation(client: TestClient) -> None:
    base_time = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
    with get_session_factory()() as db:
        # 12 shipments whose LATEST conversation is RESOLVED (spread across early and late timestamps)
        for i in range(12):
            awb = f"DLVRES{i:02d}"
            dt = base_time + timedelta(hours=i * 2)
            db.add(
                Shipment(
                    awb=awb,
                    brand="Wakefit" if i % 2 == 0 else "Noise",
                    reason_code="ADDRESS_ISSUE" if i < 6 else "CUSTOMER_NOT_REACHABLE",
                    outcome="reattempt_scheduled",
                    customer_name=f"User {i}",
                    customer_phone_masked=f"******{1000 + i}",
                    address_city="Bengaluru",
                    attempted_at=dt,
                    updated_at=dt,
                )
            )
            db.flush()
            if i == 0:
                # Multiple conversations on same AWB: older AWAITING_RESPONSE -> newer RESOLVED
                db.add(
                    Conversation(
                        id=f"conv_{awb}_old",
                        awb=awb,
                        state="AWAITING_RESPONSE",
                        reason_code="ADDRESS_ISSUE",
                        updated_at=dt - timedelta(minutes=30),
                    )
                )
            db.add(
                Conversation(
                    id=f"conv_{awb}_new",
                    awb=awb,
                    state="RESOLVED",
                    reason_code="ADDRESS_ISSUE" if i < 6 else "CUSTOMER_NOT_REACHABLE",
                    outcome="reattempt_scheduled",
                    updated_at=dt,
                )
            )

        # 8 UNCONTACTED shipments (placed MORE RECENTLY so Python post-pagination filter would hide older RESOLVED!)
        for i in range(8):
            awb = f"DLVUNC{i:02d}"
            dt = base_time + timedelta(days=2, hours=i)
            db.add(
                Shipment(
                    awb=awb,
                    brand="Wakefit",
                    reason_code="COD_NOT_READY",
                    customer_name=f"New {i}",
                    address_city="Mumbai",
                    attempted_at=dt,
                    updated_at=dt,
                )
            )

        # 1 shipment whose older conversation was RESOLVED but LATEST conversation is HUMAN_TAKEOVER
        awb_multi = "DLVMULTI01"
        dt_m = base_time + timedelta(days=3)
        db.add(
            Shipment(
                awb=awb_multi,
                brand="Noise",
                reason_code="ADDRESS_ISSUE",
                outcome="reattempt_scheduled",
                customer_name="Multi User",
                address_city="Delhi",
                attempted_at=dt_m,
                updated_at=dt_m,
            )
        )
        db.flush()
        db.add(
            Conversation(
                id="conv_multi_1",
                awb=awb_multi,
                state="RESOLVED",
                reason_code="ADDRESS_ISSUE",
                updated_at=dt_m - timedelta(hours=1),
            )
        )
        db.add(
            Conversation(
                id="conv_multi_2",
                awb=awb_multi,
                state="HUMAN_TAKEOVER",
                reason_code="ADDRESS_ISSUE",
                human_takeover=True,
                updated_at=dt_m,
            )
        )

        # Seed outbox jobs for /api/ops/outbox test
        db.add(
            OutboxJob(
                job_type="tms_write",
                dedupe_key="tms_write:ops-test-dead",
                awb="DLVRES00",
                status="dead_letter",
                attempts=5,
                max_attempts=5,
                last_error="TIMEOUT",
                correlation_id="corr-dl",
            )
        )
        db.commit()

    # Exact total across pages with NO missing records and NO duplicates
    p1 = client.get("/api/shipments?state=RESOLVED&page=1&per_page=5").json()
    p2 = client.get("/api/shipments?state=RESOLVED&page=2&per_page=5").json()
    p3 = client.get("/api/shipments?state=RESOLVED&page=3&per_page=5").json()

    assert p1["total"] == 12
    assert p2["total"] == 12
    assert p3["total"] == 12
    assert len(p1["data"]) == 5
    assert len(p2["data"]) == 5
    assert len(p3["data"]) == 2

    awbs_all = [x["awb"] for x in p1["data"] + p2["data"] + p3["data"]]
    assert len(awbs_all) == len(set(awbs_all)) == 12
    assert "DLVRES00" in awbs_all  # multi-conv older->RESOLVED included
    assert "DLVMULTI01" not in awbs_all  # multi-conv RESOLVED->HUMAN_TAKEOVER excluded

    # HUMAN_TAKEOVER matches latest conv only
    ht = client.get("/api/shipments?state=HUMAN_TAKEOVER").json()
    assert ht["total"] == 1
    assert ht["data"][0]["awb"] == "DLVMULTI01"

    # UNCONTACTED exact total
    unc = client.get("/api/shipments?state=UNCONTACTED").json()
    assert unc["total"] == 8

    # Combined filters: state + brand + reason_code + outcome + search + date range
    combo = client.get(
        "/api/shipments?state=RESOLVED&brand=Wakefit&reason_code=ADDRESS_ISSUE&outcome=reattempt_scheduled&search=DLVRES"
    ).json()
    assert combo["total"] == 3  # indices 0, 2, 4
    assert {x["awb"] for x in combo["data"]} == {"DLVRES00", "DLVRES02", "DLVRES04"}

    # Date filter
    df = client.get("/api/shipments?date_from=2026-12-22&date_to=2026-12-22").json()
    assert df["total"] == 8  # all DLVUNC*

    # Invalid date -> 400
    assert client.get("/api/shipments?date_from=not-a-date").status_code == 400

    # Dead-letter visibility in /api/ops/outbox
    ob = client.get("/api/ops/outbox?status=dead_letter")
    assert ob.status_code == 200
    ob_data = ob.json()
    assert ob_data["counts"]["dead_letter"] == 1
    assert ob_data["jobs"][0]["awb"] == "DLVRES00"


def test_time_bounded_judge_ops_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    judge_tok = "judge-demo-token-0123456789"
    future_exp = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    past_exp = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()

    # Valid before expiry
    monkeypatch.setenv("JUDGE_OPS_TOKEN", judge_tok)
    monkeypatch.setenv("JUDGE_OPS_TOKEN_EXPIRES_AT", future_exp)
    tc_valid = _make_app_client(tmp_path, monkeypatch, ops_token=TEST_OPS_TOKEN)
    with tc_valid:
        assert tc_valid.get("/api/metrics", headers={"Authorization": f"Bearer {judge_tok}"}).status_code == 200
        assert tc_valid.get("/api/metrics", headers={"Authorization": f"Bearer {TEST_OPS_TOKEN}"}).status_code == 200
        assert tc_valid.get("/api/metrics", headers={"Authorization": "Bearer wrong-token"}).status_code == 401

    # Rejected after expiry while permanent OPS_API_TOKEN continues working
    monkeypatch.setenv("JUDGE_OPS_TOKEN", judge_tok)
    monkeypatch.setenv("JUDGE_OPS_TOKEN_EXPIRES_AT", past_exp)
    get_settings.cache_clear()
    assert tc_valid.get("/api/metrics", headers={"Authorization": f"Bearer {judge_tok}"}).status_code == 401
    assert tc_valid.get("/api/metrics", headers={"Authorization": f"Bearer {TEST_OPS_TOKEN}"}).status_code == 200

    # Rejected if expiry timestamp is missing
    monkeypatch.setenv("JUDGE_OPS_TOKEN", judge_tok)
    monkeypatch.setenv("JUDGE_OPS_TOKEN_EXPIRES_AT", "")
    get_settings.cache_clear()
    assert tc_valid.get("/api/metrics", headers={"Authorization": f"Bearer {judge_tok}"}).status_code == 401
    get_settings.cache_clear()
