import { useCallback, useEffect, useState } from 'react'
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
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { fmtDateTime } from '@/lib/format'
import type { EvalReport, HealthResponse, MetricsResponse, ShipmentSummary } from '@/types'

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'https://dellivery-ndr-api-1rh4.onrender.com'

interface SystemHealthViewProps {
  health: HealthResponse | null
  onRefresh: () => void
  onSelectShipment: (awb: string) => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

export function SystemHealthView({
  health,
  onRefresh,
  onSelectShipment,
  onToast,
}: SystemHealthViewProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null)
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null)
  const [recentActioned, setRecentActioned] = useState<ShipmentSummary[]>([])

  const load = useCallback(async () => {
    try {
      const [m, e, list] = await Promise.all([
        api.metrics(),
        api.evalReport().catch(() => null),
        api.shipments({ per_page: 25 }),
      ])
      setMetrics(m)
      setEvalReport(e)
      setRecentActioned(list.data.filter((s) => Boolean(s.outcome)))
    } catch {
      // handled silently; health badge reflects outage
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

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

  const ops = metrics?.tms_operations ?? {}

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">
            TMS Reliability Center
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Backend health, database connectivity, worker heartbeat, outbox queue, idempotency ledger, and exact evaluator contracts.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="bg-card"
          onClick={() => {
            onRefresh()
            void load()
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Check Health
        </Button>
      </div>

      {/* Live Telemetry Grid */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <TelemetryCard
          icon={<Database className="h-4 w-4 text-emerald-700" />}
          label="Supabase PostgreSQL"
          value={health?.database === 'connected' ? 'Connected' : 'Offline'}
          detail="Alembic 0001 · TLS enforced"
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
          label="NLU Provider"
          value={health?.llm_provider === 'gemini' ? 'Gemini 2.5 Flash' : 'Deterministic'}
          detail="PII-masked · local fallback"
          ok
        />
        <TelemetryCard
          icon={<Workflow className="h-4 w-4 text-amber-700" />}
          label="Transactional Outbox"
          value={`${health?.outbox_pending ?? 0} pending`}
          detail={`Worker beat: ${fmtDateTime(health?.worker_last_heartbeat)}`}
          ok={(health?.outbox_pending ?? 0) === 0}
        />
      </div>

      {/* TMS Operation Status Breakdown + Recent Write-Backs */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="shadow-none lg:col-span-5">
          <CardHeader className="border-b border-border/70 pb-3">
            <CardTitle className="text-sm font-semibold">Idempotency Ledger Summary</CardTitle>
            <p className="text-[11px] text-muted-foreground">
              Persisted TMS write states across all API & worker executions
            </p>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 pt-4">
            <OpCounter label="Succeeded" value={ops.succeeded ?? 0} tone="emerald" />
            <OpCounter label="Reconciled OK" value={ops.reconciled_succeeded ?? 0} tone="teal" />
            <OpCounter label="Ambiguous" value={ops.ambiguous ?? 0} tone="amber" />
            <OpCounter label="Failed (4xx)" value={ops.failed ?? 0} tone="rose" />
          </CardContent>
        </Card>

        <Card className="shadow-none lg:col-span-7">
          <CardHeader className="border-b border-border/70 pb-3">
            <CardTitle className="text-sm font-semibold">Recent TMS-Actioned Shipments</CardTitle>
            <p className="text-[11px] text-muted-foreground">
              Click any row to inspect its Idempotency-Key, HTTP status, and correlation ID
            </p>
          </CardHeader>
          <CardContent className="pt-3">
            {recentActioned.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No actioned shipments yet.</p>
            ) : (
              <ul className="divide-y divide-border/70">
                {recentActioned.slice(0, 6).map((s) => (
                  <li key={s.awb} className="flex items-center justify-between gap-2 py-2.5 text-xs">
                    <button
                      type="button"
                      onClick={() => onSelectShipment(s.awb)}
                      className="min-w-0 cursor-pointer text-left"
                    >
                      <span className="font-mono font-semibold text-foreground hover:text-teal-700">
                        {s.awb}
                      </span>
                      <span className="ml-2 text-muted-foreground">{s.brand}</span>
                    </button>
                    <div className="flex items-center gap-2">
                      <Badge variant={s.opted_out ? 'danger' : 'success'} className="text-[10px]">
                        {s.outcome}
                      </Badge>
                      <span className="hidden font-mono text-[10px] text-muted-foreground sm:inline">
                        {fmtDateTime(s.updated_at)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Exact Evaluator Contracts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant="success" className="font-mono text-[10px]">POST</Badge>
                <CardTitle className="font-mono text-xs font-semibold">/api/eval/conversations</CardTitle>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Fetches NDR via caller key and opens multilingual conversation.
              </p>
            </div>
            <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => void copy('start', startCurl)} aria-label="Copy start curl">
              {copiedId === 'start' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            </Button>
          </CardHeader>
          <CardContent className="pt-4">
            <pre className="ops-scroll overflow-x-auto rounded-lg bg-[#14171f] p-3.5 text-[11px] leading-relaxed text-slate-100">
              {startCurl}
            </pre>
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div>
              <div className="flex items-center gap-2">
                <Badge variant="success" className="font-mono text-[10px]">POST</Badge>
                <CardTitle className="font-mono text-xs font-semibold">/api/eval/conversations/{'{id}'}/messages</CardTitle>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Completes NLU, validation, and idempotent TMS write-back before replying.
              </p>
            </div>
            <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => void copy('msg', msgCurl)} aria-label="Copy message curl">
              {copiedId === 'msg' ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            </Button>
          </CardHeader>
          <CardContent className="pt-4">
            <pre className="ops-scroll overflow-x-auto rounded-lg bg-[#14171f] p-3.5 text-[11px] leading-relaxed text-slate-100">
              {msgCurl}
            </pre>
          </CardContent>
        </Card>
      </div>

      {/* Eval Benchmark Summary + Invariants */}
      <Card className="shadow-none">
        <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-slate-700" />
            <CardTitle className="text-sm font-semibold">Safety & Reconciliation Invariants</CardTitle>
          </div>
          {evalReport && (
            <Badge variant="success" className="text-[10px]">
              Eval: {evalReport.correct_cases}/{evalReport.total_cases} ({evalReport.overall_accuracy_pct}%)
            </Badge>
          )}
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 pt-4 md:grid-cols-3">
          <Invariant title="Reconcile Before Retry" desc="On timeout or 5xx during a TMS write, GET /v1/shipments/{awb} reconciles actual state before retrying with the same Idempotency-Key." />
          <Invariant title="LLM Never Mutates TMS" desc="Gemini extracts structured intent from PII-masked text only. A deterministic state machine & validators execute every write-back." />
          <Invariant title="PII & Consent First" desc="Phones and house numbers are masked before logs or LLM prompts. STOP persists opt-out immediately and blocks future outreach." />
        </CardContent>
      </Card>

      <div className="flex items-center gap-2 rounded-lg border border-border bg-muted/40 px-4 py-2.5 text-xs text-muted-foreground">
        <Lock className="h-3.5 w-3.5 shrink-0" />
        <span>
          <strong className="text-foreground">ENABLE_EVAL_ENDPOINTS={String(health?.eval_endpoints_enabled ?? true)}</strong> ·
          Env: <strong className="text-foreground">{health?.environment ?? 'production'}</strong> ·
          API: <span className="font-mono text-foreground">{API_BASE}</span>
        </span>
      </div>
    </div>
  )
}

function TelemetryCard({ icon, label, value, detail, ok }: { icon: React.ReactNode; label: string; value: string; detail: string; ok: boolean }) {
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

function OpCounter({ label, value, tone }: { label: string; value: number; tone: 'emerald' | 'teal' | 'amber' | 'rose' }) {
  const styles = {
    emerald: 'border-emerald-200 bg-emerald-50/70 text-emerald-900',
    teal: 'border-teal-200 bg-teal-50/70 text-teal-900',
    amber: 'border-amber-200 bg-amber-50/70 text-amber-900',
    rose: 'border-rose-200 bg-rose-50/70 text-rose-900',
  }[tone]
  return (
    <div className={`rounded-lg border p-3 ${styles}`}>
      <div className="text-[11px] font-medium opacity-80">{label}</div>
      <div className="mt-1 font-mono text-2xl font-bold tabular-nums">{value}</div>
    </div>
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
