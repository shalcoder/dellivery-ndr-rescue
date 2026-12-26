# ADR 001: Deterministic State Machine with PII-Masked Gemini Structured Outputs

- **Status**: Accepted
- **Date**: 2026-12-26

## Context

Dellivery's NDR rescue pilot requires multilingual conversations (`en`, `hi`, `hinglish`, `ta`) with strict legal and brand guardrails:
1. Reattempt dates must fall within `today` through `today + 3` days in `Asia/Kolkata` (IST) and never on Sunday.
2. Address updates must collect house/flat + street, landmark, and a 6-digit pincode pre-checked against `GET /v1/pincodes/{pincode}`.
3. Customers requesting refunds, discounts, or free delivery must never receive promises (`no_promise`).
4. `STOP` / opt-out must execute immediately and suppress all future messages.
5. Legal forbids sending raw customer phone numbers or street numbers to third-party LLM logs.
6. The platform must pass a 300-case deterministic offline evaluation harness reliably and quickly even when no external LLM key is configured.

## Decision

We split **understanding** from **control**:
1. **Deterministic State Machine (`state_machine.py` + `orchestrator.py`)**: All 13 conversation states, allowed transitions (`assert_transition`), IST date/Sunday checks, pincode serviceability validation, confirmation gates (`AWAITING_CONFIRMATION`), reminder limits (max 1), and TMS write orchestration live in deterministic Python code.
2. **Deterministic-First NLU + PII-Masked Gemini Structured Output Fallback (`nlu.py`)**:
   - Safety-critical rules (`opt_out`, `close_politely`, `no_promise`) and high-signal multilingual patterns run deterministically first.
   - Only when deterministic confidence is `< 0.7` / `unclear` and `LLM_PROVIDER=gemini` is configured does the backend call Gemini `generateContent` (`temperature: 0`, `responseMimeType: "application/json"`, OpenAPI-3.0-subset `responseSchema`).
   - All text sent to Gemini is first scrubbed via `mask_text_for_llm()` (stripping phone numbers, emails, bearer/TMS keys, and flat/house numbers as `[NUM]`).
   - If Gemini suggests `address_update`, local `_extract_address_parts(raw_text)` restores actual address tokens for TMS validation while keeping raw numbers out of LLM prompts.
   - Any Gemini error, timeout, or schema mismatch falls back cleanly to the deterministic parse.

## Consequences

- **Positive**: Zero risk of LLM hallucinating a discount, booking a Sunday, calling TMS directly, or leaking phone numbers to third-party logs. Offline evaluation (`LLM_PROVIDER=none`) remains 100% deterministic (300/300 accuracy).
- **Negative**: Gemini requires an explicit OpenAPI-3.0-subset `responseSchema` (rather than raw Pydantic JSON Schema with `$defs`/`anyOf`) and deterministic regex patterns must be maintained alongside prompt updates.

## Alternatives Rejected

1. **LLM Tool-Calling Agent Controlling TMS Directly**: Rejected because prompt injection or model hallucination could trigger unauthorized TMS mutations, double-bookings, Sunday scheduling, or forbidden discount promises.
2. **Pure LLM NLU on Every Turn**: Rejected because it adds latency/cost per turn, fails offline without API credentials, and increases surface area for PII exposure.
3. **Pure Regex/Rule NLU Without LLM Fallback**: Rejected because messy/colloquial multi-clause customer phrasing benefits from structured Gemini fallback in production while keeping deterministic rules as the safety floor.
