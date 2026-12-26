import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { KpiGridSkeleton } from '@/components/ui/skeleton'
import { EmptyState, ErrorState } from '@/components/ui/states'
import {
  fmtDateTime,
  fmtInr,
  OUTCOME_LABELS,
  REASON_META,
  statePillMeta,
} from '@/lib/format'
import type { MetricsResponse, ShipmentSummary } from '@/types'

interface CommandCenterViewProps {
  onSelectShipment: (awb: string) => void
  onOpenChat: (conversationId: string) => void
  onNavigate: (view: 'shipments' | 'analytics' | 'reliability') => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

export function CommandCenterView({
  onSelectShipment,
  onOpenChat,
  onNavigate,
  onToast,
}: CommandCenterViewProps) {
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null)
  const [recentShipments, setRecentShipments] = useState<ShipmentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [polling, setPolling] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [m, list] = await Promise.all([
        api.metrics(),
        api.shipments({ per_page: 100 }),
      ])
      setMetrics(m)
      setRecentShipments(list.data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load command center metrics')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function handlePoll() {
    setPolling(true)
    try {
      const res = await api.pollTms({ max_pages: 1 })
      onToast(`Synced ${res.ingested} NDR events (${res.pages_fetched} page).`, 'success')
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'TMS poll failed', 'error')
    } finally {
      setPolling(false)
    }
  }

  // Real NDR attempt trend grouped strictly from actual shipment attempted_at dates
  const attemptTrend = useMemo(() => {
    const map = new Map<string, number>()
    for (const s of recentShipments) {
      if (!s.attempted_at) continue
      const day = s.attempted_at.slice(0, 10)
      map.set(day, (map.get(day) ?? 0) + 1)
    }
    return Array.from(map.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .slice(-8)
  }, [recentShipments])

  const maxTrend = Math.max(1, ...attemptTrend.map(([, c]) => c))

  // Critical exceptions requiring human review or opt-out verification
  const criticalExceptions = useMemo(
    () =>
      recentShipments.filter(
        (s) =>
          s.human_takeover ||
          s.conversation_state === 'ESCALATED_OPS' ||
          s.conversation_state === 'AWAITING_PINCODE_CORRECTION' ||
          s.conversation_state === 'REMINDER_SENT' ||
          s.opted_out,
      ),
    [recentShipments],
  )

  const pendingHumanCount = useMemo(
    () =>
      recentShipments.filter(
        (s) =>
          s.human_takeover ||
          s.conversation_state === 'ESCALATED_OPS' ||
          s.conversation_state === 'AWAITING_PINCODE_CORRECTION',
      ).length,
    [recentShipments],
  )

  const deliveryRecoveryRate =
    metrics && metrics.contacted_count > 0
      ? Math.round((metrics.delivered_count / metrics.contacted_count) * 1000) / 10
      : 0

  const funnel = metrics
    ? [
        { label: 'Total NDR Ingested', value: metrics.total_shipments, pct: 100, color: 'bg-slate-800' },
        {
          label: 'Customers Contacted',
          value: metrics.contacted_count,
          pct: metrics.total_shipments > 0 ? Math.round((metrics.contacted_count / metrics.total_shipments) * 100) : 0,
          color: 'bg-sky-700',
        },
        {
          label: 'Recovery Actioned (Reattempt / Addr / Link)',
          value: metrics.actionable_rescues,
          pct: metrics.contacted_count > 0 ? Math.round((metrics.actionable_rescues / metrics.contacted_count) * 100) : 0,
          color: 'bg-teal-600',
        },
        {
          label: 'TMS Confirmed Delivered',
          value: metrics.delivered_count,
          pct: metrics.contacted_count > 0 ? Math.round((metrics.delivered_count / metrics.contacted_count) * 100) : 0,
          color: 'bg-emerald-600',
        },
      ]
    : []

  const reasonTotal = Object.values(metrics?.by_reason ?? {}).reduce((a, b) => a + b, 0)
  const reasonRows = Object.entries(metrics?.by_reason ?? {}).sort((a, b) => b[1] - a[1])

  if (error) {
    return <ErrorState message={error} onRetry={() => void load()} />
  }

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">
            Operations Command Center
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Which deliveries are at risk, which customers can be recovered, and what requires intervention next.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={handlePoll} disabled={polling} className="bg-card">
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? 'animate-spin' : ''}`} />
            Sync TMS Feed
          </Button>
          <Button size="sm" onClick={() => onNavigate('shipments')}>
            Open Shipment Queue
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* 8-KPI Operational Grid (Action vs Delivery clearly separated) */}
      {loading || !metrics ? (
        <KpiGridSkeleton count={8} />
      ) : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatCard
            label="Total NDR Shipments"
            value={metrics.total_shipments.toLocaleString('en-IN')}
            sub="Persisted in PostgreSQL"
          />
          <StatCard
            label="Contacted Customers"
            value={metrics.contacted_count.toLocaleString('en-IN')}
            sub={`${metrics.total_shipments ? Math.round((metrics.contacted_count / metrics.total_shipments) * 1000) / 10 : 0}% outreach coverage`}
          />
          <StatCard
            label="Recovery Actions"
            value={metrics.actionable_rescues.toLocaleString('en-IN')}
            sub={`${metrics.reattempt_scheduled} reatt · ${metrics.address_updated} addr · ${metrics.prepaid_pending} link`}
            accent="emerald"
          />
          <StatCard
            label="Confirmed Deliveries"
            value={metrics.delivered_count.toLocaleString('en-IN')}
            sub="TMS status DELIVERED only"
          />
          <StatCard
            label="Pending Human Interventions"
            value={pendingHumanCount.toLocaleString('en-IN')}
            sub="Takeover, escalated, or pincode fix"
            accent={pendingHumanCount > 0 ? 'amber' : undefined}
          />
          <StatCard
            label="Action / Delivery Rate"
            value={`${metrics.rescued_pct}% / ${deliveryRecoveryRate}%`}
            sub="Actioned vs confirmed delivery"
          />
          <StatCard
            label="Median Resolution Time"
            value={metrics.median_time_to_resolve_min != null ? `${metrics.median_time_to_resolve_min}m` : '—'}
            sub="Target SLA: < 120 min"
            icon={<Clock className="h-3.5 w-3.5 text-muted-foreground" />}
          />
          <StatCard
            label="Est. RTO Savings"
            value={fmtInr(metrics.economics.estimated_avoided_rto_inr, 0)}
            sub={`Estimate · Net ${fmtInr(metrics.economics.estimated_net_savings_inr, 0)}`}
            badge="EST"
            accent="emerald"
          />
        </div>
      )}

      {/* Middle Row: NDR Trend + Recovery Funnel */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="shadow-none lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div>
              <CardTitle className="text-sm font-semibold">NDR Attempt Date Distribution</CardTitle>
              <p className="text-[11px] text-muted-foreground">
                Real `attempted_at` timestamps across latest {recentShipments.length} ingested shipments
              </p>
            </div>
            <TrendingUp className="h-4 w-4 text-muted-foreground" />
          </CardHeader>
          <CardContent className="pt-5">
            {attemptTrend.length === 0 ? (
              <EmptyState
                title="No attempt timestamps yet"
                description="Sync the TMS feed to populate NDR attempt dates."
              />
            ) : (
              <div className="flex h-44 items-end gap-2 sm:gap-3">
                {attemptTrend.map(([day, count]) => {
                  const hPct = Math.max(8, Math.round((count / maxTrend) * 100))
                  return (
                    <div key={day} className="group flex flex-1 flex-col items-center gap-1.5">
                      <span className="font-mono text-[11px] font-medium tabular-nums text-foreground">
                        {count}
                      </span>
                      <div className="flex h-32 w-full items-end rounded-md bg-muted/50 px-1 pt-1">
                        <div
                          className="w-full rounded-t-sm bg-teal-700 transition-colors group-hover:bg-teal-600"
                          style={{ height: `${hPct}%` }}
                          title={`${day}: ${count} NDRs`}
                        />
                      </div>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {day.slice(5)}
                      </span>
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none lg:col-span-5">
          <CardHeader className="border-b border-border/70 pb-3">
            <CardTitle className="text-sm font-semibold">Recovery Funnel</CardTitle>
            <p className="text-[11px] text-muted-foreground">
              Actioned rescues are never counted as confirmed deliveries
            </p>
          </CardHeader>
          <CardContent className="space-y-3.5 pt-4">
            {funnel.map((stage) => (
              <div key={stage.label} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-foreground">{stage.label}</span>
                  <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                    {stage.value} ({stage.pct}%)
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className={`h-full rounded-full ${stage.color}`}
                    style={{ width: `${Math.max(stage.value > 0 ? 3 : 0, stage.pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      {/* Bottom Row: Failure Reasons + Critical Exceptions + Recent Activity */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="shadow-none lg:col-span-4">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <CardTitle className="text-sm font-semibold">Failure Reasons</CardTitle>
            <button
              type="button"
              onClick={() => onNavigate('analytics')}
              className="text-[11px] font-medium text-teal-700 hover:underline"
            >
              Deep dive →
            </button>
          </CardHeader>
          <CardContent className="space-y-3 pt-4">
            {reasonRows.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No records yet.</p>
            ) : (
              reasonRows.map(([code, count]) => {
                const meta = REASON_META[code]
                const pct = reasonTotal > 0 ? Math.round((count / reasonTotal) * 1000) / 10 : 0
                return (
                  <div key={code} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-foreground">{meta?.short ?? code}</span>
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {count} · {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                      <div
                        className={`h-full rounded-full ${meta?.barColor ?? 'bg-slate-600'}`}
                        style={{ width: `${Math.max(2, pct)}%` }}
                      />
                    </div>
                  </div>
                )
              })
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none lg:col-span-4">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              <CardTitle className="text-sm font-semibold">Critical Exceptions</CardTitle>
            </div>
            <Badge variant={criticalExceptions.length > 0 ? 'warning' : 'success'} className="text-[10px]">
              {criticalExceptions.length}
            </Badge>
          </CardHeader>
          <CardContent className="pt-3">
            {criticalExceptions.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-4 w-4 text-emerald-600" />}
                title="Queue clear"
                description="No escalations or opt-out flags in the current view."
              />
            ) : (
              <ul className="divide-y divide-border/70">
                {criticalExceptions.slice(0, 5).map((s) => {
                  const st = statePillMeta(s.conversation_state, s.human_takeover)
                  return (
                    <li key={s.awb} className="flex items-center justify-between gap-2 py-2.5">
                      <button
                        type="button"
                        onClick={() => onSelectShipment(s.awb)}
                        className="min-w-0 cursor-pointer text-left"
                      >
                        <div className="flex items-center gap-1.5 font-mono text-xs font-semibold text-foreground hover:text-teal-700">
                          <ShieldAlert className="h-3 w-3 text-rose-600" />
                          {s.awb}
                        </div>
                        <div className="truncate text-[11px] text-muted-foreground">
                          {s.brand} · {REASON_META[s.reason_code]?.short ?? s.reason_code}
                        </div>
                      </button>
                      <span className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${st.classes}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                        {st.label}
                      </span>
                    </li>
                  )
                })}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-none lg:col-span-4">
          <CardHeader className="border-b border-border/70 pb-3">
            <CardTitle className="text-sm font-semibold">Recent Activity</CardTitle>
          </CardHeader>
          <CardContent className="pt-3">
            {recentShipments.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No recent activity.</p>
            ) : (
              <ul className="divide-y divide-border/70">
                {recentShipments.slice(0, 5).map((s) => (
                  <li key={s.awb} className="flex items-center justify-between gap-2 py-2.5">
                    <button
                      type="button"
                      onClick={() => onSelectShipment(s.awb)}
                      className="min-w-0 cursor-pointer text-left"
                    >
                      <div className="font-mono text-xs font-semibold text-foreground hover:text-teal-700">
                        {s.awb}
                      </div>
                      <div className="truncate text-[11px] text-muted-foreground">
                        {s.outcome ? OUTCOME_LABELS[s.outcome] ?? s.outcome : s.conversation_state} ·{' '}
                        {fmtDateTime(s.updated_at)}
                      </div>
                    </button>
                    {s.conversation_id ? (
                      <Button
                        variant="ghost"
                        size="xs"
                        onClick={() => onOpenChat(s.conversation_id!)}
                        className="text-teal-700"
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                      </Button>
                    ) : (
                      <span className="text-[10px] text-muted-foreground">Pending</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function StatCard({
  label,
  value,
  sub,
  badge,
  accent,
  icon,
}: {
  label: string
  value: string
  sub: string
  badge?: string
  accent?: 'emerald' | 'amber'
  icon?: React.ReactNode
}) {
  const valueTone =
    accent === 'emerald'
      ? 'text-emerald-700'
      : accent === 'amber'
        ? 'text-amber-700'
        : 'text-foreground'
  return (
    <Card className="shadow-none">
      <CardContent className="p-4">
        <div className="flex items-center justify-between gap-1">
          <span className="text-[11px] font-medium text-muted-foreground">{label}</span>
          {badge ? (
            <Badge variant="outline" className="px-1.5 py-0 text-[9px] font-semibold uppercase tracking-wide">
              {badge}
            </Badge>
          ) : (
            icon
          )}
        </div>
        <div className={`mt-1.5 text-2xl font-bold tracking-tight tabular-nums ${valueTone}`}>
          {value}
        </div>
        <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{sub}</p>
      </CardContent>
    </Card>
  )
}
