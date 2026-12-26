# Dellivery NDR Rescue

Multilingual, AI-assisted failed-delivery recovery for Dellivery's COD shipments.

> **Competition build:** India AI Open — Round 2, Forward Deployed Engineer.
> This repository is the clean starter foundation. Features are marked honestly in the feature-status table; do not present planned or simulated functionality as implemented.

## Product objective

Turn an NDR event into a verified customer decision and a safe, auditable TMS outcome:

`NDR event → customer conversation → validated outcome → authorized TMS write → shipment timeline`

The system must reduce avoidable return-to-origin (RTO) shipments without allowing an LLM to directly mutate shipment state.

## Non-negotiable engineering rules

1. **The LLM proposes; deterministic application code validates and executes.** The model never receives unrestricted TMS credentials or arbitrary write tools.
2. **A retry is not proof that a write failed.** Persist each consequential operation, use the TMS `Idempotency-Key` contract, and reconcile ambiguous outcomes before retrying.
3. **PII stays out of prompts and logs.** Mask phone numbers, names and address details before any model or log boundary; keep only the minimum required data in the application store.
4. **Customer consent and stop requests win.** Persist STOP/opt-out state and suppress all later outreach. Never promise refunds, discounts or unsupported delivery slots.
5. **No fabricated integration contracts.** Confirm every TMS path, payload, status and response against the live sandbox docs before implementation.
6. **No false metrics.** Separate contacted, customer-confirmed, TMS-write-succeeded, reattempt-scheduled, delivered and rescued.

## Competition requirements

- M1 Discovery note: [docs/discovery.md](docs/discovery.md)
- Architecture and data model: [ARCHITECTURE.md](ARCHITECTURE.md)
- Setup and environment: [README.md](README.md), [.env.example](.env.example)
- AI usage log: [AI_USAGE.md](AI_USAGE.md)
- Exact evaluator routes:
  - `POST /api/eval/conversations`
  - `POST /api/eval/conversations/{id}/messages`

The evaluator routes must be enabled by an environment flag in deployment and must complete processing (including TMS write-back) before returning.

## Repository layout

```text
backend/
  app/
    api/              # HTTP and evaluator endpoints
    core/             # settings, security, PII masking
    conversations/    # state machine and orchestration
    db/               # persistence and models
    tms/              # sandbox adapter, retry, rate limit, pagination
  tests/
frontend/
  src/
docs/
  discovery.md
  tms-contract.md
  runbook.md
```

## Local development

Requirements: Python 3.12+, Node.js 20+, npm, and PostgreSQL 16+ (or a local SQLite development URL if explicitly supported by the implementation).

1. Copy `.env.example` to `.env` and fill in values locally. Never commit `.env`.
2. Start PostgreSQL (or configure the supported local database).
3. Start the backend:

   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 8000
   ```

4. Start the frontend in another terminal:

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

5. Open the frontend dev URL and backend health endpoint. API docs should be available at `http://localhost:8000/docs` in local development only.

Commands and status will be updated as the implementation is verified. Do not claim a command passed unless it was actually run.

## Pilot dataset handling

Keep the original pilot pack in a local, untracked directory such as `data/private/`. The raw NDR and conversation JSONL files may contain customer-like PII and must not be pushed to a public repository. Create sanitized fixtures with synthetic values for committed tests. Preserve the provided gold outcome labels when building the offline evaluator.

## Feature status

| Area | Initial state |
|---|---|
| Discovery and architecture docs | Starter documentation committed |
| FastAPI application | Starter scaffold |
| React operations console | Starter scaffold |
| TMS adapter | Contract verification required; not production-ready |
| Conversation orchestration | Not implemented |
| Evaluator endpoints | Contract scaffold; full workflow pending |
| Idempotent TMS write-back | Not implemented |
| PII masking and STOP workflow | Design requirement; implementation pending |
| 300-case evaluation harness | Not implemented |
| Deployment | Not configured |

## Test logins

No shared demo credentials are committed. Add evaluator credentials only after creating them in the deployed application. Never hard-code passwords or tokens in this repository.

## Security

- Store secrets only in deployment environment variables.
- Do not log raw request bodies, customer messages, phone numbers or full addresses.
- Do not commit the original pilot pack, local database, .env files, API keys, access tokens or private customer data.
- Rotate any credential that is accidentally exposed.

## Competition submission

- GitHub: https://github.com/shalcoder/dellivery-ndr-rescue
- Live application: pending deployment
- Submission status: in development
