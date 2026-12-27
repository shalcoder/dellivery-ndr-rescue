# Dellivery NDR Rescue — Final 2–3 Minute Demo Script

**Target Duration:** 2 min 45 sec  
**Primary URL:** `https://dellivery-ndr-rescue-snowy-six.vercel.app/`  
**API Base:** `https://dellivery-ndr-api-1rh4.onrender.com`

---

## Opening (0:00 – 0:25) — The Operational Problem
- Show **Command Center**.
- *"Dellivery handles COD failures across 2,000 D2C brands in English, Hindi, Hinglish, and Tamil. The trap with naive LLM bots is twofold: they promise refunds or book Sunday deliveries, and when a TMS write times out, they blindly retry and double-book couriers."*
- Point out the strict metric separation: **Recovery Actions** (confirmed reattempt / address / prepaid link) vs. **Confirmed Deliveries** (`TMS DELIVERED`), plus **Est. RTO Savings** explicitly badged `EST`.

## Act 1 (0:25 – 1:10) — Multilingual Recovery + Deterministic Guardrails
- Open **Conversation Studio** (3-pane WhatsApp-style workbench).
- Show the verified Tamil recovery thread (`DLVSF6C10701`): native Tamil script understood → valid non-Sunday slot confirmed → TMS updated (`REATTEMPT_SCHEDULED`).
- Highlight the **Pincode & Date Validation** proof (`DLVSAAE68994` rejected `999999`, accepted `560038`; `DLVS722E8C33` rejected Sunday Dec 27, booked Monday Dec 28 evening).
- *"The LLM only classifies ambiguous PII-masked messages. Deterministic Python owns every state transition, Sunday check, pincode lookup, confirmation gate, and TMS write."*

## Act 2 (1:10 – 1:50) — Consent, Safety & Human Takeover
- Show the `STOP` thread (`DLVS9351A047`): immediate opt-out persisted locally and on TMS; subsequent reminders and messages suppressed (`OPTED_OUT`).
- Point to the **Human Takeover** control (with confirmation dialog) — pauses AI immediately until released, records operator replies, and logs timeline events.

## Act 3 (1:50 – 2:25) — Shipment Detail, Reliability & Evaluation
- Open **Shipment Detail Workspace** on an actioned shipment: show masked PII, TMS write-back ledger (`Idempotency-Key`, `attempts`, `correlation_id`), and complete event timeline.
- Open **TMS Reliability Center**: show live PostgreSQL connectivity, shared 28 RPM database sliding-window rate limiter, transactional outbox status, honest worker heartbeat status, and the exact competition evaluator contracts (`POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`).
- Open **Analytics & BI**: highlight the **300-Case Offline Evaluation Benchmark** (`300/300`, 0 false promises, 0 PII leaks, `₹2.95` est. cost/rescue vs. `₹10` cap), explicitly separated from live production counts.

## Closing (2:25 – 2:45) — Verification & Next Steps
- *"Everything is backed by 60 passing automated tests (auth fail-closed matrix, SQL window-function pagination, TMS fault injection, dropped-response reconciliation, adversarial prompt injection, and multilingual flows), plus a clean CI pipeline."*
- *"Next week in production: enable Render Starter for the always-on worker container, monitor `actionable_rescues → DELIVERED` conversion by brand, and track median resolution SLA under 120 minutes."*
