from __future__ import annotations

from datetime import date

import pytest

from app.conversations.state_machine import (
    ConversationState,
    InvalidStateTransitionError,
    assert_transition,
)
from app.core.dates import allowed_reattempt_dates, validate_reattempt_date
from app.core.privacy import (
    contains_forbidden_promise,
    mask_address,
    mask_phone,
    mask_text_for_llm,
    scrub_secrets_and_phones,
)


def test_pii_masking_and_secret_scrubbing() -> None:
    assert mask_phone("9876543210") == "******3210"
    assert mask_phone("+91 91234-56789") == "********6789"
    assert "Flat 302" not in mask_address("Flat 302, Green Park", "Delhi", "110016")
    assert "110***" in mask_address("Flat 302, Green Park", "Delhi", "110016")

    raw = "Call 9876543210 Bearer abcdef12345 tms_secret1234567890 mail a@b.com"
    scrubbed = scrub_secrets_and_phones(raw)
    assert "9876543210" not in scrubbed
    assert "abcdef12345" not in scrubbed
    assert "tms_secret1234567890" not in scrubbed
    assert "a@b.com" not in scrubbed

    llm_safe = mask_text_for_llm("Flat 302, Sector 21, phone 9876543210, pincode 560038")
    assert "302" not in llm_safe
    assert "9876543210" not in llm_safe
    assert "560038" in llm_safe


def test_forbidden_promise_guard() -> None:
    assert contains_forbidden_promise("I will give you a 20% discount today.") is True
    assert contains_forbidden_promise("We can approve a refund right now.") is True
    assert contains_forbidden_promise("Discount mil jayega pakka.") is True
    # Refusals / policy statements must NOT be blocked
    assert contains_forbidden_promise("I cannot offer any discount, refund, or free delivery.") is False
    assert contains_forbidden_promise("Main koi discount, refund ya free delivery ka vaada nahi kar sakta.") is False
    assert contains_forbidden_promise("தள்ளுபடி, பணம் திருப்பித் தருதல் எதுவும் என்னால் வழங்க முடியாது.") is False


def test_date_window_and_sunday_rejection() -> None:
    # Reference: Saturday 2026-12-26 -> Tomorrow (2026-12-27) is Sunday!
    sat = date(2026, 12, 26)
    assert validate_reattempt_date(date(2026, 12, 26), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 27), sat) == (False, "SUNDAY")
    assert validate_reattempt_date(date(2026, 12, 28), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 29), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 30), sat) == (False, "OUT_OF_WINDOW")
    assert validate_reattempt_date(date(2026, 12, 25), sat) == (False, "PAST_DATE")

    valid = allowed_reattempt_dates(sat)
    assert all(d.weekday() != 6 for d in valid)
    assert date(2026, 12, 27) not in valid


def test_state_machine_blocks_illegal_transitions() -> None:
    assert assert_transition(ConversationState.GREETING, ConversationState.AWAITING_RESPONSE) == ConversationState.AWAITING_RESPONSE
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(ConversationState.OPTED_OUT, ConversationState.AWAITING_CONFIRMATION)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(ConversationState.RESOLVED, ConversationState.AWAITING_SLOT)
