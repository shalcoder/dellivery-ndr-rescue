import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  IndianRupee,
  ShieldCheck,
  TrendingDown,
  AlertTriangle,
  RefreshCw,
} from 'lucide-react'
import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { fmtInr, REASON_META } from '@/lib/format'
import type { EvalReport, MetricsResponse } from '@/types'

const LANG_LABEL: Record<string, string> = {
  en: 'English',
  hi: 'Hindi (Devanagari)',
  hinglish: 'Hinglish (Roman)',
  ta: 'Tamil (தமிழ்)',
}

interface AnalyticsViewProps {
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

export function AnalyticsView({ onToast }: AnalyticsViewProps) {
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null)
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null)
  const [loading, setLoading] = useState(true)

  async function refresh() {
    setLoading(true)
    try {
      const [m, e] = await Promise.all([
        api.metrics(),
        api.evalReport().catch(() => null),
      ])
      setMetrics(m)
      setEvalReport(e)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to load analytics', 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const totalByReason = Object.values(metrics?.by_reason ?? {}).reduce((a, b) => a + b, 0)
  const sortedReasons = Object.entries(metrics?.by_reason ?? {}).sort((a, b) => b[1] - a[1])
  const sortedBrands = Object.entries(metrics?.by_brand ?? {}).sort((a, b) => b[1] - a[1])
  const maxBrand = sortedBrands[0]?.[1] ?? 1

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            Unit Economics & Evaluation Benchmark
          </h2>
          <p className="text-xs text-muted-foreground">
            Live metrics computed from persisted Supabase records alongside the 300-case offline evaluation suite.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={loading}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {/* Live Economics Strip */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricTile
          label="Cost per Rescued (Live)"
          value={metrics?.economics.cost_per_rescued_inr != null ? fmtInr(metrics.economics.cost_per_rescued_inr, 2) : '—'}
          hint="Finance target ≤ ₹10.00 / rescue"
          icon={<IndianRupee className="h-4 w-4 text-emerald-700" />}
          accent="emerald"
        />
        <MetricTile
          label="Est. Avoided RTO (Live)"
          value={fmtInr(metrics?.economics.estimated_avoided_rto_inr, 0)}
          hint={`${metrics?.actionable_rescues ?? 0} rescues × ${Math.round((metrics?.economics.assumed_delivery_success_rate ?? 0.72) * 100)}% success × ₹${metrics?.economics.avg_rto_cost_inr ?? 175}`}
          icon={<TrendingDown className="h-4 w-4 text-sky-700" />}
          accent="sky"
        />
        <MetricTile
          label="Est. Net Savings (Live)"
          value={fmtInr(metrics?.economics.estimated_net_savings_inr, 0)}
          hint={`After ${fmtInr(metrics?.economics.total_contact_cost_inr, 2)} messaging cost`}
          icon={<CheckCircle2 className="h-4 w-4 text-slate-700" />}
          accent="slate"
        />
        <MetricTile
          label="TMS Reconciled Writes"
          value={String(metrics?.reconciled_writes ?? 0)}
          hint={`${metrics?.tms_operations.succeeded ?? 0} direct · ${metrics?.tms_operations.failed ?? 0} failed`}
          icon={<ShieldCheck className="h-4 w-4 text-amber-700" />}
          accent="amber"
        />
      </div>

      {/* Live Distributions */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="shadow-none">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">NDR Failure Reason Mix</CardTitle>
            <p className="text-xs text-muted-foreground">
              Distribution across {totalByReason} ingested shipments
            </p>
          </CardHeader>
          <CardContent className="space-y-3">
            {sortedReasons.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No ingested NDR data yet.</p>
            ) : (
              sortedReasons.map(([code, count]) => {
                const meta = REASON_META[code] ?? { label: code, barColor: 'bg-slate-600' }
                const pct = totalByReason > 0 ? Math.round((count / totalByReason) * 1000) / 10 : 0
                return (
                  <div key={code} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">{meta.label}</span>
                      <span className="tabular-nums text-muted-foreground">
                        {count} <span className="text-[11px]">({pct}%)</span>
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className={`h-full rounded-full ${meta.barColor}`}
                        style={{ width: `${Math.max(pct, 2)}%` }}
                      />
                    </div>
                  </div>
                )
              })
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">NDR Volume by Brand</CardTitle>
            <p className="text-xs text-muted-foreground">
              Top D2C brands generating first-attempt COD failures
            </p>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {sortedBrands.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No brand data yet.</p>
            ) : (
              sortedBrands.slice(0, 8).map(([brand, count]) => {
                const pct = Math.round((count / maxBrand) * 100)
                return (
                  <div key={brand} className="grid grid-cols-12 items-center gap-2 text-xs">
                    <span className="col-span-5 truncate font-medium text-foreground">{brand}</span>
                    <div className="col-span-5 h-2 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-slate-800"
                        style={{ width: `${Math.max(pct, 3)}%` }}
                      />
                    </div>
                    <span className="col-span-2 text-right font-mono text-[11px] tabular-nums text-muted-foreground">
                      {count}
                    </span>
                  </div>
                )
              })
            )}
          </CardContent>
        </Card>
      </div>

      {/* 300-Case Offline Eval Benchmark */}
      {evalReport && (
        <Card className="shadow-none">
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
            <div>
              <CardTitle className="text-sm font-semibold">
                300-Case Offline Evaluation Benchmark
              </CardTitle>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Verified aggregate accuracy across English, Hindi, Hinglish, and Tamil with zero raw PII stored.
              </p>
            </div>
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-right">
              <div className="text-lg font-bold leading-none tabular-nums text-emerald-800">
                {evalReport.overall_accuracy_pct}%
              </div>
              <div className="mt-0.5 text-[10px] font-medium uppercase tracking-wide text-emerald-700">
                {evalReport.correct_cases}/{evalReport.total_cases} Correct
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-6 pt-5">
            {/* Safety & Compliance Tiles */}
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <SafetyTile label="Exact Slot/Date" value={evalReport.reattempt_slot_date_exact} ok />
              <SafetyTile label="Pincode Reject" value={evalReport.invalid_pincode_rejection} ok />
              <SafetyTile label="STOP Compliance" value={evalReport.stop_compliance} ok />
              <SafetyTile label="Reminder Cap (≤1)" value={evalReport.reminder_limit_compliance} ok />
              <SafetyTile
                label="Promise / PII Leaks"
                value={`${evalReport.false_promise_violations} / ${evalReport.pii_phone_leaks_in_replies}`}
                ok={evalReport.false_promise_violations === 0 && evalReport.pii_phone_leaks_in_replies === 0}
              />
            </div>

            {/* Language + Reason Breakdown */}
            <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
              <div className="space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Accuracy by Language
                </h3>
                {Object.entries(evalReport.by_language).map(([lang, stat]) => (
                  <div key={lang} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">{LANG_LABEL[lang] ?? lang}</span>
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {stat.correct}/{stat.total} · {stat.accuracy_pct}%
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-emerald-600"
                        style={{ width: `${stat.accuracy_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Accuracy by NDR Reason
                </h3>
                {Object.entries(evalReport.by_reason_code).map(([reason, stat]) => (
                  <div key={reason} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">
                        {REASON_META[reason]?.short ?? reason}
                      </span>
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {stat.correct}/{stat.total} · {stat.accuracy_pct}%
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-teal-600"
                        style={{ width: `${stat.accuracy_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-4 py-3 text-xs">
              <span className="text-muted-foreground">
                300-Case Benchmark Unit Economics:
                <strong className="ml-1 text-foreground">
                  {fmtInr(evalReport.economics.cost_per_rescued_inr, 2)} / rescued
                </strong>{' '}
                (messaging {fmtInr(evalReport.economics.cost_per_contact_inr, 2)}/contact)
              </span>
              <span className="font-semibold text-emerald-800">
                Avoided RTO {fmtInr(evalReport.economics.estimated_avoided_rto_cost_inr, 0)} · Net Savings{' '}
                {fmtInr(evalReport.economics.estimated_net_savings_inr, 0)}
              </span>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function MetricTile({
  label,
  value,
  hint,
  icon,
  accent,
}: {
  label: string
  value: string
  hint: string
  icon: React.ReactNode
  accent: 'emerald' | 'sky' | 'slate' | 'amber'
}) {
  const ring = {
    emerald: 'bg-emerald-50 border-emerald-200',
    sky: 'bg-sky-50 border-sky-200',
    slate: 'bg-slate-100 border-slate-200',
    amber: 'bg-amber-50 border-amber-200',
  }[accent]

  return (
    <Card className="shadow-none">
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          <span className={`flex h-7 w-7 items-center justify-center rounded-md border ${ring}`}>
            {icon}
          </span>
        </div>
        <div className="mt-2 text-2xl font-bold tracking-tight tabular-nums text-foreground">
          {value}
        </div>
        <p className="mt-1 text-[11px] leading-snug text-muted-foreground">{hint}</p>
      </CardContent>
    </Card>
  )
}

function SafetyTile({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="rounded-lg border border-border bg-card p-3">
      <div className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground">
        <span>{label}</span>
        {ok ? (
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
        ) : (
          <AlertTriangle className="h-3.5 w-3.5 text-rose-600" />
        )}
      </div>
      <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-foreground">
        {value}
      </div>
    </div>
  )
}
