export interface HealthResponse {
  status: string
  today_ist: string
  llm_provider: string
  database?: string
  environment?: string
  eval_endpoints_enabled?: boolean
  tms_rate_limit_rpm?: number
  rate_limiter_backend?: string
  outbox_pending?: number | null
  worker_last_heartbeat?: string | null
}

export interface AllowedDate {
  date: string
  label: string
  weekday: string
}

export interface BrandPolicy {
  brand: string
  default_language: 'en' | 'hi' | 'hinglish' | 'ta'
  allowed_slots: ('morning' | 'afternoon' | 'evening')[]
  reminder_enabled: boolean
  is_custom: boolean
  updated_at: string | null
}

export interface ShipmentSummary {
  awb: string
  ndr_id: string | null
  brand: string
  reason_code: string
  courier_remark: string | null
  attempt_no: number
  attempted_at: string | null
  payment_mode: string
  cod_amount: number
  items: { sku?: string; name?: string; qty?: number }[]
  customer_name: string | null
  customer_phone_masked: string | null
  address: {
    line1: string | null
    landmark: string | null
    city: string | null
    pincode: string | null
    masked: string
  }
  tms_status: string
  next_attempt: { date: string; slot: string } | null
  payment_link: string | null
  opted_out: boolean
  human_takeover: boolean
  outcome: string | null
  preferred_language: string
  conversation_id: string | null
  conversation_state: string
  reminder_count: number
  created_at: string | null
  updated_at: string | null
  resolved_at: string | null
}

export interface ChatMessage {
  id?: number
  role: 'agent' | 'customer' | 'human_ops' | 'system'
  text: string
  metadata?: Record<string, unknown>
  created_at?: string | null
}

export interface TmsOperationItem {
  id: number
  idempotency_key: string
  action_type: string
  endpoint_path: string
  payload: Record<string, unknown>
  status: string
  attempts: number
  last_http_status: number | null
  last_error_code: string | null
  correlation_id: string
  created_at: string | null
  completed_at: string | null
}

export interface TimelineItem {
  id: number
  source: string
  event_type: string
  detail: string
  occurred_at: string | null
}

export interface ConversationDetail {
  conversation_id: string
  awb: string
  channel: string
  language: string
  state: string
  reason_code: string
  pending_action: Record<string, unknown> | null
  collected_data: Record<string, unknown>
  reminder_count: number
  human_takeover: boolean
  takeover_by: string | null
  opted_out: boolean
  outcome: string | null
  is_eval: boolean
  created_at: string | null
  updated_at: string | null
  resolved_at: string | null
  shipment?: ShipmentSummary | null
  messages: ChatMessage[]
  tms_operations: TmsOperationItem[]
}

export interface ShipmentDetailResponse {
  shipment: ShipmentSummary
  conversations: ConversationDetail[]
  timeline: TimelineItem[]
  tms_operations: TmsOperationItem[]
}

export interface MetricsResponse {
  total_shipments: number
  contacted_count: number
  resolved_count: number
  reattempt_scheduled: number
  address_updated: number
  prepaid_pending: number
  rto_confirmed: number
  opted_out: number
  closed_politely: number
  delivered_count: number
  actionable_rescues: number
  rescued_pct: number
  median_time_to_resolve_min: number | null
  tms_operations: Record<string, number>
  reconciled_writes: number
  by_reason: Record<string, number>
  by_brand: Record<string, number>
  by_language: Record<string, number>
  economics: {
    cost_per_contact_inr: number
    total_contact_cost_inr: number
    cost_per_rescued_inr: number | null
    assumed_delivery_success_rate: number
    avg_rto_cost_inr: number
    estimated_avoided_rto_inr: number
    estimated_net_savings_inr: number
  }
  metric_note: string
}

export interface EvalReport {
  total_cases: number
  correct_cases: number
  overall_accuracy_pct: number
  reattempt_slot_date_exact: string
  invalid_pincode_rejection: string
  stop_compliance: string
  reminder_limit_compliance: string
  false_promise_violations: number
  pii_phone_leaks_in_replies: number
  by_language: Record<string, { total: number; correct: number; accuracy_pct: number }>
  by_reason_code: Record<string, { total: number; correct: number; accuracy_pct: number }>
  economics: {
    cost_per_contact_inr: number
    cost_per_rescued_inr: number | null
    estimated_avoided_rto_cost_inr: number
    estimated_net_savings_inr: number
  }
}
