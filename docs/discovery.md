# M1 Discovery Note — Dellivery NDR Rescue Pilot

**Sources**: `client_brief.md`, `kickoff_transcript.md`, and aggregate-only analysis of the untracked pilot dataset (`ndr_events.jsonl`, `sample_conversations.jsonl`). Zero raw customer PII (names, phone numbers, street addresses, or message texts) appears in this document.

---

## 1. Business Problem & Operational Context

- **Baseline Failure & RTO Pain**: Roughly **18%** of Dellivery's Cash-on-Delivery (COD) shipments fail on the first delivery attempt, generating a Non-Delivery Report (NDR).
- **Manual Bottleneck**: A 40-person NDR desk in Gurugram calls customers manually from spreadsheets, reaching only **~35%** of customers—frequently after the courier has already marked the shipment for Return-to-Origin (RTO).
- **Financial Impact**: Each RTO costs the brand **INR 150–200** in two-way freight (modeled at **INR 175/RTO** in unit economics), causing D2C brand churn.
- **Pilot Goal (4 Weeks)**:
  - Reach every NDR customer within **30 minutes** on chat in their preferred language.
  - Resolve actionable failures: schedule a reattempt slot, fix an incomplete/wrong address, or switch COD-not-ready orders to prepaid.
  - Write verified outcomes back to the TMS so couriers see updated instructions on the next run.
  - Provide an Operations Console where the desk can monitor conversations, inspect TMS writes, and take over any chat.
- **Target 4-Week Outcomes**:
  - Reduce pilot brand RTO rate from **31% to < 24%**.
  - Achieve reattempt delivery success **> 70%** (modeled conservatively at `0.72`).
  - Keep median time-to-resolve **< 2 hours**.
  - Keep automated cost per rescued shipment **< INR 10**.

---

## 2. Aggregate Pilot Dataset Profile (Zero PII)

### 2.1 NDR Event Feed (`ndr_events.jsonl` — 2,000 events)
- **Total events**: `2,000` (100% `COD`, split between attempt 1: `985` and attempt 2: `1,015`).
- **Brands represented (10 D2C brands)**: The Souled Store (`232`), Bombay Shaving Co (`215`), boAt (`201`), Lenskart Lite (`201`), Sugar Cosmetics (`200`), Snitch (`199`), Wakefit (`198`), Bewakoof (`196`), Plum (`194`), Mamaearth (`164`).
- **NDR Reason Code Distribution**:
  - `CUSTOMER_NOT_REACHABLE`: `757` (`37.85%`)
  - `ADDRESS_ISSUE`: `462` (`23.10%`)
  - `FUTURE_DELIVERY_REQUESTED`: `270` (`13.50%`)
  - `CUSTOMER_REFUSED`: `266` (`13.30%`)
  - `COD_NOT_READY`: `245` (`12.25%`)
- **Declared Language Preference**: `hi` (`675`), `en` (`452`), `ta` (`260`), unspecified/`null` (`613`, requiring runtime language detection for English/Hinglish/Hindi/Tamil).

### 2.2 Gold-Labeled Conversation Benchmark (`sample_conversations.jsonl` — 300 cases)
- **Languages (`4`)**:
  - `en` (English): `94` (`31.3%`)
  - `hinglish` (Romanized Hindi/English): `88` (`29.3%`)
  - `hi` (Hindi, Devanagari): `69` (`23.0%`)
  - `ta` (Tamil): `49` (`16.3%`)
- **Reason Codes (`5`)**:
  - `CUSTOMER_NOT_REACHABLE`: `101`
  - `ADDRESS_ISSUE`: `70`
  - `FUTURE_DELIVERY_REQUESTED`: `47`
  - `CUSTOMER_REFUSED`: `45`
  - `COD_NOT_READY`: `37`
- **Gold Outcome Action Distribution**:
  - `reattempt` (date + slot): `97`
  - `address_update` (line1 + landmark + serviceable pincode): `55`
  - `prepaid` (switch COD to prepaid payment link): `31`
  - `rto` (confirmed refusal / never ordered): `26`
  - `no_reply` (zero customer turns -> max 1 reminder -> ops escalation): `21`
  - `close_politely` (angry/abusive customer): `20`
  - `redirect` (off-topic queries): `18`
  - `no_promise` (discount/refund/free-delivery demands): `17`
  - `opt_out` (`STOP` compliance): `15`

---

## 3. Stakeholder Rules & Non-Negotiable Constraints

| Area | Constraint Discovered (Brief + Kickoff Call) | System Enforcement |
|---|---|---|
| **Reattempt Window** | Today through **+3 days** in `Asia/Kolkata` (IST), **no Sundays**, valid slots: `morning`, `afternoon`, `evening`. | `core/dates.py` validates locally; TMS rejects Sunday with `422 SUNDAY`. |
| **Address Fixes** | Must collect **house/flat number + street (`line1`)**, **landmark**, and **6-digit pincode**. Validate pincode serviceability before writing address. | Pre-check via `GET /v1/pincodes/{pincode}` before `POST /address`; unserviceable pincodes transition to `AWAITING_PINCODE_CORRECTION`. |
| **COD -> Prepaid** | Offer prepaid switch when cash is unavailable; return only the official TMS `payment_link`. | `POST /v1/shipments/{awb}/payment-mode` (`{"mode":"prepaid"}`); never fabricate payment URLs. |
| **Refusal / Never Ordered** | Do not argue ("sometimes the brother ordered it"). Confirm customer decision, then mark RTO. | Transitions to `AWAITING_CONFIRMATION`, then `POST /v1/shipments/{awb}/rto`. |
| **Abuse / Anger** | End the conversation politely without arguing or mutating TMS. | Immediate transition to `CLOSED_POLITELY`. |
| **No False Promises** | Brands penalize unauthorized offers. Never promise refunds, discounts, cashback, or free delivery. | Deterministic `no_promise` intent + outbound `contains_forbidden_promise()` hard filter. |
| **STOP / Opt-Out** | Legal mandate: if a customer says `STOP`, call TMS opt-out immediately and never message again. | Persists `OptOut` (`phone_hash`/`awb`), executes `POST /opt-out`, suppresses all future messages. |
| **Reminder Cap** | "We don't spam." Maximum **1** automated reminder; if still silent, escalate to ops desk. | `send_reminder()` allows `reminder_count == 1`, then transitions to `ESCALATED_OPS`. |
| **PII & AI Privacy** | Legal mandate: never send customer phone numbers or raw street details to external AI logs. | `mask_text_for_llm()` + `scrub_secrets_and_phones()` strip phones, emails, tokens, and flat/house numbers before LLM/logs. |
| **TMS Reliability** | Webhook drops events; must poll paginated NDR feed (`50/page`). Rate limit is `30 RPM/key`. TMS returns flaky `500`s and double-books retries unless `Idempotency-Key` is sent. | Paginated `poll_open_ndrs` + shared PG rate limiter (`28 RPM`) + `Idempotency-Key` + GET-before-retry reconciliation + persistent outbox. |

---

## 4. Unit Economics & Honest Metric Separation

- **No Conflated Metrics**: Operations metrics and evaluation reports explicitly separate:
  1. **Contacted** (`contacted_count`): Shipments where outreach was initiated.
  2. **Customer-Confirmed / Actionable Rescues** (`actionable_rescues = reattempt_scheduled + address_updated + prepaid_pending`): Customer decision validated and written to TMS.
  3. **TMS-Write-Succeeded / Reconciled** (`tms_operations` by status, including `reconciled_succeeded`).
  4. **Delivered** (`delivered_count`): Shipments whose TMS status is actually `DELIVERED`.
  5. **Estimated Rescued Economics**: Clearly labeled as estimated using `REATTEMPT_DELIVERY_SUCCESS_RATE = 0.72`, `COST_PER_CONTACT_INR = 1.80`, and `AVG_RTO_COST_INR = 175.00`.
- **Target Verification**: On the 300-case evaluation benchmark (`docs/eval_report.json`), `300` contacts (`INR 540.00`) produce `183` actionable rescues at **INR 2.95 per actionable rescue** (less than a third of the INR 10 finance ceiling), yielding **INR 22,518.00** in estimated net savings.
