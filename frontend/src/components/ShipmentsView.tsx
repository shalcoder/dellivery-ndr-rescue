import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
} from 'lucide-react'
import { api } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { TableRowsSkeleton } from '@/components/ui/skeleton'
import { EmptyState, ErrorState } from '@/components/ui/states'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  fmtDateTime,
  fmtInr,
  OUTCOME_LABELS,
  REASON_META,
  statePillMeta,
} from '@/lib/format'
import type { ShipmentSummary } from '@/types'

interface ShipmentsViewProps {
  onSelectShipment: (awb: string) => void
  onOpenChat: (conversationId: string) => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

const selectClass =
  'h-8 rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus-visible:border-ring focus-visible:outline-none'

type SortField = 'updated_at' | 'awb' | 'cod_amount' | 'attempt_no'

export function ShipmentsView({ onSelectShipment, onOpenChat, onToast }: ShipmentsViewProps) {
  const [rows, setRows] = useState<ShipmentSummary[]>([])
  const [brands, setBrands] = useState<string[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const perPage = 25

  const [search, setSearch] = useState('')
  const [reason, setReason] = useState('')
  const [brand, setBrand] = useState('')
  const [state, setState] = useState('')
  const [outcome, setOutcome] = useState('')
  const [dateFilter, setDateFilter] = useState<'all' | 'today' | '3d'>('all')
  const [sortBy, setSortBy] = useState<SortField>('updated_at')
  const [sortAsc, setSortAsc] = useState(false)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [seeding, setSeeding] = useState(false)
  const [polling, setPolling] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.shipments({
        search: search || undefined,
        reason_code: reason || undefined,
        brand: brand || undefined,
        state: state || undefined,
        outcome: outcome || undefined,
        page,
        per_page: perPage,
      })
      setRows(res.data)
      setTotal(res.total)
      setBrands(res.brands)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load shipments')
    } finally {
      setLoading(false)
    }
  }, [search, reason, brand, state, outcome, page])

  useEffect(() => {
    void load()
  }, [load])

  const displayed = useMemo(() => {
    let list = [...rows]
    if (dateFilter !== 'all') {
      const now = Date.now()
      const cutoff = dateFilter === 'today' ? 24 * 3600 * 1000 : 3 * 24 * 3600 * 1000
      list = list.filter((s) => {
        if (!s.updated_at) return false
        return now - new Date(s.updated_at).getTime() <= cutoff
      })
    }
    list.sort((a, b) => {
      let cmp = 0
      if (sortBy === 'awb') cmp = a.awb.localeCompare(b.awb)
      else if (sortBy === 'cod_amount') cmp = a.cod_amount - b.cod_amount
      else if (sortBy === 'attempt_no') cmp = a.attempt_no - b.attempt_no
      else cmp = (a.updated_at ?? '').localeCompare(b.updated_at ?? '')
      return sortAsc ? cmp : -cmp
    })
    return list
  }, [rows, dateFilter, sortBy, sortAsc])

  function toggleSort(field: SortField) {
    if (sortBy === field) setSortAsc((p) => !p)
    else {
      setSortBy(field)
      setSortAsc(field === 'awb')
    }
  }

  async function handlePoll() {
    setPolling(true)
    try {
      const res = await api.pollTms({ max_pages: 1 })
      onToast(`Synced ${res.ingested} NDR events.`, 'success')
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'TMS poll failed', 'error')
    } finally {
      setPolling(false)
    }
  }

  async function handleSeed() {
    setSeeding(true)
    try {
      const res = await api.seedSandboxNdr({
        reason_code: 'ADDRESS_ISSUE',
        language: 'hinglish',
        customer_name: 'Aarav Verma',
        start_chat: true,
      })
      onToast(`Created ${res.awb} and started conversation.`, 'success')
      await load()
      onSelectShipment(res.awb)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Seed failed', 'error')
    } finally {
      setSeeding(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / perPage))

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">
            Shipment Operations
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {total.toLocaleString('en-IN')} persisted NDR shipments · click any row to inspect details, TMS ledger, and timeline.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={handlePoll} disabled={polling} className="bg-card">
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? 'animate-spin' : ''}`} />
            Poll TMS
          </Button>
          <Button size="sm" onClick={handleSeed} disabled={seeding}>
            <Plus className="h-3.5 w-3.5" />
            New Sandbox NDR
          </Button>
        </div>
      </div>

      <Card className="overflow-hidden shadow-none">
        {/* Filter Bar */}
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/30 p-3">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
            <Input
              id="shipments-search"
              name="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search AWB, customer, brand, or city..."
              aria-label="Search shipments"
              className="h-8 bg-card pl-8 text-xs shadow-none"
            />
          </div>
          <select
            id="shipments-reason"
            aria-label="Filter by NDR reason"
            value={reason}
            onChange={(e) => {
              setReason(e.target.value)
              setPage(1)
            }}
            className={selectClass}
          >
            <option value="">All reasons</option>
            {Object.entries(REASON_META).map(([k, meta]) => (
              <option key={k} value={k}>{meta.short}</option>
            ))}
          </select>
          <select
            id="shipments-brand"
            aria-label="Filter by brand"
            value={brand}
            onChange={(e) => {
              setBrand(e.target.value)
              setPage(1)
            }}
            className={selectClass}
          >
            <option value="">All brands</option>
            {brands.map((b) => (
              <option key={b} value={b}>{b}</option>
            ))}
          </select>
          <select
            id="shipments-state"
            aria-label="Filter by status"
            value={state}
            onChange={(e) => {
              setState(e.target.value)
              setPage(1)
            }}
            className={selectClass}
          >
            <option value="">All statuses</option>
            <option value="UNCONTACTED">Uncontacted</option>
            <option value="AWAITING_RESPONSE">Awaiting Reply</option>
            <option value="AWAITING_CONFIRMATION">Awaiting Confirmation</option>
            <option value="AWAITING_PINCODE_CORRECTION">Fix Pincode</option>
            <option value="REMINDER_SENT">Reminder Sent</option>
            <option value="HUMAN_TAKEOVER">Human Takeover</option>
            <option value="ESCALATED_OPS">Escalated Ops</option>
            <option value="RESOLVED">Resolved</option>
            <option value="OPTED_OUT">Opted Out</option>
          </select>
          <select
            id="shipments-outcome"
            aria-label="Filter by outcome"
            value={outcome}
            onChange={(e) => {
              setOutcome(e.target.value)
              setPage(1)
            }}
            className={selectClass}
          >
            <option value="">All outcomes</option>
            {Object.entries(OUTCOME_LABELS).slice(0, 6).map(([k, label]) => (
              <option key={k} value={k}>{label}</option>
            ))}
          </select>
          <select
            id="shipments-date"
            aria-label="Filter by update date"
            value={dateFilter}
            onChange={(e) => setDateFilter(e.target.value as 'all' | 'today' | '3d')}
            className={selectClass}
          >
            <option value="all">Any date</option>
            <option value="today">Updated today (page)</option>
            <option value="3d">Last 3 days (page)</option>
          </select>
        </div>

        {/* Table Body */}
        {error ? (
          <div className="p-4">
            <ErrorState message={error} onRetry={() => void load()} />
          </div>
        ) : loading ? (
          <TableRowsSkeleton rows={8} />
        ) : displayed.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No matching shipments"
              description="Try clearing a filter or polling the TMS feed for open NDR events."
              actionLabel="Clear filters"
              onAction={() => {
                setSearch('')
                setReason('')
                setBrand('')
                setState('')
                setOutcome('')
                setDateFilter('all')
                setPage(1)
              }}
            />
          </div>
        ) : (
          <div className="ops-scroll overflow-x-auto">
            <Table className="text-xs">
              <TableHeader className="bg-muted/60">
                <TableRow className="hover:bg-transparent">
                  <TableHead className="px-4 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('awb')}
                      className="inline-flex cursor-pointer items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground"
                    >
                      AWB / Brand <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </TableHead>
                  <TableHead className="px-3 py-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Customer (Masked)
                  </TableHead>
                  <TableHead className="px-3 py-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    NDR Reason
                  </TableHead>
                  <TableHead className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('cod_amount')}
                      className="inline-flex cursor-pointer items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground"
                    >
                      COD <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </TableHead>
                  <TableHead className="px-3 py-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Status
                  </TableHead>
                  <TableHead className="px-3 py-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Recovery Outcome
                  </TableHead>
                  <TableHead className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('updated_at')}
                      className="inline-flex cursor-pointer items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground hover:text-foreground"
                    >
                      Last Updated <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </TableHead>
                  <TableHead className="px-4 py-2.5 text-right text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Actions
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {displayed.map((s) => {
                  const st = statePillMeta(s.conversation_state, s.human_takeover)
                  const meta = REASON_META[s.reason_code]
                  const needsHuman = s.human_takeover || s.conversation_state === 'ESCALATED_OPS'
                  return (
                    <TableRow
                      key={s.awb}
                      onClick={() => onSelectShipment(s.awb)}
                      className="cursor-pointer border-b border-border/70 transition-colors hover:bg-muted/40"
                    >
                      <TableCell className="px-4 py-2.5">
                        <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-foreground">
                          {needsHuman && (
                            <ShieldAlert className="h-3.5 w-3.5 text-amber-600" aria-label="Needs human attention" />
                          )}
                          {s.awb}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {s.brand} · {s.address.city ?? '—'} · Att #{s.attempt_no}
                        </div>
                      </TableCell>
                      <TableCell className="px-3 py-2.5">
                        <div className="font-medium text-foreground">{s.customer_name ?? '—'}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {s.customer_phone_masked ?? '—'}
                        </div>
                      </TableCell>
                      <TableCell className="px-3 py-2.5">
                        <span
                          className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                            meta?.pillClass ?? 'border-slate-200 bg-slate-50 text-slate-700'
                          }`}
                        >
                          {meta?.short ?? s.reason_code}
                        </span>
                      </TableCell>
                      <TableCell className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-foreground">
                        {fmtInr(s.cod_amount)}
                      </TableCell>
                      <TableCell className="px-3 py-2.5">
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium whitespace-nowrap ${st.classes}`}
                        >
                          <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                          {st.label}
                        </span>
                      </TableCell>
                      <TableCell className="px-3 py-2.5 text-[11px] text-foreground">
                        {s.outcome ? OUTCOME_LABELS[s.outcome] ?? s.outcome : <span className="text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell className="px-3 py-2.5 text-[11px] tabular-nums text-muted-foreground">
                        {fmtDateTime(s.updated_at)}
                      </TableCell>
                      <TableCell className="px-4 py-2.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button
                            variant="outline"
                            size="xs"
                            className="bg-card"
                            onClick={(e) => {
                              e.stopPropagation()
                              if (s.conversation_id) onOpenChat(s.conversation_id)
                              else onSelectShipment(s.awb)
                            }}
                          >
                            {s.conversation_id ? (
                              <>
                                <MessageSquare className="h-3 w-3" /> Chat
                              </>
                            ) : (
                              <>
                                <ExternalLink className="h-3 w-3" /> Inspect
                              </>
                            )}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}

        {/* Pagination Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-muted/20 px-4 py-2.5 text-xs text-muted-foreground">
          <span>
            Showing <strong className="text-foreground">{displayed.length}</strong> of{' '}
            <strong className="text-foreground">{total}</strong> shipments · Page{' '}
            <strong className="text-foreground">{page}</strong> of{' '}
            <strong className="text-foreground">{totalPages}</strong>
          </span>
          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="xs"
              className="bg-card"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </Button>
            <Button
              variant="outline"
              size="xs"
              className="bg-card"
              disabled={page >= totalPages || loading}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )
}
