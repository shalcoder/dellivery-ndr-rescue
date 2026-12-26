import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  CheckCircle2,
  Clock,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  UserCheck,
  UserX,
} from 'lucide-react'
import { api } from '@/api'
import { Badge, type BadgeProps } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import type {
  EvalReport,
  MetricsResponse,
  ShipmentDetailResponse,
  ShipmentSummary,
} from '@/types'

interface OpsConsoleProps {
  onOpenChat: (conversationId: string) => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

const REASON_LABELS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Not Reachable',
  ADDRESS_ISSUE: 'Address Issue',
  CUSTOMER_REFUSED: 'Refused',
  FUTURE_DELIVERY_REQUESTED: 'Future Delivery',
  COD_NOT_READY: 'COD Not Ready',
}

function statusBadgeVariant(value: string): BadgeProps['variant'] {
  switch (value) {
    case 'RESOLVED':
    case 'REATTEMPT_SCHEDULED':
    case 'ADDRESS_UPDATED':
    case 'DELIVERED':
      return 'success'
    case 'OPTED_OUT':
    case 'AWAITING_PINCODE_CORRECTION':
    case 'RTO_CONFIRMED':
      return 'danger'
    case 'HUMAN_TAKEOVER':
    case 'ESCALATED_OPS':
      return 'warning'
    case 'PREPAID_PENDING':
    case 'AWAITING_CONFIRMATION':
      return 'info'
    default:
      return 'secondary'
  }
}

function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

const selectClassName =
  'border-input bg-background text-foreground h-9 rounded-md border px-2.5 text-xs shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/40 focus-visible:ring-[2px]'

export function OpsConsole({ onOpenChat, onToast }: OpsConsoleProps) {
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null)
  const [evalReport, setEvalReport] = useState<EvalReport | null>(null)
  const [shipments, setShipments] = useState<ShipmentSummary[]>([])
  const [brands, setBrands] = useState<string[]>([])
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null)
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null)
  const [detailTab, setDetailTab] = useState<'conversation' | 'ledger' | 'timeline'>('conversation')

  const [search, setSearch] = useState('')
  const [reasonFilter, setReasonFilter] = useState('')
  const [brandFilter, setBrandFilter] = useState('')
  const [stateFilter, setStateFilter] = useState('')
  const [outcomeFilter, setOutcomeFilter] = useState('')

  const [loading, setLoading] = useState(false)
  const [polling, setPolling] = useState(false)
  const [seeding, setSeeding] = useState(false)
  const [opsText, setOpsText] = useState('')
  const [actionBusy, setActionBusy] = useState(false)

  const loadListAndMetrics = useCallback(async () => {
    setLoading(true)
    try {
      const [m, list] = await Promise.all([
        api.metrics(),
        api.shipments({
          search: search || undefined,
          reason_code: reasonFilter || undefined,
          brand: brandFilter || undefined,
          state: stateFilter || undefined,
          outcome: outcomeFilter || undefined,
          per_page: 50,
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
  }, [search, reasonFilter, brandFilter, stateFilter, outcomeFilter, selectedAwb, onToast])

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

  const activeConv = detail?.conversations[0] ?? null

  async function handlePollTms() {
    setPolling(true)
    try {
      const res = await api.pollTms({ max_pages: 1 })
      onToast(`Polled ${res.pages_fetched} page(s), synced ${res.ingested} NDR events.`, 'success')
      await loadListAndMetrics()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'TMS poll failed (configure TMS_API_KEY)', 'error')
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
      onToast(`Created sandbox NDR ${res.awb} and started chat.`, 'success')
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
      onToast('Human takeover enabled — automated bot replies paused.', 'info')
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
      onToast('Conversation released back to automated assistant.', 'success')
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

  return (
    <div className="space-y-5">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <KpiCard
          label="Contacted"
          value={metrics?.contacted_count ?? 0}
          sub={`of ${metrics?.total_shipments ?? 0} ingested`}
          icon={<Send className="h-4 w-4 text-primary" />}
        />
        <KpiCard
          label="Resolved"
          value={metrics?.resolved_count ?? 0}
          sub={`${metrics?.rto_confirmed ?? 0} RTO · ${metrics?.opted_out ?? 0} opt-out`}
          icon={<CheckCircle2 className="h-4 w-4 text-muted-foreground" />}
        />
        <KpiCard
          label="Actioned Rescues"
          value={metrics?.actionable_rescues ?? 0}
          sub={`${metrics?.reattempt_scheduled ?? 0} reatt · ${metrics?.address_updated ?? 0} addr · ${metrics?.prepaid_pending ?? 0} link`}
          icon={<ArrowUpRight className="h-4 w-4 text-emerald-600" />}
        />
        <KpiCard
          label="Delivered (TMS)"
          value={metrics?.delivered_count ?? 0}
          sub="Verified DELIVERED only"
          icon={<ShieldCheck className="h-4 w-4 text-emerald-700" />}
        />
        <KpiCard
          label="Rescued %"
          value={`${metrics?.rescued_pct ?? 0}%`}
          sub={`Median TTR: ${metrics?.median_time_to_resolve_min != null ? `${metrics.median_time_to_resolve_min}m` : '—'}`}
          icon={<Clock className="h-4 w-4 text-primary" />}
        />
        <KpiCard
          label="Cost / Rescued"
          value={metrics?.economics.cost_per_rescued_inr != null ? `₹${metrics.economics.cost_per_rescued_inr}` : '—'}
          sub={`Target ≤ ₹10 · Reconciled: ${metrics?.reconciled_writes ?? 0}`}
          icon={<AlertTriangle className="h-4 w-4 text-amber-600" />}
        />
      </div>

      {/* Offline Eval & Economics Banner */}
      {evalReport && (
        <Card className="border-indigo-100 bg-indigo-50/70 shadow-none">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-xs text-indigo-950">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
              <span className="font-semibold">
                300-Case Eval Benchmark: {evalReport.overall_accuracy_pct}% accuracy ({evalReport.correct_cases}/{evalReport.total_cases})
              </span>
              <span>Pincode reject: <strong>{evalReport.invalid_pincode_rejection}</strong></span>
              <span>STOP compliance: <strong>{evalReport.stop_compliance}</strong></span>
              <span>Reminder cap: <strong>{evalReport.reminder_limit_compliance}</strong></span>
              <span>False promises: <strong>{evalReport.false_promise_violations}</strong></span>
              <span>PII leaks: <strong>{evalReport.pii_phone_leaks_in_replies}</strong></span>
            </div>
            <span className="font-medium text-indigo-700">
              Est. ₹{evalReport.economics.cost_per_rescued_inr ?? '—'}/rescue · Avoided RTO ₹
              {evalReport.economics.estimated_avoided_rto_cost_inr.toLocaleString('en-IN')}
            </span>
          </CardContent>
        </Card>
      )}

      {/* Search & Filter Toolbar */}
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-3 p-3">
          <div className="flex flex-1 flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                id="ops-search"
                name="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search AWB, brand, city..."
                aria-label="Search shipments"
                className="pl-8 text-xs"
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
              {Object.entries(REASON_LABELS).map(([k, label]) => (
                <option key={k} value={k}>{label}</option>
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
              <option value="reattempt_scheduled">Reattempt scheduled</option>
              <option value="address_updated">Address updated</option>
              <option value="prepaid_pending">Prepaid pending</option>
              <option value="rto_confirmed">RTO confirmed</option>
              <option value="opt_out">Opted out</option>
              <option value="close_politely">Closed politely</option>
            </select>
            <select
              id="ops-filter-state"
              name="state"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              aria-label="Filter by state"
              className={selectClassName}
            >
              <option value="">All states</option>
              <option value="UNCONTACTED">Uncontacted</option>
              <option value="AWAITING_RESPONSE">Awaiting reply</option>
              <option value="AWAITING_CONFIRMATION">Awaiting confirm</option>
              <option value="AWAITING_PINCODE_CORRECTION">Pincode fix</option>
              <option value="REMINDER_SENT">Reminder sent</option>
              <option value="HUMAN_TAKEOVER">Human takeover</option>
              <option value="ESCALATED_OPS">Escalated ops</option>
              <option value="RESOLVED">Resolved</option>
              <option value="OPTED_OUT">Opted out</option>
            </select>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={handlePollTms} disabled={polling}>
              <RefreshCw className={`h-3.5 w-3.5 ${polling ? 'animate-spin' : ''}`} />
              Poll TMS
            </Button>
            <Button size="sm" onClick={handleSeedSandbox} disabled={seeding}>
              <Plus className="h-3.5 w-3.5" />
              New Sandbox NDR
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Main Split View */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Shipments Table */}
        <Card className="overflow-hidden xl:col-span-7">
          <CardHeader className="flex-row items-center justify-between border-b border-border/60 py-2.5">
            <CardTitle className="text-sm">Live Shipments ({shipments.length})</CardTitle>
            <Button
              variant="ghost"
              size="xs"
              onClick={() => void loadListAndMetrics()}
              className="text-primary hover:text-primary"
            >
              {loading ? 'Refreshing...' : 'Refresh'}
            </Button>
          </CardHeader>
          <div className="max-h-[560px] overflow-auto">
            <Table>
              <TableHeader className="sticky top-0 bg-muted/90 backdrop-blur">
                <TableRow className="hover:bg-transparent">
                  <TableHead className="px-4">AWB / Brand</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead>State</TableHead>
                  <TableHead>Outcome</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {shipments.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} className="px-4 py-10 text-center text-sm text-muted-foreground">
                      No shipments ingested yet. Click <strong>Poll TMS</strong> or{' '}
                      <strong>New Sandbox NDR</strong> to begin.
                    </TableCell>
                  </TableRow>
                ) : (
                  shipments.map((s) => (
                    <TableRow
                      key={s.awb}
                      data-state={selectedAwb === s.awb ? 'selected' : undefined}
                      onClick={() => setSelectedAwb(s.awb)}
                      className="cursor-pointer data-[state=selected]:bg-indigo-50/70 hover:bg-indigo-50/40"
                    >
                      <TableCell className="px-4">
                        <div className="font-mono text-xs font-semibold text-foreground">{s.awb}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {s.brand} · {s.address.city ?? '—'} · ₹{s.cod_amount}
                        </div>
                      </TableCell>
                      <TableCell className="text-foreground/80">
                        {REASON_LABELS[s.reason_code] ?? s.reason_code}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={statusBadgeVariant(
                            s.human_takeover ? 'HUMAN_TAKEOVER' : s.conversation_state,
                          )}
                          className="text-[10px]"
                        >
                          {s.human_takeover ? 'HUMAN_TAKEOVER' : s.conversation_state}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        {s.outcome ? (
                          <Badge
                            variant={statusBadgeVariant(s.outcome.toUpperCase())}
                            className="text-[10px]"
                          >
                            {s.outcome}
                          </Badge>
                        ) : (
                          <span className="text-muted-foreground">Pending</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          variant="secondary"
                          size="xs"
                          onClick={(e) => {
                            e.stopPropagation()
                            void handleStartOrOpenChat(s)
                          }}
                          className="hover:bg-primary hover:text-primary-foreground"
                        >
                          {s.conversation_id ? 'Open Chat' : 'Start Chat'}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </Card>

        {/* Shipment Detail Drawer */}
        <Card className="overflow-hidden xl:col-span-5">
          {!detail ? (
            <div className="flex h-64 items-center justify-center p-6 text-sm text-muted-foreground">
              Select a shipment to inspect conversation, TMS ledger, and timeline.
            </div>
          ) : (
            <>
              <div className="border-b border-border/60 bg-muted/40 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-mono text-sm font-bold text-foreground">
                      {detail.shipment.awb}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {detail.shipment.brand} ·{' '}
                      {REASON_LABELS[detail.shipment.reason_code] ?? detail.shipment.reason_code} ·
                      Attempt #{detail.shipment.attempt_no}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge
                      variant={statusBadgeVariant(detail.shipment.tms_status)}
                      className="text-[10px] font-semibold"
                    >
                      TMS: {detail.shipment.tms_status}
                    </Badge>
                    <Button
                      variant="outline"
                      size="icon"
                      onClick={handleSyncShipment}
                      disabled={actionBusy}
                      title="Sync latest state from TMS"
                      aria-label="Sync latest state from TMS"
                      className="h-7 w-7"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>

                {/* PII-masked summary */}
                <div className="mt-3 grid grid-cols-2 gap-2 rounded-lg border border-border bg-card p-2.5 text-xs">
                  <div>
                    <span className="text-[10px] uppercase text-muted-foreground">
                      Customer (masked)
                    </span>
                    <div className="font-medium text-foreground">
                      {detail.shipment.customer_name ?? '—'} ·{' '}
                      {detail.shipment.customer_phone_masked ?? '—'}
                    </div>
                  </div>
                  <div>
                    <span className="text-[10px] uppercase text-muted-foreground">
                      Outcome / Schedule
                    </span>
                    <div className="font-medium text-foreground">
                      {detail.shipment.next_attempt
                        ? `${detail.shipment.next_attempt.date} (${detail.shipment.next_attempt.slot})`
                        : detail.shipment.outcome ?? 'Pending'}
                    </div>
                  </div>
                  <div className="col-span-2">
                    <span className="text-[10px] uppercase text-muted-foreground">
                      Address (PII masked in logs)
                    </span>
                    <div className="truncate text-foreground/80">
                      {detail.shipment.address.masked}
                    </div>
                  </div>
                  {detail.shipment.payment_link && (
                    <div className="col-span-2 rounded bg-sky-50 px-2 py-1 text-[11px] text-sky-800">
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
                        onClick={handleTakeover}
                        disabled={actionBusy}
                        className="bg-amber-500 text-white hover:bg-amber-600"
                      >
                        <UserX className="h-3.5 w-3.5" /> Human Takeover
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      size="xs"
                      onClick={handleSendReminder}
                      disabled={actionBusy || activeConv.opted_out || activeConv.reminder_count >= 1}
                    >
                      <Bell className="h-3.5 w-3.5" />
                      Reminder ({activeConv.reminder_count}/1)
                    </Button>
                    <Button
                      variant="link"
                      size="xs"
                      onClick={() => onOpenChat(activeConv.conversation_id)}
                      className="ml-auto px-0"
                    >
                      Preview in Chat →
                    </Button>
                  </div>
                )}
              </div>

              {/* Detail Sub-tabs */}
              <Tabs
                value={detailTab}
                onValueChange={(v) => setDetailTab(v as 'conversation' | 'ledger' | 'timeline')}
                className="flex flex-1 flex-col gap-0"
              >
                <TabsList className="grid h-9 w-full grid-cols-3 rounded-none border-b border-border bg-transparent p-0">
                  <TabsTrigger
                    value="conversation"
                    className="rounded-none border-b-2 border-transparent py-2 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:text-primary data-[state=active]:shadow-none"
                  >
                    Conversation
                  </TabsTrigger>
                  <TabsTrigger
                    value="ledger"
                    className="rounded-none border-b-2 border-transparent py-2 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:text-primary data-[state=active]:shadow-none"
                  >
                    TMS Ledger ({detail.tms_operations.length})
                  </TabsTrigger>
                  <TabsTrigger
                    value="timeline"
                    className="rounded-none border-b-2 border-transparent py-2 data-[state=active]:border-primary data-[state=active]:bg-transparent data-[state=active]:text-primary data-[state=active]:shadow-none"
                  >
                    Timeline ({detail.timeline.length})
                  </TabsTrigger>
                </TabsList>

                <TabsContent value="conversation" className="max-h-[360px] overflow-auto p-3.5">
                  <div className="space-y-2">
                    {!activeConv ? (
                      <p className="py-6 text-center text-xs text-muted-foreground">
                        No conversation started yet.
                      </p>
                    ) : (
                      activeConv.messages.map((m, idx) => (
                        <div
                          key={m.id ?? idx}
                          className={`rounded-lg px-3 py-2 text-xs ${
                            m.role === 'customer'
                              ? 'ml-8 border border-emerald-100 bg-emerald-50 text-emerald-950'
                              : m.role === 'human_ops'
                                ? 'mr-8 border border-amber-200 bg-amber-50 text-amber-950'
                                : 'mr-8 bg-muted text-foreground'
                          }`}
                        >
                          <div className="mb-0.5 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                            <span>{m.role === 'human_ops' ? 'Ops Desk' : m.role}</span>
                            <span>{fmtTime(m.created_at)}</span>
                          </div>
                          <div className="whitespace-pre-wrap">{m.text}</div>
                        </div>
                      ))
                    )}
                  </div>
                </TabsContent>

                <TabsContent value="ledger" className="max-h-[360px] overflow-auto p-3.5">
                  <div className="space-y-2">
                    {detail.tms_operations.length === 0 ? (
                      <p className="py-6 text-center text-xs text-muted-foreground">
                        No TMS write operations executed yet.
                      </p>
                    ) : (
                      detail.tms_operations.map((op) => (
                        <div
                          key={op.id}
                          className="rounded-lg border border-border bg-muted/40 p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold uppercase text-foreground">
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
                              className="text-[10px] font-semibold"
                            >
                              {op.status}
                            </Badge>
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-muted-foreground break-all">
                            Key: {op.idempotency_key}
                          </div>
                          <div className="mt-0.5 text-[10px] text-muted-foreground">
                            {op.endpoint_path} · Attempts: {op.attempts} · HTTP{' '}
                            {op.last_http_status ?? '—'} · Corr: {op.correlation_id}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </TabsContent>

                <TabsContent value="timeline" className="max-h-[360px] overflow-auto p-3.5">
                  <div className="space-y-2 border-l-2 border-border pl-3">
                    {detail.timeline.map((ev) => (
                      <div key={ev.id} className="relative text-xs">
                        <span className="absolute -left-[17px] top-1.5 h-2 w-2 rounded-full bg-primary" />
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-foreground">{ev.event_type}</span>
                          <span className="text-[10px] uppercase text-muted-foreground">
                            {ev.source}
                          </span>
                        </div>
                        {ev.detail && (
                          <div className="text-[11px] text-muted-foreground">{ev.detail}</div>
                        )}
                        <div className="text-[10px] text-muted-foreground/80">
                          {fmtTime(ev.occurred_at)}
                        </div>
                      </div>
                    ))}
                  </div>
                </TabsContent>
              </Tabs>

              {/* Manual Ops Reply Composer */}
              {activeConv && activeConv.human_takeover && !activeConv.opted_out && (
                <div className="flex items-center gap-2 border-t border-amber-200 bg-amber-50/70 p-3">
                  <Input
                    value={opsText}
                    onChange={(e) => setOpsText(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && void handleOpsReply()}
                    placeholder="Reply as Fatima (Ops Desk)..."
                    className="h-8 flex-1 border-amber-300 bg-white text-xs focus-visible:border-amber-500"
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

function KpiCard({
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
    <Card>
      <CardContent className="p-3.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
            {label}
          </span>
          {icon}
        </div>
        <div className="mt-1.5 text-2xl font-bold tracking-tight text-foreground">{value}</div>
        <div className="mt-0.5 truncate text-[11px] text-muted-foreground">{sub}</div>
      </CardContent>
    </Card>
  )
}
