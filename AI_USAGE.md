# AI Engineering & Runtime AI Disclosure (`AI_USAGE.md`)

This document provides a transparent disclosure of both **runtime AI behavior** inside the Dellivery NDR Rescue product and **AI-assisted engineering** used to build the repository.

---

## 1. Runtime AI in the Product

### Architecture: Deterministic-First + PII-Masked Gemini Structured Outputs
- **Provider**: Google Gemini API (`generateContent` REST endpoint with `responseMimeType: "application/json"` and an explicit OpenAPI-3.0-subset `responseSchema`), configured via `LLM_PROVIDER=gemini` and `LLM_MODEL=gemini-2.5-flash`.
- **When AI Is Called**:
  - `parse_customer_turn_deterministic()` handles language detection (`en`, `hi`, `hinglish`, `ta`), safety rules (`opt_out`, `close_politely`, `no_promise`), confirmations, cancellations, pincodes, addresses, prepaid requests, RTO requests, off-topic redirects, and standard date/slot extraction locally.
  - Gemini is invoked **only** when deterministic confidence is `< 0.7` (`intent == "unclear"`) and `LLM_PROVIDER=gemini` with a valid API key.
  - When `LLM_PROVIDER=none` (default for offline testing and the 300-case evaluation harness), zero external AI calls are made.
- **What the Model Can & Cannot Do**:
  - **Can**: Propose a structured `ParsedTurn` JSON classification (`intent`, `language`, `day_offset`, `slot`, `pincode`, etc.).
  - **Cannot**: Read raw customer phone numbers or unmasked street/house numbers, access TMS API keys, emit free-form customer replies directly, promise refunds/discounts, override `STOP`, or mutate TMS state. All business validation (IST +3 days, no Sunday, pincode serviceability, confirmation prompt, idempotent TMS execution) runs in deterministic Python code.
- **PII Masking & Fallback**:
  - `mask_text_for_llm()` strips phone numbers, emails, bearer/`tms_*` keys, and flat/house numbers (`[NUM]`) before sending text to Gemini.
  - If Gemini returns an error, times out, or produces invalid JSON, `parse_customer_turn()` falls back seamlessly to the deterministic `ParsedTurn`.

---

## 2. AI-Assisted Engineering Workflow

- **Usage**: AI coding/orchestration agents were used to draft architecture documentation, implement backend modules (Alembic migrations, PostgreSQL-backed rate limiter, transactional outbox, persistent worker, Gemini structured-output integration), integrate `shadcn/ui` frontend components, and expand Pytest verification suites against `ORIGINAL_REQUEST.md` and `SPEC.md`.
- **Verification & Grounding**:
  - Every TMS API path, query parameter, error code, and rate limit in `docs/tms-contract.md` and `backend/app/tms/` was grounded directly in the verified Dellivery TMS sandbox specification and pilot brief (`client_brief.md`, `kickoff_transcript.md`).
  - No code was copied from external open-source repositories for core business logic, and no pre-built libraries outside the finalized stack (`FastAPI`, `Pydantic`, `SQLAlchemy`, `Alembic`, `httpx`, `React`, `TypeScript`, `Vite`, `Tailwind CSS`, `shadcn/ui`, `Pytest`, `Ruff`) were introduced for core domain logic.
  - All critical invariants (reattempt date/Sunday rules, pincode validation, `STOP` suppression, reminder cap, no-promise filter, idempotent TMS reconciliation, outbox recovery, and PII scrubbing) are verified by automated Pytest tests and the 300-case evaluation harness (`backend/app/eval_harness/runner.py`).

---

## 3. Data Privacy & Benchmark Integrity Controls

- Raw pilot pack files (`ndr_events.jsonl`, `sample_conversations.jsonl`, `data/private/`) are excluded from git via `.gitignore` and never included in documentation, logs, or committed fixtures.
- All examples in documentation (`ARCHITECTURE.md`, `docs/*.md`, `README.md`) use synthetic identifiers and masked values only (`******3210`, `[NUM]`, `DLV0000000001`).
- No API keys, tokens, or secrets are committed anywhere in the repository.
