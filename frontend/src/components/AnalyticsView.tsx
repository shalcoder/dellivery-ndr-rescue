import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  IndianRupee,
  Info,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
} from 'lucide-react'
import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { KpiGridSkeleton } from '@/components/ui/skeleton'
import { ErrorState } from '@/components/ui/states'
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
  const [error, setError] = useState<string | null>(null)

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      const [m, e] = await Promise.all([
        api.metrics(),
        api.evalReport().catch(() => null),
      ])
      setMetrics(m)
      setEvalReport(e)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load analytics'
      setError(msg)
      onToast(msg, 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (error) {
    return <ErrorState message={error} onRetry={() => void refresh()} />
  }

  const totalByReason = Object.values(metrics?.by_reason ?? {}).reduce((a, b) => a + b, 0)
  const sortedReasons = Object.entries(metrics?.by_reason ?? {}).sort((a, b) => b[1] - a[1])
  const sortedBrands = Object.entries(metrics?.by_brand ?? {}).sort((a, b) => b[1] - a[1])
  const maxBrand = sortedBrands[0]?.[1] ?? 1
  const deliveryRate =
    metrics && metrics.contacted_count > 0
      ? Math.round((metrics.delivered_count / metrics.contacted_count) * 1000) / 10
      : 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">
            Analytics & Business Intelligence
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Live conversion funnel, brand volume, unit economics, and the 300-case offline evaluation benchmark.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={loading} className="bg-card">
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {/* Explicit honesty banner */}
      <div className="flex items-start gap-2.5 rounded-lg border border-border bg-muted/40 px-3.5 py-2.5 text-xs text-muted-foreground">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-600" />
        <span>
          <strong className="text-foreground">Measurement standard:</strong> Recovery actions (reattempt scheduled, address updated, prepaid link sent) are tracked separately from confirmed deliveries (TMS status <code className="font-mono text-[11px] text-foreground">DELIVERED</code>). Avoided RTO and net savings are labeled as estimates based on configured assumptions.
        </span>
      </div>

      {loading || !metrics ? (
        <KpiGridSkeleton count={4} />
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <MetricTile
            label="Action / Delivery Rate"
            value={`${metrics.rescued_pct}% / ${deliveryRate}%`}
            hint={`${metrics.actionable_rescues} actioned · ${metrics.delivered_count} TMS delivered`}
            icon={<ShieldCheck className="h-4 w-4 text-teal-700" />}
          />
          <MetricTile
            label="Est. Cost per Rescue"
            value={metrics.economics.cost_per_rescued_inr != null ? fmtInr(metrics.economics.cost_per_rescued_inr, 2) : '—'}
            hint={`Finance cap ₹10 · ${fmtInr(metrics.economics.cost_per_contact_inr, 2)}/contact`}
            icon={<IndianRupee className="h-4 w-4 text-emerald-700" />}
          />
          <MetricTile
            label="Est. Avoided RTO"
            value={fmtInr(metrics.economics.estimated_avoided_rto_inr, 0)}
            hint={`${Math.round(metrics.economics.assumed_delivery_success_rate * 100)}% success × ₹${metrics.economics.avg_rto_cost_inr} avg RTO`}
            icon={<TrendingDown className="h-4 w-4 text-sky-700" />}
          />
          <MetricTile
            label="Est. Net Savings"
            value={fmtInr(metrics.economics.estimated_net_savings_inr, 0)}
            hint={`After ${fmtInr(metrics.economics.total_contact_cost_inr, 2)} total outreach`}
            icon={<CheckCircle2 className="h-4 w-4 text-slate-700" />}
          />
        </div>
      )}

      {/* Funnel + Reason + Brand */}
      {metrics && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <Card className="shadow-none lg:col-span-4">
            <CardHeader className="border-b border-border/70 pb-3">
              <CardTitle className="text-sm font-semibold">Contact-to-Recovery Funnel</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3.5 pt-4">
              {[
                { label: 'Total NDRs', count: metrics.total_shipments, pct: 100, color: 'bg-slate-800' },
                {
                  label: 'Contacted',
                  count: metrics.contacted_count,
                  pct: metrics.total_shipments ? Math.round((metrics.contacted_count / metrics.total_shipments) * 100) : 0,
                  color: 'bg-sky-700',
                },
                {
                  label: 'Resolved (All outcomes)',
                  count: metrics.resolved_count,
                  pct: metrics.contacted_count ? Math.round((metrics.resolved_count / metrics.contacted_count) * 100) : 0,
                  color: 'bg-slate-600',
                },
                {
                  label: 'Recovery Actioned',
                  count: metrics.actionable_rescues,
                  pct: metrics.contacted_count ? Math.round((metrics.actionable_rescues / metrics.contacted_count) * 100) : 0,
                  color: 'bg-teal-600',
                },
                {
                  label: 'Confirmed Delivered',
                  count: metrics.delivered_count,
                  pct: deliveryRate,
                  color: 'bg-emerald-600',
                },
              ].map((s) => (
                <div key={s.label} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-foreground">{s.label}</span>
                    <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                      {s.count} ({s.pct}%)
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-muted">
                    <div
                      className={`h-full rounded-full ${s.color}`}
                      style={{ width: `${Math.max(s.count > 0 ? 3 : 0, Math.min(100, s.pct))}%` }}
                    />
                  </div>
                </div>
              ))}
              <div className="border-t border-border/70 pt-3 text-[11px] text-muted-foreground">
                Median time to resolve:{' '}
                <strong className="text-foreground">
                  {metrics.median_time_to_resolve_min != null ? `${metrics.median_time_to_resolve_min} min` : '—'}
                </strong>
              </div>
            </CardContent>
          </Card>

          <Card className="shadow-none lg:col-span-4">
            <CardHeader className="border-b border-border/70 pb-3">
              <CardTitle className="text-sm font-semibold">NDR Reason Distribution</CardTitle>
              <p className="text-[11px] text-muted-foreground">{totalByReason} total ingested</p>
            </CardHeader>
            <CardContent className="space-y-3 pt-4">
              {sortedReasons.map(([code, count]) => {
                const meta = REASON_META[code]
                const pct = totalByReason > 0 ? Math.round((count / totalByReason) * 1000) / 10 : 0
                return (
                  <div key={code} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">{meta?.label ?? code}</span>
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {count} ({pct}%)
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div className={`h-full rounded-full ${meta?.barColor ?? 'bg-slate-600'}`} style={{ width: `${Math.max(2, pct)}%` }} />
                    </div>
                  </div>
                )
              })}
            </CardContent>
          </Card>

          <Card className="shadow-none lg:col-span-4">
            <CardHeader className="border-b border-border/70 pb-3">
              <CardTitle className="text-sm font-semibold">Brand NDR Volume</CardTitle>
              <p className="text-[11px] text-muted-foreground">Active D2C brands in Supabase</p>
            </CardHeader>
            <CardContent className="space-y-2.5 pt-4">
              {sortedBrands.slice(0, 10).map(([brand, count]) => {
                const pct = Math.round((count / maxBrand) * 100)
                return (
                  <div key={brand} className="grid grid-cols-12 items-center gap-2 text-xs">
                    <span className="col-span-5 truncate font-medium text-foreground">{brand}</span>
                    <div className="col-span-5 h-2 overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-slate-800" style={{ width: `${Math.max(3, pct)}%` }} />
                    </div>
                    <span className="col-span-2 text-right font-mono text-[11px] tabular-nums text-muted-foreground">
                      {count}
                    </span>
                  </div>
                )
              })}
            </CardContent>
          </Card>
        </div>
      )}

      {/* 300-Case Offline Eval Benchmark */}
      {evalReport && (
        <Card className="shadow-none">
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 border-b border-border/70 pb-4">
            <div>
              <CardTitle className="text-sm font-semibold">300-Case Offline Evaluation Benchmark</CardTitle>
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
                      <div className="h-full rounded-full bg-emerald-600" style={{ width: `${stat.accuracy_pct}%` }} />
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
                      <span className="font-medium text-foreground">{REASON_META[reason]?.short ?? reason}</span>
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {stat.correct}/{stat.total} · {stat.accuracy_pct}%
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-teal-600" style={{ width: `${stat.accuracy_pct}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-4 py-3 text-xs">
              <span className="text-muted-foreground">
                Benchmark Unit Economics:{' '}
                <strong className="text-foreground">{fmtInr(evalReport.economics.cost_per_rescued_inr, 2)} / rescued</strong>{' '}
                (messaging {fmtInr(evalReport.economics.cost_per_contact_inr, 2)}/contact)
              </span>
              <span className="font-semibold text-emerald-800">
                Est. Avoided RTO {fmtInr(evalReport.economics.estimated_avoided_rto_cost_inr, 0)} · Net Savings{' '}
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
}: {
  label: string
  value: string
  hint: string
  icon: React.ReactNode
}) {
  return (
    <Card className="shadow-none">
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-muted-foreground">{label}</span>
          {icon}
        </div>
        <div className="mt-2 text-2xl font-bold tracking-tight tabular-nums text-foreground">
          {value}
        </div>
        <p className="mt-1 text-[11px] text-muted-foreground">{hint}</p>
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
