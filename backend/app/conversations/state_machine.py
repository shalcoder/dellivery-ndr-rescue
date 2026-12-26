from __future__ import annotations

from enum import StrEnum


class ConversationState(StrEnum):
    GREETING = "GREETING"
    AWAITING_RESPONSE = "AWAITING_RESPONSE"
    AWAITING_ADDRESS_DETAILS = "AWAITING_ADDRESS_DETAILS"
    AWAITING_PINCODE_CORRECTION = "AWAITING_PINCODE_CORRECTION"
    AWAITING_SLOT = "AWAITING_SLOT"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    REMINDER_SENT = "REMINDER_SENT"
    EXECUTING_TMS = "EXECUTING_TMS"
    RESOLVED = "RESOLVED"
    OPTED_OUT = "OPTED_OUT"
    CLOSED_POLITELY = "CLOSED_POLITELY"
    ESCALATED_OPS = "ESCALATED_OPS"
    HUMAN_TAKEOVER = "HUMAN_TAKEOVER"


TERMINAL_STATES: frozenset[ConversationState] = frozenset(
    {
        ConversationState.RESOLVED,
        ConversationState.OPTED_OUT,
        ConversationState.CLOSED_POLITELY,
    }
)

ACTIVE_STATES: frozenset[ConversationState] = frozenset(ConversationState) - TERMINAL_STATES

ALLOWED_TRANSITIONS: dict[ConversationState, frozenset[ConversationState]] = {
    ConversationState.GREETING: frozenset(
        {
            ConversationState.AWAITING_RESPONSE,
            ConversationState.OPTED_OUT,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.AWAITING_RESPONSE: frozenset(
        {
            ConversationState.AWAITING_RESPONSE,
            ConversationState.AWAITING_ADDRESS_DETAILS,
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_SLOT,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.REMINDER_SENT,
            ConversationState.EXECUTING_TMS,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.AWAITING_ADDRESS_DETAILS: frozenset(
        {
            ConversationState.AWAITING_ADDRESS_DETAILS,
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.AWAITING_RESPONSE,
            ConversationState.REMINDER_SENT,
            ConversationState.EXECUTING_TMS,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.AWAITING_PINCODE_CORRECTION: frozenset(
        {
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.AWAITING_ADDRESS_DETAILS,
            ConversationState.AWAITING_RESPONSE,
            ConversationState.REMINDER_SENT,
            ConversationState.EXECUTING_TMS,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.AWAITING_SLOT: frozenset(
        {
            ConversationState.AWAITING_SLOT,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.AWAITING_RESPONSE,
            ConversationState.REMINDER_SENT,
            ConversationState.EXECUTING_TMS,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.AWAITING_CONFIRMATION: frozenset(
        {
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.AWAITING_RESPONSE,
            ConversationState.AWAITING_ADDRESS_DETAILS,
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_SLOT,
            ConversationState.EXECUTING_TMS,
            ConversationState.REMINDER_SENT,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.REMINDER_SENT: frozenset(
        {
            ConversationState.AWAITING_RESPONSE,
            ConversationState.AWAITING_ADDRESS_DETAILS,
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_SLOT,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.EXECUTING_TMS,
            ConversationState.OPTED_OUT,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.EXECUTING_TMS: frozenset(
        {
            ConversationState.RESOLVED,
            ConversationState.OPTED_OUT,
            ConversationState.AWAITING_PINCODE_CORRECTION,
            ConversationState.AWAITING_SLOT,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.ESCALATED_OPS,
            ConversationState.HUMAN_TAKEOVER,
        }
    ),
    ConversationState.ESCALATED_OPS: frozenset(
        {
            ConversationState.HUMAN_TAKEOVER,
            ConversationState.AWAITING_RESPONSE,
            ConversationState.OPTED_OUT,
            ConversationState.RESOLVED,
            ConversationState.CLOSED_POLITELY,
        }
    ),
    ConversationState.HUMAN_TAKEOVER: frozenset(
        {
            ConversationState.AWAITING_RESPONSE,
            ConversationState.AWAITING_CONFIRMATION,
            ConversationState.OPTED_OUT,
            ConversationState.RESOLVED,
            ConversationState.CLOSED_POLITELY,
            ConversationState.ESCALATED_OPS,
        }
    ),
    ConversationState.RESOLVED: frozenset({ConversationState.OPTED_OUT, ConversationState.HUMAN_TAKEOVER}),
    ConversationState.OPTED_OUT: frozenset({ConversationState.OPTED_OUT}),
    ConversationState.CLOSED_POLITELY: frozenset({ConversationState.OPTED_OUT, ConversationState.HUMAN_TAKEOVER}),
}


class InvalidStateTransitionError(ValueError):
    pass


def assert_transition(current: str | ConversationState, target: ConversationState) -> ConversationState:
    cur = ConversationState(current)
    allowed = ALLOWED_TRANSITIONS.get(cur, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(f"Illegal state transition: {cur} -> {target}")
    return target
