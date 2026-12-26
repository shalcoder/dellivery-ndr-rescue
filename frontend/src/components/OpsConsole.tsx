import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Bell,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  UserCheck,
  UserX,
  IndianRupee,
} from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  fmtDateTime,
  fmtInr,
  OUTCOME_LABELS,
  REASON_META,
  statePillMeta,
} from '@/lib/format'
import type {
  EvalReport,
  MetricsResponse,
  ShipmentDetailResponse,
  ShipmentSummary,
} from '@/types'

interface OpsConsoleProps {
  onOpenChat: (conversationId: string) => void
  onOpenAnalytics: () => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

const selectClassName =
  'h-8 rounded-md border border-border bg-card px-2.5 text-xs text-foreground shadow-none transition-colors focus-visible:border-ring focus-visible:outline-none'

type QueueTab = 'all' | 'needs_action' | 'uncontacted' | 'resolved' | 'opted_out'

export function OpsConsole({ onOpenChat, onOpenAnalytics, onToast }: OpsConsoleProps) {
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null)
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null)
  const [shipments, setShipments] = useState<ShipmentSummary[]>([])
  const [brands, setBrands] = useState<string[]>([])
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null)
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null)
  const [detailTab, setDetailTab] = useState<'conversation' | 'ledger' | 'timeline'>('conversation')
  const [queueTab, setQueueTab] = useState<QueueTab>('all')

  const [search, setSearch] = useState('')
  const [reasonFilter, setReasonFilter] = useState('')
  const [brandFilter, setBrandFilter] = useState('')
  const [outcomeFilter, setOutcomeFilter] = useState('')

  const [loading, setLoading] = useState(false)
  const [polling, setPolling] = useState(false)
  const [seeding, setSeeding] = useState(false)
  const [opsText, setOpsText] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const [copiedKey, setCopiedKey] = useState<string | null>(null)

  const loadListAndMetrics = useCallback(async () => {
    setLoading(true)
    try {
      const [m, list] = await Promise.all([
        api.metrics(),
        api.shipments({
          search: search || undefined,
          reason_code: reasonFilter || undefined,
          brand: brandFilter || undefined,
          outcome: outcomeFilter || undefined,
          per_page: 60,
        }),
      ])
      setMetrics(m)
      setShipments(list.data)
      setBrands(list.brands)
      if (!selectedAwb && list.data.length > 0) {
        setSelectedAwb(list.data[0].awb)
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to load operations data', 'error')
    } finally {
      setLoading(false)
    }
  }, [search, reasonFilter, brandFilter, outcomeFilter, selectedAwb, onToast])

  const loadDetail = useCallback(
    async (awb: string) => {
      try {
        const res = await api.shipmentDetail(awb)
        setDetail(res)
      } catch (err) {
        onToast(err instanceof Error ? err.message : 'Failed to load shipment detail', 'error')
      }
    },
    [onToast],
  )

  useEffect(() => {
    void loadListAndMetrics()
  }, [loadListAndMetrics])

  useEffect(() => {
    api
      .evalReport()
      .then(setEvalReport)
      .catch(() => setEvalReport(null))
  }, [])

  useEffect(() => {
    if (selectedAwb) void loadDetail(selectedAwb)
  }, [selectedAwb, loadDetail])

  const queueCounts = useMemo(() => {
    const counts = { all: shipments.length, needs_action: 0, uncontacted: 0, resolved: 0, opted_out: 0 }
    for (const s of shipments) {
      if (s.opted_out || s.conversation_state === 'OPTED_OUT') counts.opted_out += 1
      else if (s.conversation_state === 'RESOLVED' || s.conversation_state === 'CLOSED_POLITELY') counts.resolved += 1
      else if (s.conversation_state === 'UNCONTACTED') counts.uncontacted += 1
      else counts.needs_action += 1
    }
    return counts
  }, [shipments])

  const filteredShipments = useMemo(() => {
    if (queueTab === 'all') return shipments
    return shipments.filter((s) => {
      if (queueTab === 'opted_out') return s.opted_out || s.conversation_state === 'OPTED_OUT'
      if (queueTab === 'resolved') return s.conversation_state === 'RESOLVED' || s.conversation_state === 'CLOSED_POLITELY'
      if (queueTab === 'uncontacted') return s.conversation_state === 'UNCONTACTED'
      return (
        !s.opted_out &&
        s.conversation_state !== 'OPTED_OUT' &&
        s.conversation_state !== 'RESOLVED' &&
        s.conversation_state !== 'CLOSED_POLITELY' &&
        s.conversation_state !== 'UNCONTACTED'
      )
    })
  }, [shipments, queueTab])

  const activeConv = detail?.conversations[0] ?? null

  async function copyText(id: string, value: string) {
    try {
      await navigator.clipboard.writeText(value)
      setCopiedKey(id)
      window.setTimeout(() => setCopiedKey(null), 1500)
    } catch {
      onToast('Copy failed', 'error')
    }
  }

  async function handlePollTms() {
    setPolling(true)
    try {
      const res = await api.pollTms({ max_pages: 1 })
      onToast(`Synced ${res.ingested} NDR events (${res.pages_fetched} page).`, 'success')
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'TMS poll failed', 'error')
    } finally {
      setPolling(false)
    }
  }

  async function handleSeedSandbox() {
    setSeeding(true)
    try {
      const res = await api.seedSandboxNdr({
        reason_code: 'ADDRESS_ISSUE',
        language: 'hinglish',
        customer_name: 'Aarav Verma',
        start_chat: true,
      })
      onToast(`Created ${res.awb} and opened recovery conversation.`, 'success')
      setSelectedAwb(res.awb)
      await loadListAndMetrics()
      await loadDetail(res.awb)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Sandbox seed failed', 'error')
    } finally {
      setSeeding(false)
    }
  }

  async function handleTakeover() {
    if (!activeConv) return
    setActionBusy(true)
    try {
      await api.takeover(activeConv.conversation_id, 'Fatima (Ops Desk)')
      onToast('Human takeover enabled — AI replies paused.', 'info')
      if (selectedAwb) await loadDetail(selectedAwb)
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Takeover failed', 'error')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleRelease() {
    if (!activeConv) return
    setActionBusy(true)
    try {
      await api.release(activeConv.conversation_id, 'Fatima (Ops Desk)')
      onToast('Released back to automated assistant.', 'success')
      if (selectedAwb) await loadDetail(selectedAwb)
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Release failed', 'error')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleSendReminder() {
    if (!activeConv) return
    setActionBusy(true)
    try {
      const res = await api.sendReminder(activeConv.conversation_id)
      if (res.sent) onToast('Reminder 1/1 sent.', 'success')
      else onToast(`Reminder blocked: ${res.reason}`, 'info')
      if (selectedAwb) await loadDetail(selectedAwb)
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Reminder failed', 'error')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleOpsReply() {
    if (!activeConv || !opsText.trim()) return
    setActionBusy(true)
    try {
      await api.opsReply(activeConv.conversation_id, opsText.trim(), 'Fatima (Ops Desk)')
      setOpsText('')
      onToast('Manual operator reply sent.', 'success')
      if (selectedAwb) await loadDetail(selectedAwb)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Reply failed', 'error')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleSyncShipment() {
    if (!selectedAwb) return
    setActionBusy(true)
    try {
      const res = await api.syncShipment(selectedAwb)
      onToast(`Synced ${res.awb}: TMS status is ${res.tms_status}`, 'success')
      await loadDetail(selectedAwb)
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'TMS sync failed', 'error')
    } finally {
      setActionBusy(false)
    }
  }

  async function handleStartOrOpenChat(s: ShipmentSummary) {
    if (s.conversation_id) {
      onOpenChat(s.conversation_id)
      return
    }
    try {
      const res = await api.startConversation(s.awb)
      await loadListAndMetrics()
      onOpenChat(res.conversation_id)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not start conversation', 'error')
    }
  }

  // Compute progress stepper index for selected shipment
  const stepIndex = useMemo(() => {
    if (!detail) return 0
    const s = detail.shipment
    if (detail.tms_operations.some((o) => o.status.includes('succeeded'))) return 4
    if (activeConv?.state === 'EXECUTING_TMS') return 3
    if (activeConv?.state === 'AWAITING_CONFIRMATION') return 2
    if (activeConv) return 1
    if (s.tms_status === 'DELIVERED') return 4
    return 0
  }, [detail, activeConv])

  return (
    <div className="space-y-4">
      {/* Page Action Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            NDR Operations Queue
          </h2>
          <p className="text-xs text-muted-foreground">
            First-attempt COD recovery, validated customer outcomes, and verified TMS write-backs.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={handlePollTms} disabled={polling} className="bg-card shadow-none">
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? 'animate-spin' : ''}`} />
            Poll TMS Feed
          </Button>
          <Button size="sm" onClick={handleSeedSandbox} disabled={seeding} className="shadow-none">
            <Plus className="h-3.5 w-3.5" />
            New Sandbox NDR
          </Button>
        </div>
      </div>

      {/* Asymmetric Executive KPI Strip (1 hero + 4 focused tiles) */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        <Card className="border-slate-900 bg-slate-900 text-white shadow-none lg:col-span-4">
          <CardContent className="flex h-full flex-col justify-between p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Actioned Rescue Rate
              </span>
              <Badge className="border-emerald-500/30 bg-emerald-500/15 text-[10px] text-emerald-300">
                Target &gt; 70%
              </Badge>
            </div>
            <div className="my-2 flex items-baseline gap-2.5">
              <span className="text-3xl font-bold tracking-tight tabular-nums">
                {metrics?.rescued_pct ?? 0}%
              </span>
              <span className="text-xs text-slate-300">
                {metrics?.actionable_rescues ?? 0} of {metrics?.contacted_count ?? 0} contacted
              </span>
            </div>
            <div className="flex items-center justify-between border-t border-white/10 pt-2.5 text-[11px] text-slate-300">
              <span>
                Est. avoided RTO:{' '}
                <strong className="font-semibold text-white">
                  {fmtInr(metrics?.economics.estimated_avoided_rto_inr, 0)}
                </strong>
              </span>
              <button
                type="button"
                onClick={onOpenAnalytics}
                className="font-medium text-emerald-300 hover:text-emerald-200"
              >
                View Economics →
              </button>
            </div>
          </CardContent>
        </Card>

        <div className="grid grid-cols-2 gap-3 lg:col-span-8 lg:grid-cols-4">
          <CompactKpi
            label="Contacted"
            value={metrics?.contacted_count ?? 0}
            sub={`of ${metrics?.total_shipments ?? 0} ingested`}
            icon={<Send className="h-3.5 w-3.5 text-slate-500" />}
          />
          <CompactKpi
            label="Actioned vs Delivered"
            value={`${metrics?.actionable_rescues ?? 0} / ${metrics?.delivered_count ?? 0}`}
            sub={`${metrics?.reattempt_scheduled ?? 0} reatt · ${metrics?.address_updated ?? 0} addr · ${metrics?.prepaid_pending ?? 0} link`}
            icon={<ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />}
          />
          <CompactKpi
            label="Median Resolve"
            value={metrics?.median_time_to_resolve_min != null ? `${metrics.median_time_to_resolve_min}m` : '—'}
            sub="SLA target < 120m"
            icon={<Clock className="h-3.5 w-3.5 text-sky-600" />}
          />
          <CompactKpi
            label="Cost / Rescued"
            value={metrics?.economics.cost_per_rescued_inr != null ? fmtInr(metrics.economics.cost_per_rescued_inr, 2) : '—'}
            sub={`Cap ₹10 · ${metrics?.reconciled_writes ?? 0} reconciled`}
            icon={<IndianRupee className="h-3.5 w-3.5 text-amber-600" />}
          />
        </div>
      </div>

      {/* Slim Eval Status Line */}
      {evalReport && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200/80 bg-emerald-50/70 px-3.5 py-2 text-[11px] text-emerald-950">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              300-Case Eval: {evalReport.overall_accuracy_pct}% ({evalReport.correct_cases}/{evalReport.total_cases})
            </span>
            <span>Pincode reject <strong>{evalReport.invalid_pincode_rejection}</strong></span>
            <span>STOP <strong>{evalReport.stop_compliance}</strong></span>
            <span>Reminder cap <strong>{evalReport.reminder_limit_compliance}</strong></span>
            <span>Promises <strong>{evalReport.false_promise_violations}</strong> · PII leaks <strong>{evalReport.pii_phone_leaks_in_replies}</strong></span>
          </div>
          <button
            type="button"
            onClick={onOpenAnalytics}
            className="font-semibold text-emerald-800 hover:underline"
          >
            Inspect matrix →
          </button>
        </div>
      )}

      {/* Main Split Workspace: Queue Table (left) + Sticky Shipment Inspector (right) */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card className="overflow-hidden shadow-none xl:col-span-7">
          {/* Queue Segment Tabs + Filters */}
          <div className="border-b border-border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 pt-2.5">
              <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Shipment queues">
                {(
                  [
                    ['all', 'All', queueCounts.all],
                    ['needs_action', 'Active', queueCounts.needs_action],
                    ['uncontacted', 'Uncontacted', queueCounts.uncontacted],
                    ['resolved', 'Resolved', queueCounts.resolved],
                    ['opted_out', 'Opted Out', queueCounts.opted_out],
                  ] as const
                ).map(([key, label, count]) => (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={queueTab === key}
                    onClick={() => setQueueTab(key)}
                    className={`inline-flex items-center gap-1.5 border-b-2 px-2.5 py-2 text-xs font-medium transition-colors ${
                      queueTab === key
                        ? 'border-slate-900 text-slate-900'
                        : 'border-transparent text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    <span>{label}</span>
                    <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-muted-foreground">
                      {count}
                    </span>
                  </button>
                ))}
              </div>
              <Button
                variant="ghost"
                size="xs"
                onClick={() => void loadListAndMetrics()}
                className="mb-1 text-xs text-muted-foreground"
              >
                <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
                Refresh
              </Button>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-border/60 bg-muted/30 px-3 py-2">
              <div className="relative min-w-[170px] flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
                <Input
                  id="ops-search"
                  name="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search AWB, brand, city..."
                  aria-label="Search shipments"
                  className="h-8 bg-card pl-8 text-xs shadow-none"
                />
              </div>
              <select
                id="ops-filter-reason"
                name="reason_code"
                value={reasonFilter}
                onChange={(e) => setReasonFilter(e.target.value)}
                aria-label="Filter by reason"
                className={selectClassName}
              >
                <option value="">All reasons</option>
                {Object.entries(REASON_META).map(([k, meta]) => (
                  <option key={k} value={k}>{meta.short}</option>
                ))}
              </select>
              <select
                id="ops-filter-brand"
                name="brand"
                value={brandFilter}
                onChange={(e) => setBrandFilter(e.target.value)}
                aria-label="Filter by brand"
                className={selectClassName}
              >
                <option value="">All brands</option>
                {brands.map((b) => (
                  <option key={b} value={b}>{b}</option>
                ))}
              </select>
              <select
                id="ops-filter-outcome"
                name="outcome"
                value={outcomeFilter}
                onChange={(e) => setOutcomeFilter(e.target.value)}
                aria-label="Filter by outcome"
                className={selectClassName}
              >
                <option value="">All outcomes</option>
                {Object.entries(OUTCOME_LABELS).slice(0, 6).map(([k, label]) => (
                  <option key={k} value={k}>{label}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="ops-scroll max-h-[590px] overflow-auto">
            <Table className="text-xs">
              <TableHeader className="sticky top-0 z-10 bg-muted/80 backdrop-blur">
                <TableRow className="hover:bg-transparent">
                  <TableHead className="px-3.5 py-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Shipment
                  </TableHead>
                  <TableHead className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Reason
                  </TableHead>
                  <TableHead className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Status
                  </TableHead>
                  <TableHead className="px-2.5 py-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Outcome
                  </TableHead>
                  <TableHead className="px-3 py-2 text-right text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Chat
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredShipments.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} className="px-4 py-12 text-center text-xs text-muted-foreground">
                      No shipments match this queue filter.
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredShipments.map((s) => {
                    const st = statePillMeta(s.conversation_state, s.human_takeover)
                    const reason = REASON_META[s.reason_code]
                    const selected = selectedAwb === s.awb
                    return (
                      <TableRow
                        key={s.awb}
                        onClick={() => setSelectedAwb(s.awb)}
                        className={`cursor-pointer border-b border-border/70 transition-colors ${
                          selected ? 'bg-slate-100/90 hover:bg-slate-100' : 'hover:bg-muted/40'
                        }`}
                      >
                        <TableCell className="px-3.5 py-2.5">
                          <div className="flex items-center gap-1.5">
                            {selected && <span className="h-4 w-0.5 rounded-full bg-slate-900" />}
                            <div>
                              <div className="font-mono text-[11px] font-semibold text-foreground">
                                {s.awb}
                              </div>
                              <div className="text-[11px] text-muted-foreground">
                                {s.brand} · {s.address.city ?? '—'} ·{' '}
                                <span className="tabular-nums">{fmtInr(s.cod_amount)}</span>
                              </div>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell className="px-2.5 py-2.5">
                          <span
                            className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                              reason?.pillClass ?? 'border-slate-200 bg-slate-50 text-slate-700'
                            }`}
                          >
                            {reason?.short ?? s.reason_code}
                          </span>
                        </TableCell>
                        <TableCell className="px-2.5 py-2.5">
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium whitespace-nowrap ${st.classes}`}
                          >
                            <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                            {st.label}
                          </span>
                        </TableCell>
                        <TableCell className="px-2.5 py-2.5">
                          {s.outcome ? (
                            <span className="text-[11px] font-medium text-foreground">
                              {OUTCOME_LABELS[s.outcome] ?? s.outcome}
                            </span>
                          ) : (
                            <span className="text-[11px] text-muted-foreground">—</span>
                          )}
                        </TableCell>
                        <TableCell className="px-3 py-2.5 text-right">
                          <Button
                            variant="outline"
                            size="xs"
                            className="bg-card text-[11px] shadow-none"
                            onClick={(e) => {
                              e.stopPropagation()
                              void handleStartOrOpenChat(s)
                            }}
                          >
                            <MessageSquare className="h-3 w-3" />
                            {s.conversation_id ? 'Open' : 'Start'}
                          </Button>
                        </TableCell>
                      </TableRow>
                    )
                  })
                )}
              </TableBody>
            </Table>
          </div>
        </Card>

        {/* Right Shipment Inspector */}
        <Card className="flex flex-col overflow-hidden shadow-none xl:col-span-5">
          {!detail ? (
            <div className="flex h-80 flex-col items-center justify-center p-6 text-center text-xs text-muted-foreground">
              Select a shipment from the queue to inspect conversation history, idempotency ledger, and timeline.
            </div>
          ) : (
            <>
              <div className="border-b border-border bg-muted/25 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold tracking-tight text-foreground">
                        {detail.shipment.awb}
                      </span>
                      <button
                        type="button"
                        onClick={() => void copyText('awb', detail.shipment.awb)}
                        aria-label="Copy AWB"
                        className="text-muted-foreground hover:text-foreground"
                      >
                        {copiedKey === 'awb' ? (
                          <Check className="h-3.5 w-3.5 text-emerald-600" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                      </button>
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {detail.shipment.brand} · Attempt #{detail.shipment.attempt_no} ·{' '}
                      <span className="tabular-nums">{fmtInr(detail.shipment.cod_amount)}</span> COD
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {(() => {
                      const tmsMeta = statePillMeta(detail.shipment.tms_status)
                      return (
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${tmsMeta.classes}`}
                        >
                          <span className={`h-1.5 w-1.5 rounded-full ${tmsMeta.dot}`} />
                          TMS: {detail.shipment.tms_status}
                        </span>
                      )
                    })()}
                    <Button
                      variant="outline"
                      size="icon"
                      onClick={handleSyncShipment}
                      disabled={actionBusy}
                      title="Sync latest state from TMS"
                      aria-label="Sync latest state from TMS"
                      className="h-7 w-7 bg-card"
                    >
                      <RefreshCw className={`h-3 w-3 ${actionBusy ? 'animate-spin' : ''}`} />
                    </Button>
                  </div>
                </div>

                {/* Compact Recovery Progress Stepper */}
                <div className="mt-3.5 flex items-center gap-1">
                  {['Failed', 'Chat', 'Confirmed', 'TMS Write', 'Verified'].map((lbl, idx) => (
                    <div key={lbl} className="flex-1">
                      <div
                        className={`h-1.5 rounded-full ${
                          idx <= stepIndex ? 'bg-emerald-600' : 'bg-border'
                        }`}
                      />
                      <div
                        className={`mt-1 text-[9px] font-medium uppercase tracking-wide ${
                          idx <= stepIndex ? 'text-foreground' : 'text-muted-foreground'
                        }`}
                      >
                        {lbl}
                      </div>
                    </div>
                  ))}
                </div>

                {/* PII-masked info grid */}
                <div className="mt-3.5 grid grid-cols-2 gap-2.5 rounded-lg border border-border bg-card p-3 text-xs">
                  <div>
                    <div className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      Customer
                      <span className="rounded bg-slate-100 px-1 py-0 text-[9px] text-slate-600">
                        MASKED
                      </span>
                    </div>
                    <div className="mt-0.5 font-medium text-foreground">
                      {detail.shipment.customer_name ?? '—'} ·{' '}
                      <span className="font-mono text-[11px]">
                        {detail.shipment.customer_phone_masked ?? '—'}
                      </span>
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      Scheduled / Outcome
                    </div>
                    <div className="mt-0.5 font-medium text-foreground">
                      {detail.shipment.next_attempt
                        ? `${detail.shipment.next_attempt.date} (${detail.shipment.next_attempt.slot})`
                        : detail.shipment.outcome
                          ? OUTCOME_LABELS[detail.shipment.outcome] ?? detail.shipment.outcome
                          : 'Pending'}
                    </div>
                  </div>
                  <div className="col-span-2 border-t border-border/60 pt-2">
                    <div className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      Address (Redacted in logs)
                    </div>
                    <div className="mt-0.5 truncate font-mono text-[11px] text-foreground">
                      {detail.shipment.address.masked}
                    </div>
                  </div>
                  {detail.shipment.payment_link && (
                    <div className="col-span-2 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-[11px] text-sky-900">
                      Official TMS Payment Link:{' '}
                      <span className="font-mono break-all">{detail.shipment.payment_link}</span>
                    </div>
                  )}
                </div>

                {/* Operator Controls */}
                {activeConv && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    {activeConv.human_takeover ? (
                      <Button
                        size="xs"
                        onClick={handleRelease}
                        disabled={actionBusy}
                        className="bg-emerald-600 text-white hover:bg-emerald-700"
                      >
                        <UserCheck className="h-3.5 w-3.5" /> Release to AI
                      </Button>
                    ) : (
                      <Button
                        size="xs"
                        variant="outline"
                        onClick={handleTakeover}
                        disabled={actionBusy}
                        className="border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
                      >
                        <UserX className="h-3.5 w-3.5" /> Human Takeover
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      size="xs"
                      onClick={handleSendReminder}
                      disabled={actionBusy || activeConv.opted_out || activeConv.reminder_count >= 1}
                      className="bg-card"
                    >
                      <Bell className="h-3 w-3" />
                      Reminder ({activeConv.reminder_count}/1)
                    </Button>
                    <button
                      type="button"
                      onClick={() => onOpenChat(activeConv.conversation_id)}
                      className="ml-auto text-xs font-medium text-teal-700 hover:text-teal-900"
                    >
                      Open in Chat →
                    </button>
                  </div>
                )}
              </div>

              <Tabs
                value={detailTab}
                onValueChange={(v) => setDetailTab(v as 'conversation' | 'ledger' | 'timeline')}
                className="flex flex-1 flex-col gap-0"
              >
                <TabsList className="h-auto w-full justify-start rounded-none border-b border-border bg-card p-0">
                  <TabsTrigger
                    value="conversation"
                    className="flex-1 rounded-none border-b-2 border-transparent py-2.5 text-xs data-[state=active]:border-slate-900 data-[state=active]:bg-transparent data-[state=active]:text-slate-900 data-[state=active]:shadow-none"
                  >
                    Conversation
                  </TabsTrigger>
                  <TabsTrigger
                    value="ledger"
                    className="flex-1 rounded-none border-b-2 border-transparent py-2.5 text-xs data-[state=active]:border-slate-900 data-[state=active]:bg-transparent data-[state=active]:text-slate-900 data-[state=active]:shadow-none"
                  >
                    TMS Ledger ({detail.tms_operations.length})
                  </TabsTrigger>
                  <TabsTrigger
                    value="timeline"
                    className="flex-1 rounded-none border-b-2 border-transparent py-2.5 text-xs data-[state=active]:border-slate-900 data-[state=active]:bg-transparent data-[state=active]:text-slate-900 data-[state=active]:shadow-none"
                  >
                    Timeline ({detail.timeline.length})
                  </TabsTrigger>
                </TabsList>

                <div className="ops-scroll max-h-[340px] flex-1 overflow-auto p-3.5">
                  <TabsContent value="conversation" className="mt-0 space-y-2">
                    {!activeConv ? (
                      <p className="py-8 text-center text-xs text-muted-foreground">
                        No conversation started yet.
                      </p>
                    ) : (
                      activeConv.messages.map((m, idx) => (
                        <div
                          key={m.id ?? idx}
                          className={`rounded-lg border px-3 py-2 text-xs ${
                            m.role === 'customer'
                              ? 'ml-8 border-emerald-200 bg-emerald-50/70 text-emerald-950'
                              : m.role === 'human_ops'
                                ? 'mr-8 border-amber-200 bg-amber-50 text-amber-950'
                                : 'mr-8 border-border bg-muted/40 text-foreground'
                          }`}
                        >
                          <div className="mb-0.5 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                            <span>{m.role === 'human_ops' ? 'Ops Desk' : m.role}</span>
                            <span className="tabular-nums">{fmtDateTime(m.created_at)}</span>
                          </div>
                          <div className="whitespace-pre-wrap leading-relaxed">{m.text}</div>
                        </div>
                      ))
                    )}
                  </TabsContent>

                  <TabsContent value="ledger" className="mt-0 space-y-2">
                    {detail.tms_operations.length === 0 ? (
                      <p className="py-8 text-center text-xs text-muted-foreground">
                        No TMS write operations recorded yet.
                      </p>
                    ) : (
                      detail.tms_operations.map((op) => (
                        <div
                          key={op.id}
                          className="rounded-lg border border-border bg-muted/25 p-3 text-xs"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-mono text-[11px] font-semibold uppercase text-foreground">
                              {op.action_type}
                            </span>
                            <Badge
                              variant={
                                op.status.includes('succeeded')
                                  ? 'success'
                                  : op.status === 'ambiguous'
                                    ? 'warning'
                                    : 'danger'
                              }
                              className="text-[10px]"
                            >
                              {op.status}
                            </Badge>
                          </div>
                          <div className="mt-1.5 flex items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
                            <span className="truncate">{op.idempotency_key}</span>
                            <button
                              type="button"
                              onClick={() => void copyText(`op-${op.id}`, op.idempotency_key)}
                              aria-label="Copy idempotency key"
                              className="shrink-0 hover:text-foreground"
                            >
                              {copiedKey === `op-${op.id}` ? (
                                <Check className="h-3 w-3 text-emerald-600" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                            </button>
                          </div>
                          <div className="mt-1 text-[10px] text-muted-foreground">
                            {op.endpoint_path} · Attempts: {op.attempts} · HTTP {op.last_http_status ?? '—'} ·{' '}
                            <span className="font-mono">{op.correlation_id}</span>
                          </div>
                        </div>
                      ))
                    )}
                  </TabsContent>

                  <TabsContent value="timeline" className="mt-0">
                    <div className="space-y-3 border-l border-border pl-3.5">
                      {detail.timeline.map((ev) => (
                        <div key={ev.id} className="relative text-xs">
                          <span className="absolute -left-[18px] top-1.5 h-2 w-2 rounded-full border border-card bg-slate-800" />
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[11px] font-semibold text-foreground">
                              {ev.event_type}
                            </span>
                            <span className="rounded bg-muted px-1.5 py-0.5 text-[9px] font-semibold uppercase text-muted-foreground">
                              {ev.source}
                            </span>
                          </div>
                          {ev.detail && <div className="mt-0.5 text-[11px] text-muted-foreground">{ev.detail}</div>}
                          <div className="mt-0.5 text-[10px] tabular-nums text-muted-foreground/80">
                            {fmtDateTime(ev.occurred_at)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </TabsContent>
                </div>
              </Tabs>

              {activeConv && activeConv.human_takeover && !activeConv.opted_out && (
                <div className="flex items-center gap-2 border-t border-amber-200 bg-amber-50 p-3">
                  <Input
                    id="ops-manual-reply"
                    name="ops_reply"
                    value={opsText}
                    onChange={(e) => setOpsText(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && void handleOpsReply()}
                    placeholder="Reply as Fatima (Ops Desk)..."
                    className="h-8 flex-1 border-amber-300 bg-card text-xs"
                  />
                  <Button
                    size="xs"
                    onClick={handleOpsReply}
                    disabled={actionBusy || !opsText.trim()}
                    className="bg-amber-600 text-white hover:bg-amber-700"
                  >
                    Send
                  </Button>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  )
}

function CompactKpi({
  label,
  value,
  sub,
  icon,
}: {
  label: string
  value: string | number
  sub: string
  icon: React.ReactNode
}) {
  return (
    <Card className="shadow-none">
      <CardContent className="flex h-full flex-col justify-between p-4">
        <div className="flex items-center justify-between gap-1">
          <span className="text-[11px] font-medium text-muted-foreground">{label}</span>
          {icon}
        </div>
        <div className="mt-2 text-2xl font-bold tracking-tight tabular-nums text-foreground">
          {value}
        </div>
        <div className="mt-1 truncate text-[11px] text-muted-foreground">{sub}</div>
      </CardContent>
    </Card>
  )
}
