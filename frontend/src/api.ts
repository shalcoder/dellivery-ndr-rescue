import type {
  AllowedDate,
  BrandPolicy,
  ConversationDetail,
  EvalReport,
  HealthResponse,
  MetricsResponse,
  ShipmentDetailResponse,
  ShipmentSummary,
} from './types'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''
const OPS_TOKEN_KEY = 'dlv_ops_token'

export function getOpsToken(): string {
  try {
    return window.sessionStorage.getItem(OPS_TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}

export function setOpsToken(token: string): void {
  try {
    const clean = token.trim()
    if (clean) window.sessionStorage.setItem(OPS_TOKEN_KEY, clean)
    else window.sessionStorage.removeItem(OPS_TOKEN_KEY)
  } catch {
    // ignore storage errors in restricted contexts
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getOpsToken()
  const resp = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (resp.status === 401) {
    window.dispatchEvent(new CustomEvent('dlv:auth-required'))
  }
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(body.detail || `HTTP ${resp.status}`)
  }
  return resp.json() as Promise<T>
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  dates: () =>
    request<{ today_ist: string; allowed_dates: AllowedDate[]; slots: string[] }>('/api/meta/dates'),
  metrics: () => request<MetricsResponse>('/api/metrics'),
  shipments: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v))
    })
    return request<{
      data: ShipmentSummary[]
      page: number
      per_page: number
      total: number
      brands: string[]
    }>(`/api/shipments?${qs.toString()}`)
  },
  shipmentDetail: (awb: string) => request<ShipmentDetailResponse>(`/api/shipments/${encodeURIComponent(awb)}`),
  syncShipment: (awb: string) =>
    request<{ synced: boolean; awb: string; tms_status: string }>(
      `/api/shipments/${encodeURIComponent(awb)}/sync`,
      { method: 'POST' },
    ),
  pollTms: (body: { tms_api_key?: string; max_pages?: number }) =>
    request<{ pages_fetched: number; ingested: number; next_page: number | null }>('/api/tms/poll', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  seedSandboxNdr: (body: {
    tms_api_key?: string
    reason_code: string
    language: string
    customer_name: string
    start_chat: boolean
  }) =>
    request<{
      awb: string
      ndr_id: string
      conversation: { conversation_id: string; messages: { text: string }[] } | null
    }>('/api/sandbox/seed', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  startConversation: (awb: string, tms_api_key?: string) =>
    request<{ conversation_id: string; messages: { text: string }[]; language: string; state: string }>(
      '/api/conversations',
      {
        method: 'POST',
        body: JSON.stringify({ awb, tms_api_key }),
      },
    ),
  getConversation: (conversationId: string) =>
    request<ConversationDetail>(`/api/conversations/${encodeURIComponent(conversationId)}`),
  sendCustomerMessage: (conversationId: string, text: string) =>
    request<{
      messages: { text: string }[]
      state: string
      outcome: string | null
      pending_action?: Record<string, unknown> | null
      language?: string
    }>(`/api/conversations/${encodeURIComponent(conversationId)}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
  sendReminder: (conversationId: string) =>
    request<{ sent: boolean; reason?: string; state: string; messages: { text: string }[] }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/reminder`,
      { method: 'POST' },
    ),
  takeover: (conversationId: string, operator = 'Ops Desk') =>
    request<{ conversation_id: string; human_takeover: boolean; state: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/takeover`,
      { method: 'POST', body: JSON.stringify({ operator }) },
    ),
  release: (conversationId: string, operator = 'Ops Desk') =>
    request<{ conversation_id: string; human_takeover: boolean; state: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/release`,
      { method: 'POST', body: JSON.stringify({ operator }) },
    ),
  opsReply: (conversationId: string, text: string, operator = 'Ops Desk') =>
    request<{ conversation_id: string; state: string; text: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/ops-reply`,
      { method: 'POST', body: JSON.stringify({ operator, text }) },
    ),
  checkPincode: (pincode: string) =>
    request<{ pincode: string; valid: boolean; serviceable: boolean | null; source: string }>(
      `/api/pincodes/${encodeURIComponent(pincode)}`,
    ),
  evalReport: () => request<EvalReport>('/api/ops/eval-report'),
  brandPolicies: () => request<{ policies: BrandPolicy[] }>('/api/ops/brands/policies'),
  updateBrandPolicy: (
    brand: string,
    body: {
      default_language: BrandPolicy['default_language']
      allowed_slots: BrandPolicy['allowed_slots']
      reminder_enabled: boolean
    },
  ) =>
    request<BrandPolicy>(`/api/ops/brands/${encodeURIComponent(brand)}/policy`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
}
