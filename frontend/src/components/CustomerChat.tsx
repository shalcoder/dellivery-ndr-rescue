import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  BadgeCheck,
  Ban,
  Bot,
  CalendarClock,
  CheckCheck,
  CreditCard,
  ExternalLink,
  Loader2,
  MapPin,
  Plus,
  Search,
  Send,
  ShieldAlert,
  UserCheck,
  UserX,
  XCircle,
} from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Input } from '@/components/ui/input'
import { EmptyState } from '@/components/ui/states'
import { fmtShortTime, OUTCOME_LABELS, REASON_META, statePillMeta } from '@/lib/format'
import type { AllowedDate, ConversationDetail, ShipmentSummary } from '@/types'

interface CustomerChatProps {
  initialConversationId: string | null
  onSelectShipment: (awb: string) => void
  onToast: (msg: string, tone?: 'info' | 'error' | 'success') => void
}

const LANG_OPTIONS = [
  { value: 'en', label: 'English' },
  { value: 'hinglish', label: 'Hinglish' },
  { value: 'hi', label: 'हिंदी' },
  { value: 'ta', label: 'தமிழ்' },
]

const REASON_OPTIONS = [
  { value: 'CUSTOMER_NOT_REACHABLE', label: 'Not reachable' },
  { value: 'ADDRESS_ISSUE', label: 'Address issue' },
  { value: 'COD_NOT_READY', label: 'COD not ready' },
  { value: 'FUTURE_DELIVERY_REQUESTED', label: 'Future delivery' },
  { value: 'CUSTOMER_REFUSED', label: 'Customer refused' },
]

const selectClassName =
  'h-8 w-full rounded-md border border-border bg-card px-2 text-xs text-foreground focus-visible:border-ring focus-visible:outline-none'

export function CustomerChat({
  initialConversationId,
  onSelectShipment,
  onToast,
}: CustomerChatProps) {
  const [recentShipments, setRecentShipments] = useState<ShipmentSummary[]>([])
  const [activeConvId, setActiveConvId] = useState<string | null>(initialConversationId)
  const [conv, setConv] = useState<ConversationDetail | null>(null)
  const [allowedDates, setAllowedDates] = useState<AllowedDate[]>([])
  const [search, setSearch] = useState('')
  const [draft, setDraft] = useState('')
  const [opsDraft, setOpsDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [busyOp, setBusyOp] = useState(false)

  const [panel, setPanel] = useState<'none' | 'slot' | 'address'>('none')
  const [selectedDate, setSelectedDate] = useState('')
  const [selectedSlot, setSelectedSlot] = useState<'morning' | 'afternoon' | 'evening'>('evening')

  const [addrLine1, setAddrLine1] = useState('')
  const [addrLandmark, setAddrLandmark] = useState('')
  const [addrPin, setAddrPin] = useState('')
  const [pinStatus, setPinStatus] = useState<{ ok: boolean; msg: string } | null>(null)

  const [newLang, setNewLang] = useState('en')
  const [newReason, setNewReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [creating, setCreating] = useState(false)

  const [confirmAction, setConfirmAction] = useState<'stop' | 'rto' | 'takeover' | 'release' | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const loadSidebar = useCallback(async () => {
    try {
      const res = await api.shipments({ per_page: 50 })
      const withConv = res.data.filter((s) => Boolean(s.conversation_id))
      setRecentShipments(withConv)
      if (!activeConvId && withConv.length > 0 && withConv[0].conversation_id) {
        setActiveConvId(withConv[0].conversation_id)
      }
    } catch {
      // silent refresh
    }
  }, [activeConvId])

  const loadConv = useCallback(
    async (cid: string) => {
      try {
        const data = await api.getConversation(cid)
        setConv(data)
      } catch (err) {
        onToast(err instanceof Error ? err.message : 'Failed to load conversation', 'error')
      }
    },
    [onToast],
  )

  useEffect(() => {
    if (initialConversationId) setActiveConvId(initialConversationId)
  }, [initialConversationId])

  useEffect(() => {
    void loadSidebar()
    api
      .dates()
      .then((d) => {
        setAllowedDates(d.allowed_dates)
        if (d.allowed_dates.length > 0) setSelectedDate(d.allowed_dates[0].date)
      })
      .catch(() => {})
  }, [loadSidebar])

  useEffect(() => {
    if (activeConvId) void loadConv(activeConvId)
  }, [activeConvId, loadConv])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [conv?.messages.length, sending])

  const filteredList = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return recentShipments
    return recentShipments.filter(
      (s) =>
        s.awb.toLowerCase().includes(q) ||
        s.brand.toLowerCase().includes(q) ||
        (s.customer_name ?? '').toLowerCase().includes(q),
    )
  }, [recentShipments, search])

  async function sendText(text: string) {
    if (!activeConvId || !text.trim() || sending) return
    setSending(true)
    setDraft('')
    setPanel('none')
    try {
      await api.sendCustomerMessage(activeConvId, text.trim())
      await loadConv(activeConvId)
      await loadSidebar()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to send message', 'error')
    } finally {
      setSending(false)
    }
  }

  async function handleOpsReply() {
    if (!activeConvId || !opsDraft.trim() || busyOp) return
    setBusyOp(true)
    try {
      await api.opsReply(activeConvId, opsDraft.trim(), 'Fatima (Ops Desk)')
      setOpsDraft('')
      await loadConv(activeConvId)
      await loadSidebar()
      onToast('Operator reply sent.', 'success')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Operator reply failed', 'error')
    } finally {
      setBusyOp(false)
    }
  }

  async function handleConfirmedAction() {
    if (!activeConvId || !confirmAction) return
    setBusyOp(true)
    try {
      if (confirmAction === 'stop') {
        await sendText('STOP')
      } else if (confirmAction === 'rto') {
        await sendText('I do not want it anymore, cancel it.')
      } else if (confirmAction === 'takeover') {
        await api.takeover(activeConvId, 'Fatima (Ops Desk)')
        onToast('Human takeover enabled — AI paused.', 'info')
        await loadConv(activeConvId)
        await loadSidebar()
      } else if (confirmAction === 'release') {
        await api.release(activeConvId, 'Fatima (Ops Desk)')
        onToast('Control returned to AI assistant.', 'success')
        await loadConv(activeConvId)
        await loadSidebar()
      }
      setConfirmAction(null)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Action failed', 'error')
    } finally {
      setBusyOp(false)
    }
  }

  async function handleCheckPincode() {
    if (!addrPin.trim()) return
    try {
      const res = await api.checkPincode(addrPin.trim())
      setPinStatus(
        res.valid && res.serviceable !== false
          ? { ok: true, msg: res.serviceable ? 'Serviceable' : 'Valid 6-digit format' }
          : { ok: false, msg: 'Invalid or not serviceable' },
      )
    } catch {
      setPinStatus({ ok: false, msg: 'Check failed' })
    }
  }

  async function handleCreateDemoChat() {
    setCreating(true)
    try {
      const res = await api.seedSandboxNdr({
        reason_code: newReason,
        language: newLang,
        customer_name: 'Priya Nair',
        start_chat: true,
      })
      if (res.conversation?.conversation_id) {
        setActiveConvId(res.conversation.conversation_id)
        await loadSidebar()
        onToast(`Started live ${newLang.toUpperCase()} chat for ${res.awb}`, 'success')
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to create sandbox NDR', 'error')
    } finally {
      setCreating(false)
    }
  }

  const isLocked = Boolean(conv?.opted_out)
  const isHumanMode = Boolean(conv?.human_takeover)
  const isTerminal = Boolean(
    conv && (conv.state === 'RESOLVED' || conv.state === 'CLOSED_POLITELY'),
  )
  const lastDetectedIntent = useMemo(() => {
    if (!conv) return null
    for (let i = conv.messages.length - 1; i >= 0; i--) {
      const intent = conv.messages[i].metadata?.intent
      if (typeof intent === 'string' && intent) return intent
    }
    return null
  }, [conv])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-foreground">
            Customer Conversation Studio
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Multilingual WhatsApp recovery workspace with live intent tracking, STOP enforcement, and human takeover.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left Conversation Rail */}
        <Card className="flex flex-col overflow-hidden shadow-none xl:col-span-3">
          <div className="space-y-2.5 border-b border-border bg-muted/25 p-3">
            <div className="grid grid-cols-2 gap-1.5">
              <select
                id="chat-new-reason"
                value={newReason}
                onChange={(e) => setNewReason(e.target.value)}
                aria-label="NDR reason"
                className={selectClassName}
              >
                {REASON_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
              <select
                id="chat-new-language"
                value={newLang}
                onChange={(e) => setNewLang(e.target.value)}
                aria-label="Conversation language"
                className={selectClassName}
              >
                {LANG_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            </div>
            <Button
              onClick={handleCreateDemoChat}
              disabled={creating}
              size="sm"
              className="w-full bg-[#075E54] text-white shadow-none hover:bg-[#064c44]"
            >
              {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              New Sandbox Chat
            </Button>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                id="chat-search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search conversations..."
                aria-label="Search conversations"
                className="h-8 bg-card pl-8 text-xs shadow-none"
              />
            </div>
          </div>

          <div className="ops-scroll max-h-[540px] flex-1 divide-y divide-border/70 overflow-auto">
            {filteredList.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No conversations"
                  description="Start a sandbox chat above to test the recovery flow."
                />
              </div>
            ) : (
              filteredList.map((s) => {
                const st = statePillMeta(s.conversation_state, s.human_takeover)
                const active = s.conversation_id === activeConvId
                return (
                  <button
                    key={s.awb}
                    type="button"
                    onClick={() => s.conversation_id && setActiveConvId(s.conversation_id)}
                    className={`w-full cursor-pointer px-3.5 py-3 text-left transition-colors ${
                      active ? 'bg-emerald-50/80' : 'hover:bg-muted/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-foreground">{s.awb}</span>
                      <Badge variant="outline" className="bg-card px-1.5 py-0 text-[9px] uppercase">
                        {s.preferred_language}
                      </Badge>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 text-[11px]">
                      <span className="truncate text-muted-foreground">{s.brand}</span>
                      <span className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0 text-[10px] font-medium ${st.classes}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                        {s.outcome ? OUTCOME_LABELS[s.outcome]?.split(' ')[0] ?? s.outcome : st.label}
                      </span>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </Card>

        {/* Center WhatsApp Chat Canvas */}
        <Card className="flex h-[670px] flex-col overflow-hidden border-border shadow-none xl:col-span-6">
          <div className="flex items-center justify-between bg-[#075E54] px-4 py-3 text-white">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-white/15 text-xs font-bold">
                DL
              </div>
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-semibold">Dellivery Support</span>
                  <BadgeCheck className="h-4 w-4 text-emerald-300" />
                  {conv && (
                    <span className="rounded bg-white/15 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                      {conv.language}
                    </span>
                  )}
                </div>
                <div className="text-[11px] text-emerald-100/90">
                  {conv
                    ? `${conv.awb} · ${isHumanMode ? 'Operator Owned' : 'AI Assistant'}`
                    : 'Verified NDR Recovery Desk'}
                </div>
              </div>
            </div>
            {conv && (
              <span className="rounded-full bg-white/15 px-2.5 py-1 text-[10px] font-medium">
                {conv.state}
              </span>
            )}
          </div>

          <div className="chat-wallpaper ops-scroll flex-1 space-y-2.5 overflow-auto p-4">
            {!conv ? (
              <div className="flex h-full items-center justify-center">
                <div className="rounded-xl border border-black/5 bg-white/90 px-5 py-4 text-center text-xs text-muted-foreground shadow-xs">
                  Select a conversation or start a fresh sandbox NDR on the left.
                </div>
              </div>
            ) : (
              <>
                {isHumanMode && (
                  <div className="mx-auto flex max-w-md items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 shadow-xs">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    Human takeover active ({conv.takeover_by ?? 'Ops Desk'}). AI replies are paused.
                  </div>
                )}

                {conv.messages.map((m, idx) => {
                  const isCustomer = m.role === 'customer'
                  const isOps = m.role === 'human_ops'
                  return (
                    <div
                      key={m.id ?? idx}
                      className={`flex ${isCustomer ? 'justify-end' : 'justify-start'}`}
                    >
                      <div
                        className={`max-w-[85%] rounded-xl px-3.5 py-2 text-[13px] shadow-xs ${
                          isCustomer
                            ? 'rounded-tr-xs bg-[#d9fdd3] text-slate-900'
                            : isOps
                              ? 'rounded-tl-xs border border-amber-200 bg-amber-50 text-slate-900'
                              : 'rounded-tl-xs bg-white text-slate-900'
                        }`}
                      >
                        {!isCustomer && (
                          <div className="mb-0.5 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                            {isOps ? (
                              <>
                                <UserCheck className="h-3 w-3 text-amber-700" />
                                <span className="text-amber-700">Operator Reply</span>
                              </>
                            ) : (
                              <>
                                <Bot className="h-3 w-3 text-teal-700" />
                                <span className="text-teal-700">AI Assistant</span>
                              </>
                            )}
                          </div>
                        )}
                        <div className="whitespace-pre-wrap leading-relaxed">{m.text}</div>
                        <div className="mt-1 flex items-center justify-end gap-1 text-[10px] tabular-nums text-slate-500">
                          <span>{fmtShortTime(m.created_at)}</span>
                          {isCustomer && <CheckCheck className="h-3 w-3 text-sky-600" />}
                        </div>
                      </div>
                    </div>
                  )
                })}

                {conv.shipment?.payment_link && (
                  <Card className="mx-auto max-w-sm border-sky-200 bg-card shadow-xs">
                    <CardContent className="p-3.5">
                      <div className="flex items-center gap-2 text-xs font-semibold text-sky-900">
                        <CreditCard className="h-4 w-4 text-sky-600" /> Official TMS Payment Link
                      </div>
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        Issued directly by Dellivery TMS (never fabricated).
                      </p>
                      <a
                        href={conv.shipment.payment_link}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-sky-700 py-2 text-xs font-medium text-white hover:bg-sky-800"
                      >
                        Open Payment Link <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </CardContent>
                  </Card>
                )}

                {conv.state === 'AWAITING_CONFIRMATION' && conv.pending_action && !isLocked && (
                  <Card className="mx-auto max-w-sm border-slate-300 bg-card shadow-sm">
                    <CardContent className="p-3.5">
                      <div className="text-xs font-semibold text-foreground">Confirm Delivery Action</div>
                      <pre className="mt-2 overflow-x-auto rounded-md border border-border bg-muted/50 p-2 text-[11px]">
                        {JSON.stringify(conv.pending_action, null, 2)}
                      </pre>
                      <div className="mt-2.5 flex gap-2">
                        <Button
                          size="xs"
                          onClick={() => void sendText('Yes, correct')}
                          disabled={sending}
                          className="flex-1 bg-[#075E54] text-white hover:bg-[#064c44]"
                        >
                          Yes, confirm
                        </Button>
                        <Button
                          variant="outline"
                          size="xs"
                          onClick={() => void sendText('No, change it')}
                          disabled={sending}
                          className="flex-1"
                        >
                          Change
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                )}

                {sending && (
                  <div className="flex justify-start">
                    <div className="inline-flex items-center gap-2 rounded-xl bg-white px-3.5 py-2 text-xs text-muted-foreground shadow-xs">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-[#075E54]" />
                      Validating & syncing with TMS...
                    </div>
                  </div>
                )}
                <div ref={bottomRef} />
              </>
            )}
          </div>

          {/* Inline Drawers */}
          {conv && !isLocked && panel === 'slot' && (
            <div className="border-t border-border bg-muted/40 p-3">
              <div className="mb-2 flex items-center justify-between text-xs font-semibold">
                <span>Pick Valid Delivery Slot (IST, No Sunday)</span>
                <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>Close</Button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {allowedDates.map((d) => (
                  <Button
                    key={d.date}
                    size="xs"
                    variant={selectedDate === d.date ? 'default' : 'outline'}
                    onClick={() => setSelectedDate(d.date)}
                    className={selectedDate === d.date ? 'bg-[#075E54] text-white' : 'bg-card'}
                  >
                    {d.label}
                  </Button>
                ))}
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                {(['morning', 'afternoon', 'evening'] as const).map((sl) => (
                  <Button
                    key={sl}
                    size="xs"
                    variant={selectedSlot === sl ? 'default' : 'outline'}
                    onClick={() => setSelectedSlot(sl)}
                    className="capitalize"
                  >
                    {sl}
                  </Button>
                ))}
                <Button
                  size="xs"
                  onClick={() => void sendText(`Please deliver on ${selectedDate} in the ${selectedSlot}`)}
                  className="ml-auto bg-[#075E54] text-white"
                >
                  Send Slot
                </Button>
              </div>
            </div>
          )}

          {conv && !isLocked && panel === 'address' && (
            <div className="space-y-2 border-t border-border bg-muted/40 p-3">
              <div className="flex items-center justify-between text-xs font-semibold">
                <span>Update Address & Validate Pincode</span>
                <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>Close</Button>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <Input
                  id="addr-line1"
                  value={addrLine1}
                  onChange={(e) => setAddrLine1(e.target.value)}
                  placeholder="House/Flat & Street"
                  className="h-8 bg-card text-xs sm:col-span-2"
                />
                <Input
                  id="addr-landmark"
                  value={addrLandmark}
                  onChange={(e) => setAddrLandmark(e.target.value)}
                  placeholder="Landmark"
                  className="h-8 bg-card text-xs"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  id="addr-pincode"
                  value={addrPin}
                  onChange={(e) => {
                    setAddrPin(e.target.value)
                    setPinStatus(null)
                  }}
                  placeholder="6-digit pincode"
                  className="h-8 w-36 bg-card font-mono text-xs"
                />
                <Button variant="outline" size="xs" onClick={handleCheckPincode} className="bg-card">
                  Check Pincode
                </Button>
                {pinStatus && (
                  <span className={`text-xs font-medium ${pinStatus.ok ? 'text-emerald-700' : 'text-rose-700'}`}>
                    {pinStatus.msg}
                  </span>
                )}
                <Button
                  size="xs"
                  onClick={() =>
                    void sendText(
                      `The address is wrong. It is ${addrLine1}, near ${addrLandmark}, pincode ${addrPin}`,
                    )
                  }
                  disabled={!addrLine1.trim() || !addrLandmark.trim() || !addrPin.trim()}
                  className="ml-auto bg-[#075E54] text-white"
                >
                  Send Address
                </Button>
              </div>
            </div>
          )}

          {/* Safe Quick Actions */}
          {conv && !isLocked && (
            <div className="flex flex-wrap items-center gap-1.5 border-t border-border bg-card px-3 py-2">
              <Button variant="outline" size="xs" disabled={isTerminal || sending} onClick={() => setPanel(panel === 'slot' ? 'none' : 'slot')} className="rounded-full text-[11px]">
                <CalendarClock className="h-3 w-3 text-emerald-700" /> Slot
              </Button>
              <Button variant="outline" size="xs" disabled={isTerminal || sending} onClick={() => setPanel(panel === 'address' ? 'none' : 'address')} className="rounded-full text-[11px]">
                <MapPin className="h-3 w-3 text-amber-700" /> Address
              </Button>
              <Button variant="outline" size="xs" disabled={isTerminal || sending} onClick={() => void sendText('I did not have cash. Can I pay online instead?')} className="rounded-full text-[11px]">
                <CreditCard className="h-3 w-3 text-sky-700" /> Pay Online
              </Button>
              <Button variant="outline" size="xs" disabled={isTerminal || sending} onClick={() => setConfirmAction('rto')} className="rounded-full text-[11px]">
                <XCircle className="h-3 w-3 text-slate-600" /> Cancel / RTO
              </Button>
              <Button variant="outline" size="xs" disabled={sending} onClick={() => setConfirmAction('stop')} className="ml-auto rounded-full border-rose-200 bg-rose-50 text-[11px] text-rose-700 hover:bg-rose-100">
                <Ban className="h-3 w-3" /> STOP
              </Button>
            </div>
          )}

          {/* Composer */}
          {isLocked ? (
            <div className="flex items-center justify-center gap-2 border-t border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
              <Ban className="h-4 w-4" /> Customer opted out (STOP). Further outreach is suppressed.
            </div>
          ) : (
            <div className="flex items-center gap-2 border-t border-border bg-[#f0f2f5] p-3">
              <Input
                id="chat-message-input"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void sendText(draft)}
                disabled={!conv || sending}
                placeholder={
                  isTerminal
                    ? `Conversation ${conv?.state.toLowerCase()} — type STOP to opt out...`
                    : 'Send customer message (English, हिंदी, Hinglish, தமிழ்)...'
                }
                className="flex-1 rounded-full border-slate-200 bg-white px-4 shadow-none focus-visible:border-[#075E54]"
              />
              <Button
                size="icon"
                onClick={() => void sendText(draft)}
                disabled={!conv || !draft.trim() || sending}
                className="rounded-full bg-[#075E54] text-white hover:bg-[#064c44]"
                aria-label="Send customer message"
              >
                <Send className="h-4 w-4" />
              </Button>
            </div>
          )}
        </Card>

        {/* Right Context & Human Takeover Rail */}
        <Card className="flex flex-col shadow-none xl:col-span-3">
          <div className="border-b border-border bg-muted/25 px-4 py-3">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Conversation Context
            </h3>
          </div>
          {!conv ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Select a conversation to view intent, language, and operator controls.
            </div>
          ) : (
            <div className="flex-1 space-y-4 p-4 text-xs">
              <div className="space-y-2 rounded-lg border border-border bg-muted/20 p-3">
                <InfoRow label="Shipment" value={conv.awb} mono />
                <InfoRow label="Detected Language" value={conv.language.toUpperCase()} />
                <InfoRow label="NDR Reason" value={REASON_META[conv.reason_code]?.short ?? conv.reason_code} />
                <InfoRow label="Last Intent" value={lastDetectedIntent ?? '—'} mono />
                <InfoRow
                  label="Outcome"
                  value={conv.outcome ? OUTCOME_LABELS[conv.outcome] ?? conv.outcome : 'Pending'}
                />
                <InfoRow label="Reminders Sent" value={`${conv.reminder_count} / 1`} />
                <InfoRow label="Opt-Out (STOP)" value={conv.opted_out ? 'YES' : 'No'} />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    Ownership Control
                  </span>
                  <Badge variant={isHumanMode ? 'warning' : 'success'} className="text-[10px]">
                    {isHumanMode ? 'Human Owned' : 'AI Active'}
                  </Badge>
                </div>
                {isHumanMode ? (
                  <Button
                    size="sm"
                    onClick={() => setConfirmAction('release')}
                    disabled={busyOp}
                    className="w-full bg-emerald-700 text-white hover:bg-emerald-800"
                  >
                    <UserCheck className="h-3.5 w-3.5" /> Release Control to AI
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setConfirmAction('takeover')}
                    disabled={busyOp}
                    className="w-full border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
                  >
                    <UserX className="h-3.5 w-3.5" /> Human Takeover
                  </Button>
                )}
              </div>

              {isHumanMode && !isLocked && (
                <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50/70 p-3">
                  <label htmlFor="studio-ops-reply" className="text-[11px] font-semibold text-amber-900">
                    Send Operator Reply
                  </label>
                  <Input
                    id="studio-ops-reply"
                    value={opsDraft}
                    onChange={(e) => setOpsDraft(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && void handleOpsReply()}
                    placeholder="Type message as Ops Desk..."
                    className="h-8 bg-white text-xs"
                  />
                  <Button
                    size="xs"
                    onClick={handleOpsReply}
                    disabled={busyOp || !opsDraft.trim()}
                    className="w-full bg-amber-700 text-white hover:bg-amber-800"
                  >
                    Send as Fatima (Ops Desk)
                  </Button>
                </div>
              )}

              <Button
                variant="outline"
                size="sm"
                className="w-full bg-card"
                onClick={() => onSelectShipment(conv.awb)}
              >
                Open Full Shipment Workspace
              </Button>
            </div>
          )}
        </Card>
      </div>

      <ConfirmDialog
        open={confirmAction !== null}
        title={
          confirmAction === 'stop'
            ? 'Send STOP opt-out?'
            : confirmAction === 'rto'
              ? 'Request Return to Origin (RTO)?'
              : confirmAction === 'takeover'
                ? 'Take over conversation?'
                : 'Release control to AI?'
        }
        description={
          confirmAction === 'stop'
            ? 'This permanently opts out the shipment in the TMS and suppresses all future reminders and outreach.'
            : confirmAction === 'rto'
              ? 'This starts the RTO confirmation flow with the customer before writing RTO to the TMS.'
              : confirmAction === 'takeover'
                ? 'Automated AI responses will immediately pause until control is released.'
                : 'Automated AI responses will resume for incoming customer messages.'
        }
        confirmLabel={
          confirmAction === 'stop'
            ? 'Confirm STOP'
            : confirmAction === 'rto'
              ? 'Send Cancellation'
              : confirmAction === 'takeover'
                ? 'Take Over'
                : 'Release'
        }
        tone={confirmAction === 'stop' ? 'danger' : confirmAction === 'takeover' ? 'warning' : 'default'}
        busy={busyOp || sending}
        onConfirm={() => void handleConfirmedAction()}
        onCancel={() => setConfirmAction(null)}
      />
    </div>
  )
}

function InfoRow({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-muted-foreground">{label}</span>
      <span className={`truncate font-medium text-foreground ${mono ? 'font-mono text-[11px]' : ''}`}>
        {value}
      </span>
    </div>
  )
}
