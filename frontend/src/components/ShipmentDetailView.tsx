import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  Bell,
  Check,
  Copy,
  ExternalLink,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  UserX,
} from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState, ErrorState } from '@/components/ui/states'
import {
  fmtDateTime,
  fmtInr,
  OUTCOME_LABELS,
  REASON_META,
  statePillMeta,
} from '@/lib/format'
import type { ShipmentDetailResponse } from '@/types'

interface ShipmentDetailViewProps {
  awb: string
  onBack: () => void
  onOpenChat: (conversationId: string) => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

export function ShipmentDetailView({
  awb,
  onBack,
  onOpenChat,
  onToast,
}: ShipmentDetailViewProps) {
  const [detail, setDetail] = useState<ShipmentDetailResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [opsText, setOpsText] = useState('')
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const [confirmTakeover, setConfirmTakeover] = useState<'takeover' | 'release' | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.shipmentDetail(awb)
      setDetail(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load shipment details')
    } finally {
      setLoading(false)
    }
  }, [awb])

  useEffect(() => {
    void load()
  }, [load])

  const activeConv = detail?.conversations[0] ?? null

  const stepIndex = useMemo(() => {
    if (!detail) return 0
    if (detail.tms_operations.some((o) => o.status.includes('succeeded'))) return 4
    if (activeConv?.state === 'EXECUTING_TMS') return 3
    if (activeConv?.state === 'AWAITING_CONFIRMATION') return 2
    if (activeConv) return 1
    if (detail.shipment.tms_status === 'DELIVERED') return 4
    return 0
  }, [detail, activeConv])

  async function copy(id: string, value: string) {
    try {
      await navigator.clipboard.writeText(value)
      setCopiedId(id)
      window.setTimeout(() => setCopiedId(null), 1500)
    } catch {
      onToast('Copy failed', 'error')
    }
  }

  async function handleSync() {
    setBusy(true)
    try {
      const res = await api.syncShipment(awb)
      onToast(`TMS synced: status is ${res.tms_status}`, 'success')
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Sync failed', 'error')
    } finally {
      setBusy(false)
    }
  }

  async function handleStartChat() {
    setBusy(true)
    try {
      const res = await api.startConversation(awb)
      onToast('Started recovery conversation', 'success')
      await load()
      onOpenChat(res.conversation_id)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not start chat', 'error')
    } finally {
      setBusy(false)
    }
  }

  async function handleTakeoverAction() {
    if (!activeConv || !confirmTakeover) return
    setBusy(true)
    try {
      if (confirmTakeover === 'takeover') {
        await api.takeover(activeConv.conversation_id, 'Fatima (Ops Desk)')
        onToast('Human takeover enabled — AI replies paused.', 'info')
      } else {
        await api.release(activeConv.conversation_id, 'Fatima (Ops Desk)')
        onToast('Released back to automated assistant.', 'success')
      }
      setConfirmTakeover(null)
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Operation failed', 'error')
    } finally {
      setBusy(false)
    }
  }

  async function handleReminder() {
    if (!activeConv) return
    setBusy(true)
    try {
      const res = await api.sendReminder(activeConv.conversation_id)
      if (res.sent) onToast('Reminder 1/1 sent.', 'success')
      else onToast(`Reminder blocked: ${res.reason}`, 'info')
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Reminder failed', 'error')
    } finally {
      setBusy(false)
    }
  }

  async function handleOpsReply() {
    if (!activeConv || !opsText.trim()) return
    setBusy(true)
    try {
      await api.opsReply(activeConv.conversation_id, opsText.trim(), 'Fatima (Ops Desk)')
      setOpsText('')
      onToast('Operator reply saved to conversation.', 'success')
      await load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Reply failed', 'error')
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-28 w-full" />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Skeleton className="h-80 lg:col-span-2" />
          <Skeleton className="h-80" />
        </div>
      </div>
    )
  }

  if (error || !detail) {
    return <ErrorState message={error ?? 'Shipment not found'} onRetry={() => void load()} />
  }

  const s = detail.shipment
  const reason = REASON_META[s.reason_code]
  const tmsMeta = statePillMeta(s.tms_status)
  const convMeta = statePillMeta(s.conversation_state, s.human_takeover)

  return (
    <div className="space-y-5">
      {/* Header Bar */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Shipments
          </button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="font-mono text-xl font-bold tracking-tight text-foreground">{s.awb}</h2>
            <button
              type="button"
              onClick={() => void copy('awb', s.awb)}
              aria-label="Copy AWB"
              className="text-muted-foreground hover:text-foreground"
            >
              {copiedId === 'awb' ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
            </button>
            <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${tmsMeta.classes}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${tmsMeta.dot}`} />
              TMS: {s.tms_status}
            </span>
            <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${convMeta.classes}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${convMeta.dot}`} />
              {convMeta.label}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            {s.brand} · Attempt #{s.attempt_no} · {fmtInr(s.cod_amount)} {s.payment_mode} · Updated {fmtDateTime(s.updated_at)}
          </p>
        </div>

        {/* Section 8: Operator Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={handleSync} disabled={busy} className="bg-card">
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            Sync TMS
          </Button>
          {activeConv ? (
            <>
              <Button
                variant="outline"
                size="sm"
                disabled={busy || activeConv.opted_out || activeConv.reminder_count >= 1}
                onClick={handleReminder}
                className="bg-card"
              >
                <Bell className="h-3.5 w-3.5" />
                Reminder ({activeConv.reminder_count}/1)
              </Button>
              {activeConv.human_takeover ? (
                <Button
                  size="sm"
                  onClick={() => setConfirmTakeover('release')}
                  disabled={busy}
                  className="bg-emerald-700 text-white hover:bg-emerald-800"
                >
                  <UserCheck className="h-3.5 w-3.5" /> Release to AI
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setConfirmTakeover('takeover')}
                  disabled={busy}
                  className="border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
                >
                  <UserX className="h-3.5 w-3.5" /> Human Takeover
                </Button>
              )}
              <Button size="sm" onClick={() => onOpenChat(activeConv.conversation_id)}>
                <MessageSquare className="h-3.5 w-3.5" /> Open Studio
              </Button>
            </>
          ) : (
            <Button size="sm" onClick={handleStartChat} disabled={busy}>
              <MessageSquare className="h-3.5 w-3.5" /> Start Conversation
            </Button>
          )}
        </div>
      </div>

      {/* Section 4: Recovery Status Stepper */}
      <Card className="shadow-none">
        <CardContent className="p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-foreground">Recovery Lifecycle</span>
            <span className="text-muted-foreground">
              Outcome:{' '}
              <strong className="text-foreground">
                {s.outcome ? OUTCOME_LABELS[s.outcome] ?? s.outcome : 'Pending customer action'}
              </strong>
              {s.next_attempt ? ` · Scheduled ${s.next_attempt.date} (${s.next_attempt.slot})` : ''}
            </span>
          </div>
          <div className="grid grid-cols-5 gap-2">
            {['NDR Failed', 'Customer Chat', 'Confirmed', 'TMS Write-Back', 'Verified'].map((lbl, idx) => (
              <div key={lbl}>
                <div className={`h-1.5 rounded-full ${idx <= stepIndex ? 'bg-teal-700' : 'bg-muted'}`} />
                <div className={`mt-1.5 text-[10px] font-medium ${idx <= stepIndex ? 'text-foreground' : 'text-muted-foreground'}`}>
                  {lbl}
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Sections 1, 2, 3: Overview / Customer (Masked PII) / NDR Failure Reason */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card className="shadow-none">
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Shipment Overview
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-xs">
            <Row label="Brand" value={s.brand} />
            <Row label="NDR ID" value={s.ndr_id ?? '—'} mono />
            <Row label="Payment" value={`${s.payment_mode} · ${fmtInr(s.cod_amount)}`} />
            <Row label="City" value={s.address.city ?? '—'} />
            <Row
              label="Items"
              value={s.items.length ? s.items.map((i) => `${i.name ?? i.sku} ×${i.qty ?? 1}`).join(', ') : '—'}
            />
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Customer Information
            </CardTitle>
            <Badge variant="secondary" className="text-[10px]">PII MASKED</Badge>
          </CardHeader>
          <CardContent className="space-y-1.5 text-xs">
            <Row label="Name" value={s.customer_name ?? '—'} />
            <Row label="Phone" value={s.customer_phone_masked ?? '—'} mono />
            <Row label="Address" value={s.address.masked} mono />
            <Row label="Language" value={s.preferred_language.toUpperCase()} />
            <Row label="Opted Out" value={s.opted_out ? 'YES (STOP)' : 'No'} />
          </CardContent>
        </Card>

        <Card className="shadow-none">
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              NDR Failure Reason
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <span className={`inline-flex rounded border px-2 py-0.5 text-[11px] font-medium ${reason?.pillClass ?? ''}`}>
              {reason?.label ?? s.reason_code}
            </span>
            <p className="text-muted-foreground">{s.courier_remark ?? 'No courier remark recorded.'}</p>
            {s.payment_link && (
              <a
                href={s.payment_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-[11px] font-medium text-sky-900 hover:bg-sky-100"
              >
                Official TMS Payment Link <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Sections 5, 6, 7: Conversation + TMS Ledger + Timeline */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Conversation */}
        <Card className="flex flex-col shadow-none lg:col-span-7">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div>
              <CardTitle className="text-sm font-semibold">Customer Conversation</CardTitle>
              <p className="text-[11px] text-muted-foreground">
                {activeConv
                  ? `${activeConv.messages.length} messages · Language: ${activeConv.language.toUpperCase()} · State: ${activeConv.state}`
                  : 'No outreach sent yet'}
              </p>
            </div>
            {activeConv?.human_takeover && (
              <Badge variant="warning" className="gap-1">
                <ShieldAlert className="h-3 w-3" /> Human Owned
              </Badge>
            )}
          </CardHeader>
          <CardContent className="ops-scroll max-h-[380px] flex-1 space-y-2.5 overflow-auto p-4">
            {!activeConv ? (
              <EmptyState
                title="No conversation yet"
                description="Start a recovery conversation to reach this customer in their preferred language."
                actionLabel="Start Conversation"
                onAction={() => void handleStartChat()}
              />
            ) : (
              activeConv.messages.map((m, idx) => (
                <div
                  key={m.id ?? idx}
                  className={`rounded-lg border px-3 py-2 text-xs ${
                    m.role === 'customer'
                      ? 'ml-8 border-emerald-200 bg-emerald-50/70'
                      : m.role === 'human_ops'
                        ? 'mr-8 border-amber-200 bg-amber-50'
                        : 'mr-8 border-border bg-muted/35'
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                    <span>
                      {m.role === 'human_ops' ? 'Operator Reply' : m.role === 'agent' ? 'AI Assistant' : 'Customer'}
                    </span>
                    <span className="tabular-nums">{fmtDateTime(m.created_at)}</span>
                  </div>
                  <div className="whitespace-pre-wrap leading-relaxed text-foreground">{m.text}</div>
                </div>
              ))
            )}
          </CardContent>
          {activeConv && activeConv.human_takeover && !activeConv.opted_out && (
            <div className="flex items-center gap-2 border-t border-amber-200 bg-amber-50 p-3">
              <Input
                value={opsText}
                onChange={(e) => setOpsText(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void handleOpsReply()}
                placeholder="Write a manual operator reply..."
                className="h-8 bg-white text-xs"
              />
              <Button size="xs" disabled={busy || !opsText.trim()} onClick={handleOpsReply} className="bg-amber-700 text-white hover:bg-amber-800">
                Send
              </Button>
            </div>
          )}
        </Card>

        {/* TMS Write-Back Ledger + Timeline */}
        <div className="space-y-4 lg:col-span-5">
          <Card className="shadow-none">
            <CardHeader className="border-b border-border/70 pb-3">
              <CardTitle className="text-sm font-semibold">
                TMS Write-Back Ledger ({detail.tms_operations.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 p-4">
              {detail.tms_operations.length === 0 ? (
                <p className="py-4 text-center text-xs text-muted-foreground">
                  No mutating TMS calls executed for this shipment.
                </p>
              ) : (
                detail.tms_operations.map((op) => (
                  <div key={op.id} className="rounded-lg border border-border bg-muted/25 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[11px] font-semibold uppercase">{op.action_type}</span>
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
                        onClick={() => void copy(`op-${op.id}`, op.idempotency_key)}
                        aria-label="Copy idempotency key"
                        className="shrink-0 hover:text-foreground"
                      >
                        {copiedId === `op-${op.id}` ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                      </button>
                    </div>
                    <div className="mt-1 text-[10px] text-muted-foreground">
                      {op.endpoint_path} · Attempts: {op.attempts} · HTTP {op.last_http_status ?? '—'}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card className="shadow-none">
            <CardHeader className="border-b border-border/70 pb-3">
              <CardTitle className="text-sm font-semibold">
                Event Timeline ({detail.timeline.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="ops-scroll max-h-[260px] overflow-auto p-4">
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
            </CardContent>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={confirmTakeover !== null}
        title={confirmTakeover === 'takeover' ? 'Take over this conversation?' : 'Release back to AI assistant?'}
        description={
          confirmTakeover === 'takeover'
            ? 'Automated AI responses will immediately pause until you release control back.'
            : 'The automated assistant will resume responding to future customer messages.'
        }
        confirmLabel={confirmTakeover === 'takeover' ? 'Confirm Takeover' : 'Release to AI'}
        tone={confirmTakeover === 'takeover' ? 'warning' : 'default'}
        busy={busy}
        onConfirm={() => void handleTakeoverAction()}
        onCancel={() => setConfirmTakeover(null)}
      />
    </div>
  )
}

function Row({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <span className="shrink-0 text-muted-foreground">{label}</span>
      <span className={`text-right font-medium text-foreground ${mono ? 'font-mono text-[11px]' : ''}`}>
        {value}
      </span>
    </div>
  )
}
