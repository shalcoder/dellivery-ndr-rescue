from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.conversations.orchestrator import ConversationOrchestrator
from app.db.models import BrandPolicy
from tests.conftest import FakeTmsClient


def test_brand_policies_api_crud_and_auth(client: TestClient) -> None:
    # Unauthenticated fails closed
    assert client.get("/api/ops/brands/policies", headers={"Authorization": ""}).status_code == 401
    assert (
        client.put(
            "/api/ops/brands/Wakefit/policy",
            json={"default_language": "hi", "allowed_slots": ["morning"], "reminder_enabled": False},
            headers={"Authorization": ""},
        ).status_code
        == 401
    )

    # Create / update policy
    r_put = client.put(
        "/api/ops/brands/Wakefit/policy",
        json={
            "default_language": "ta",
            "allowed_slots": ["morning", "evening"],
            "reminder_enabled": False,
        },
    )
    assert r_put.status_code == 200
    saved = r_put.json()
    assert saved["brand"] == "Wakefit"
    assert saved["default_language"] == "ta"
    assert saved["allowed_slots"] == ["morning", "evening"]
    assert saved["reminder_enabled"] is False
    assert saved["is_custom"] is True

    # List returns persisted override
    r_list = client.get("/api/ops/brands/policies")
    assert r_list.status_code == 200
    policies = r_list.json()["policies"]
    assert len(policies) == 1
    assert policies[0]["brand"] == "Wakefit"
    assert policies[0]["default_language"] == "ta"


@pytest.mark.asyncio
async def test_brand_policy_enforced_in_orchestrator(db_session: Session, monday_ref_date: date) -> None:
    db_session.add(
        BrandPolicy(
            brand="PolicyBrand",
            default_language="hi",
            allowed_slots_json=["morning", "evening"],
            reminder_enabled=False,
        )
    )
    db_session.commit()

    fake = FakeTmsClient()
    fake.seed(awb="DLVPOL01", brand="PolicyBrand", language=None)
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(
        db_session, awb="DLVPOL01", tms_client=fake, reference_date=monday_ref_date
    )
    # Default language fallback from BrandPolicy
    assert start["language"] == "hi"
    cid = start["conversation_id"]

    # Disallowed slot ("afternoon") is rejected before confirmation/write
    r_bad = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Deliver tomorrow afternoon",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    assert r_bad["state"] == "AWAITING_SLOT"
    assert "afternoon" in r_bad["messages"][0]["text"].lower()
    assert len(fake.write_calls) == 0

    # Allowed slot ("evening") proceeds to confirmation
    r_ok = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Deliver tomorrow evening",
        tms_client=fake,
        reference_date=monday_ref_date,
    )
    assert r_ok["state"] == "AWAITING_CONFIRMATION"

    # Reminder disabled by brand policy
    rem = orch.send_reminder(db_session, cid)
    assert rem["sent"] is False
    assert rem["reason"] == "brand_reminders_disabled"
