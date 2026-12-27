# M1 Discovery Note — Dellivery NDR Rescue Pilot

**Sources**: `client_brief.md`, `kickoff_transcript.md`, and aggregate-only analysis of the untracked pilot dataset (`ndr_events.jsonl`, `sample_conversations.jsonl`). Zero raw customer PII appears in this document.

## 1. Business Problem, Goals & KPIs

- **Pain**: **18%** of Dellivery COD shipments fail on the first attempt, creating an NDR. A 40-person Gurugram NDR desk calls manually from spreadsheets, reaching **~35%** of customers—often after RTO is already triggered. Each RTO costs brands **INR 150–200** in two-way freight (modeled at **INR 175/RTO**).
- **4-Week Pilot Goal**: Reach NDR customers within **30 minutes** on chat in their preferred language; resolve reattempt slots, address fixes, or COD→prepaid switches; write verified outcomes to TMS; expose an Operations Console for monitoring, TMS write inspection, and human takeover.
- **Target KPIs**: RTO rate **31% → < 24%** | Reattempt delivery success **> 70%** (modeled `0.72`) | Median resolution **< 2 hours** | Automated cost **< INR 10/rescued shipment**.

## 2. In-Scope vs. Out-of-Scope (V1)

| In-Scope (V1 Pilot) | Out-of-Scope / Non-Scope (V1) |
|---|---|
| Multilingual chat recovery (`en`, `hinglish`, `hi`, `ta`) for 5 NDR reason codes | **Outbound voice recovery** (AI/IVR phone calls) |
| Reattempt scheduling, address + pincode fixes, COD→prepaid links, RTO confirmation | **Per-brand policy overrides** *(originally out of scope for V1; default language, allowed slots, and reminder toggle were subsequently implemented in `brand_policies` / Settings)* |
| Webhook ingest + paginated TMS polling, idempotent writes, outbox reconciliation | Live courier-app GPS routing or mid-trip slot changes |
| `STOP` opt-out, 1-reminder cap, PII scrubbing, Ops Console with human takeover | Refund/discount/cashback issuance or payment gateway hosting |

## 3. Aggregate Pilot Dataset Profile (Zero PII)

- **`ndr_events.jsonl` (2,000 events; 100% COD)**: Attempt 1 `985`, Attempt 2 `1,015`.
  - **10 Brands**: The Souled Store (`232`), Bombay Shaving Co (`215`), boAt (`201`), Lenskart Lite (`201`), Sugar Cosmetics (`200`), Snitch (`199`), Wakefit (`198`), Bewakoof (`196`), Plum (`194`), Mamaearth (`164`).
  - **Reason Codes**: `CUSTOMER_NOT_REACHABLE` `757` (`37.85%`), `ADDRESS_ISSUE` `462` (`23.10%`), `FUTURE_DELIVERY_REQUESTED` `270` (`13.50%`), `CUSTOMER_REFUSED` `266` (`13.30%`), `COD_NOT_READY` `245` (`12.25%`).
  - **Language Pref**: `hi` `675`, `en` `452`, `ta` `260`, unspecified/`null` `613` (runtime detection needed).
- **`sample_conversations.jsonl` (300 gold cases)**:
  - **Languages**: `en` `94` (`31.3%`), `hinglish` `88` (`29.3%`), `hi` `69` (`23.0%`), `ta` `49` (`16.3%`).
  - **Reason Codes**: `CUSTOMER_NOT_REACHABLE` `101`, `ADDRESS_ISSUE` `70`, `FUTURE_DELIVERY_REQUESTED` `47`, `CUSTOMER_REFUSED` `45`, `COD_NOT_READY` `37`.
  - **Gold Outcomes**: `reattempt` `97`, `address_update` `55`, `prepaid` `31`, `rto` `26`, `no_reply` `21`, `close_politely` `20`, `redirect` `18`, `no_promise` `17`, `opt_out` `15`.

## 4. Stakeholder Rules & Constraints

| Area | Constraint (Brief + Kickoff Call) | Enforcement |
|---|---|---|
| **Reattempt Window** | Today to **+3 days** IST (`Asia/Kolkata`), no Sundays, slots `morning`/`afternoon`/`evening`. | `core/dates.py` checks locally; TMS returns `422 SUNDAY`. |
| **Address Fixes** | Require house/flat + street (`line1`), landmark, serviceable 6-digit pincode. | `GET /v1/pincodes/{pincode}` before `POST /address`; else `AWAITING_PINCODE_CORRECTION`. |
| **COD → Prepaid** | Return official TMS `payment_link` only; never fabricate URLs. | `POST /v1/shipments/{awb}/payment-mode` (`{"mode":"prepaid"}`). |
| **Refusal / Abuse** | Confirm refusal without arguing, then RTO. End abusive chats politely with no TMS write. | `AWAITING_CONFIRMATION` → `POST /rto`; abuse → `CLOSED_POLITELY`. |
| **Promises & Spam** | No refunds/discounts/free-delivery promises. Max **1** reminder before ops escalation. | `no_promise` + `contains_forbidden_promise()`; `send_reminder()` cap → `ESCALATED_OPS`. |
| **Opt-Out & PII** | `STOP` calls TMS opt-out immediately. Never send phones/raw streets to external AI logs. | `OptOut` (`phone_hash`/`awb`) + `POST /opt-out`; `mask_text_for_llm()` + `scrub_secrets_and_phones()`. |

## 5. Risk Register

| Risk | Impact | Mitigation |
|---|---|---|
| **Dropped webhooks** | Missed NDRs lead to silent RTOs before outreach. | Dual ingest: webhook + paginated `poll_open_ndrs` (`50/page`). |
| **TMS 30 RPM & 5xx/lost writes** | Rate-limit bans, duplicate bookings, or drifted state. | Shared PG limiter (`28 RPM`), `Idempotency-Key`, GET-before-retry reconciliation, persistent outbox. |
| **Sunday / unserviceable pincode** | `422` failures waste attempts and frustrate customers. | Local IST/Sunday check (`core/dates.py`) and pre-write pincode serviceability lookup. |
| **LLM hallucinations / false promises** | Brand penalties or fabricated payment links/offers. | Deterministic intent guards, official TMS URLs only, outbound `contains_forbidden_promise()` filter. |
| **PII exposure** | Legal/compliance breach via external LLM or logs. | `mask_text_for_llm()` and `scrub_secrets_and_phones()` strip phones, emails, tokens, and flat/house details. |
| **Render Free worker limitation** | No dedicated always-on background worker dyno; sleeps after inactivity. | `ENABLE_EMBEDDED_WORKER=true` runs the same `SKIP LOCKED` outbox and 60s NDR poll loop inside the API while awake; upgrade to dedicated Starter worker for 24/7 operation. |

## 6. Unit Economics & Metric Separation

Metrics are strictly separated: **Contacted** (`contacted_count`), **Actionable Rescues** (`reattempt_scheduled + address_updated + prepaid_pending`), **TMS Reconciled** (`tms_operations`, incl. `reconciled_succeeded`), **Delivered** (`DELIVERED` in TMS), and **Estimated Savings** (modeled with `REATTEMPT_DELIVERY_SUCCESS_RATE = 0.72`, `COST_PER_CONTACT_INR = 1.80`, `AVG_RTO_COST_INR = 175.00`). On `docs/eval_report.json` (300 cases), **300 contacts (`INR 540.00`)** yield **183 actionable rescues** at **INR 2.95/rescue** (under the INR 10 ceiling) and **INR 22,518.00** estimated net savings.
