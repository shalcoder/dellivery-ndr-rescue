import { useState } from 'react'
import {
  Check,
  Copy,
  Database,
  Gauge,
  Lock,
  RefreshCw,
  Server,
  Sparkles,
  Workflow,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { fmtDateTime } from '@/lib/format'
import type { HealthResponse } from '@/types'

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'https://dellivery-ndr-api-1rh4.onrender.com'

interface SystemHealthViewProps {
  health: HealthResponse | null
  onRefresh: () => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

export function SystemHealthView({ health, onRefresh, onToast }: SystemHealthViewProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null)

  async function copy(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedId(id)
      onToast('Copied to clipboard', 'success')
      window.setTimeout(() => setCopiedId(null), 1500)
    } catch {
      onToast('Copy failed', 'error')
    }
  }

  const startCurl = `curl -X POST ${API_BASE}/api/eval/conversations \\
  -H "Content-Type: application/json" \\
  -d '{"awb":"SHIPMENT_AWB","tms_api_key":"TMS_SANDBOX_KEY"}'`

  const msgCurl = `curl -X POST ${API_BASE}/api/eval/conversations/conv_123/messages \\
  -H "Content-Type: application/json" \\
  -d '{"text":"Please deliver tomorrow evening"}'`

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            TMS Reliability & Evaluator Contract
          </h2>
          <p className="text-xs text-muted-foreground">
            Live infrastructure telemetry, safety invariants, and exact automated grading endpoints.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={onRefresh}>
          <RefreshCw className="h-3.5 w-3.5" />
          Check Health
        </Button>
      </div>

      {/* Live Telemetry Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <TelemetryCard
          icon={<Database className="h-4 w-4 text-emerald-700" />}
          label="Supabase PostgreSQL"
          value={health?.database === 'connected' ? 'Connected' : 'Offline'}
          detail="Alembic head · TLS enforced"
          ok={health?.database === 'connected'}
        />
        <TelemetryCard
          icon={<Gauge className="h-4 w-4 text-sky-700" />}
          label="Shared Rate Limiter"
          value={health?.rate_limiter_backend ?? 'database'}
          detail={`${health?.tms_rate_limit_rpm ?? 28} req/min per API key`}
          ok
        />
        <TelemetryCard
          icon={<Sparkles className="h-4 w-4 text-teal-700" />}
          label="NLU Engine"
          value={health?.llm_provider === 'gemini' ? 'Gemini 2.5 Flash' : 'Deterministic'}
          detail="PII-masked · local fallback"
          ok
        />
        <TelemetryCard
          icon={<Workflow className="h-4 w-4 text-amber-700" />}
          label="Transactional Outbox"
          value={`${health?.outbox_pending ?? 0} pending`}
          detail={`Last worker beat: ${fmtDateTime(health?.worker_last_heartbeat)}`}
          ok={(health?.outbox_pending ?? 0) === 0}
        />
      </div>

      {/* Exact Evaluator Endpoints */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border pb-3">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant="success" className="font-mono text-[10px]">POST</Badge>
                <CardTitle className="font-mono text-xs font-semibold">
                  /api/eval/conversations
                </CardTitle>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Fetches shipment NDR from TMS using caller key and opens multilingual conversation.
              </p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => void copy('start', startCurl)}
              aria-label="Copy start conversation curl"
            >
              {copiedId === 'start' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            </Button>
          </CardHeader>
          <CardContent className="pt-4">
            <pre className="ops-scroll overflow-x-auto rounded-lg border border-border bg-slate-950 p-3.5 text-[11px] leading-relaxed text-slate-100">
              {startCurl}
            </pre>
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border pb-3">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant="success" className="font-mono text-[10px]">POST</Badge>
                <CardTitle className="font-mono text-xs font-semibold">
                  /api/eval/conversations/{'{id}'}/messages
                </CardTitle>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Completes intent parsing, deterministic validation, and idempotent TMS write-back before replying.
              </p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => void copy('msg', msgCurl)}
              aria-label="Copy send message curl"
            >
              {copiedId === 'msg' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            </Button>
          </CardHeader>
          <CardContent className="pt-4">
            <pre className="ops-scroll overflow-x-auto rounded-lg border border-border bg-slate-950 p-3.5 text-[11px] leading-relaxed text-slate-100">
              {msgCurl}
            </pre>
          </CardContent>
        </Card>
      </div>

      {/* Engineering Invariants */}
      <Card className="shadow-none">
        <CardHeader className="border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-slate-700" />
            <CardTitle className="text-sm font-semibold">Production Safety Invariants</CardTitle>
          </div>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 pt-4 md:grid-cols-3">
          <Invariant
            title="Reconcile Before Retry"
            desc="On timeout or 5xx during a TMS write, GET /v1/shipments/{awb} reconciles actual state before retrying with the same Idempotency-Key."
          />
          <Invariant
            title="LLM Never Mutates TMS"
            desc="Gemini extracts structured intent from PII-masked text only. A deterministic state machine & validators control every write-back."
          />
          <Invariant
            title="PII & Consent First"
            desc="Phone numbers and flat numbers are masked before logs or LLM prompts. STOP persists opt-out immediately and blocks all outreach."
          />
          <Invariant
            title="Strict Slot & Pincode Rules"
            desc="Only today to +3 days (IST), never Sunday. Pincodes are verified live against GET /v1/pincodes/{pincode} before address updates."
          />
          <Invariant
            title="Zero Fabricated Links"
            desc="Prepaid links come strictly from POST /v1/shipments/{awb}/payment-mode. No discounts, refunds, or free-delivery promises allowed."
          />
          <Invariant
            title="Honest Operational Metrics"
            desc="Reattempt scheduled, address updated, and prepaid link sent are tracked separately from TMS-verified DELIVERED shipments."
          />
        </CardContent>
      </Card>

      <div className="flex items-center gap-2 rounded-lg border border-border bg-muted/40 px-4 py-2.5 text-xs text-muted-foreground">
        <Lock className="h-3.5 w-3.5 shrink-0" />
        <span>
          Eval flag status:{' '}
          <strong className="text-foreground">
            ENABLE_EVAL_ENDPOINTS={String(health?.eval_endpoints_enabled ?? true)}
          </strong>{' '}
          · Environment: <strong className="text-foreground">{health?.environment ?? 'production'}</strong> ·
          Base API: <span className="font-mono text-foreground">{API_BASE}</span>
        </span>
      </div>
    </div>
  )
}

function TelemetryCard({
  icon,
  label,
  value,
  detail,
  ok,
}: {
  icon: React.ReactNode
  label: string
  value: string
  detail: string
  ok: boolean
}) {
  return (
    <Card className="shadow-none">
      <CardContent className="p-4">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          {icon}
        </div>
        <div className="mt-2 flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${ok ? 'bg-emerald-500' : 'bg-amber-500'}`} />
          <span className="text-sm font-semibold text-foreground">{value}</span>
        </div>
        <p className="mt-1 text-[11px] text-muted-foreground">{detail}</p>
      </CardContent>
    </Card>
  )
}

function Invariant({ title, desc }: { title: string; desc: string }) {
  return (
    <div className="rounded-lg border border-border bg-muted/30 p-3.5">
      <div className="text-xs font-semibold text-foreground">{title}</div>
      <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{desc}</p>
    </div>
  )
}
