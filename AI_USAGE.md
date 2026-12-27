# AI Usage Disclosure

Two separate places use AI in this project: runtime NLU inside the app, and coding assistants used during development.

## 1. Runtime AI in the product

- **Model:** Google Gemini (`gemini-2.5-flash` via the `generateContent` REST endpoint) with `responseMimeType: "application/json"` and a strict `responseSchema`.
- **When it runs:** Only when `LLM_PROVIDER=gemini`, an API key is configured, and the deterministic parser (`parse_customer_turn_deterministic`) returns `unclear` with confidence `< 0.7`. Common flows — language detection (`en`, `hi`, `hinglish`, `ta`), `STOP`, abuse, refund/discount refusals, human requests, confirmations, cancellations, pincodes, addresses, prepaid/RTO intents, and date/slot parsing — are handled locally first.
- **Guardrails:** `mask_text_for_llm()` scrubs phone numbers, emails, bearer/`tms_*` keys, and house/flat numbers (`[NUM]`) before anything is sent to Gemini. The model only returns structured JSON (`ParsedTurn`). It has no TMS credentials, cannot send free-form text straight to customers, and cannot mutate shipment state. Date/Sunday rules, pincode serviceability, confirmation gates, reminder caps, and idempotent TMS writes all run in Python.
- **Fallback:** On timeout, API error, or malformed JSON, parsing falls back to the deterministic result so the app keeps working with `LLM_PROVIDER=none`.

## 2. AI-assisted development

- I used AI coding agents to help scaffold FastAPI/React modules, draft documentation, write Alembic migrations, harden tests (auth fail-closed, TMS fault injection, outbox recovery, adversarial NLU), and polish the UI layout and animations.
- All TMS endpoints, query params, error codes, and rate-limit behavior were checked against the provided Dellivery TMS sandbox and pilot material (`client_brief.md`, `kickoff_transcript.md`).
- Business rules, state transitions, and live endpoints were verified directly with `pytest`, `ruff`, `tsc`/`vite build`, Supabase PostgreSQL queries, live Render/Vercel deploys, and the 300-case offline harness.

## 3. Data handling

- Raw pilot datasets (`ndr_events.jsonl`, `sample_conversations.jsonl`) and `.env` files are excluded via `.gitignore` and never committed.
- Docs and committed fixtures use synthetic AWBs and masked values only.
