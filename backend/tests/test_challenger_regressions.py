from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.conversations.orchestrator import ConversationOrchestrator
from app.core.privacy import contains_forbidden_promise, mask_text_for_llm
from app.db.models import Message
from tests.conftest import FakeTmsClient


def test_mask_text_for_llm_redacts_house_and_flat_numbers_with_no_prefix() -> None:
    samples = [
        ("Bhaiya flat no 302B Sector 14 mein bhejna call +91 9876543210", "302B"),
        ("Please come to house no. 45 MG Road call 9876543210", "45"),
        ("Deliver to plot number A-12 Indiranagar", "A-12"),
        ("Door no: 19B near Metro", "19B"),
    ]
    for raw, secret_num in samples:
        masked = mask_text_for_llm(raw)
        assert secret_num not in masked, f"Leaked {secret_num!r} in {masked!r}"
        assert "[NUM]" in masked
        assert "9876543210" not in masked


async def test_orchestrator_forbidden_promise_backstop_sanitizes_http_reply(
    db_session: Session,
) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVPROMISE01", language="en")
    orch = ConversationOrchestrator()

    start = await orch.start_conversation(db_session, awb="DLVPROMISE01", tms_client=fake)
    cid = start["conversation_id"]

    # Phrase matching FORBIDDEN_PROMISE_PATTERNS that reaches _handle_address_turn
    res = await orch.handle_customer_message(
        db_session,
        conversation_id=cid,
        text="Address: Flat 5 वापसी राशि देंगे, near Metro, 560038",
        tms_client=fake,
    )

    returned_text = res["messages"][0]["text"]
    db_msg = db_session.execute(
        select(Message)
        .where(Message.conversation_id == cid, Message.role == "agent")
        .order_by(Message.id.desc())
        .limit(1)
    ).scalar_one()

    assert contains_forbidden_promise(db_msg.text) is False
    assert contains_forbidden_promise(returned_text) is False
    assert returned_text == db_msg.text
