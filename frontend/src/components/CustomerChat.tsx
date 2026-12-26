import { useCallback, useEffect, useRef, useState } from 'react'
import {
  BadgeCheck,
  Ban,
  CalendarClock,
  CheckCheck,
  CreditCard,
  ExternalLink,
  Loader2,
  MapPin,
  Plus,
  Send,
  ShieldAlert,
  XCircle,
} from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { fmtShortTime, OUTCOME_LABELS, statePillMeta } from '@/lib/format'
import type { AllowedDate, ConversationDetail, ShipmentSummary } from '@/types'

interface CustomerChatProps {
  initialConversationId: string | null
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
  'h-8 w-full rounded-md border border-border bg-card px-2 text-xs text-foreground shadow-none focus-visible:border-ring focus-visible:outline-none'

export function CustomerChat({ initialConversationId, onToast }: CustomerChatProps) {
  const [recentShipments, setRecentShipments] = useState<ShipmentSummary[]>([])
  const [activeConvId, setActiveConvId] = useState<string | null>(initialConversationId)
  const [conv, setConv] = useState<ConversationDetail | null>(null)
  const [allowedDates, setAllowedDates] = useState<AllowedDate[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)

  const [panel, setPanel] = useState<'none' | 'slot' | 'address'>('none')
  const [selectedDate, setSelectedDate] = useState('')
  const [selectedSlot, setSelectedSlot] = useState<'morning' | 'afternoon' | 'evening'>('evening')

  const [addrLine1, setAddrLine1] = useState('')
  const [addrLandmark, setAddrLandmark] = useState('')
  const [addrPin, setAddrPin] = useState('')
  const [pinStatus, setPinStatus] = useState<{ checked: boolean; ok: boolean; msg: string } | null>(null)

  const [newLang, setNewLang] = useState('en')
  const [newReason, setNewReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [creating, setCreating] = useState(false)

  const bottomRef = useRef<HTMLDivElement>(null)

  const loadSidebar = useCallback(async () => {
    try {
      const res = await api.shipments({ per_page: 25 })
      const withConv = res.data.filter((s) => Boolean(s.conversation_id))
      setRecentShipments(withConv)
      if (!activeConvId && withConv.length > 0 && withConv[0].conversation_id) {
        setActiveConvId(withConv[0].conversation_id)
      }
    } catch {
      // silent background refresh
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

  async function handleCheckPincode() {
    if (!addrPin.trim()) return
    try {
      const res = await api.checkPincode(addrPin.trim())
      if (res.valid && res.serviceable !== false) {
        setPinStatus({ checked: true, ok: true, msg: res.serviceable ? 'Serviceable' : 'Valid 6-digit format' })
      } else {
        setPinStatus({ checked: true, ok: false, msg: 'Invalid or not serviceable' })
      }
    } catch {
      setPinStatus({ checked: true, ok: false, msg: 'Check failed' })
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

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold tracking-tight text-foreground">
          Customer Recovery Chat
        </h2>
        <p className="text-xs text-muted-foreground">
          WhatsApp-style multilingual experience supporting English, Hinglish, हिंदी, and தமிழ் scripts.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Conversation List Rail */}
        <Card className="flex flex-col overflow-hidden shadow-none lg:col-span-4">
          <div className="border-b border-border bg-muted/25 p-3.5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              New Sandbox Conversation
            </h3>
            <div className="mt-2.5 grid grid-cols-2 gap-2">
              <select
                id="chat-new-reason"
                name="reason_code"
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
                name="language"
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
              className="mt-2.5 w-full bg-[#075E54] text-white shadow-none hover:bg-[#064c44]"
            >
              {creating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
              Start Live NDR Chat
            </Button>
          </div>

          <div className="ops-scroll max-h-[540px] flex-1 divide-y divide-border/70 overflow-auto">
            {recentShipments.length === 0 ? (
              <p className="p-8 text-center text-xs text-muted-foreground">
                No conversations yet. Start one above.
              </p>
            ) : (
              recentShipments.map((s) => {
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
                      <span className="font-mono text-xs font-semibold text-foreground">{s.awb}</span>
                      <Badge variant="outline" className="bg-card px-1.5 py-0 text-[10px] font-medium uppercase">
                        {s.preferred_language}
                      </Badge>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 text-[11px]">
                      <span className="truncate text-muted-foreground">{s.brand}</span>
                      <span className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0 text-[10px] font-medium ${st.classes}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                        {s.outcome ? OUTCOME_LABELS[s.outcome] ?? s.outcome : st.label}
                      </span>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </Card>

        {/* WhatsApp Business Chat Frame */}
        <Card className="flex h-[670px] flex-col overflow-hidden border-border shadow-none lg:col-span-8">
          {/* Header */}
          <div className="flex items-center justify-between bg-[#075E54] px-4 py-3 text-white">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-white/15 text-xs font-bold">
                DL
              </div>
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-semibold">Dellivery Support</span>
                  <BadgeCheck className="h-4 w-4 text-emerald-300" aria-label="Verified business" />
                  {conv && (
                    <span className="rounded bg-white/15 px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase">
                      {conv.language}
                    </span>
                  )}
                </div>
                <div className="text-[11px] text-emerald-100/90">
                  {conv
                    ? `${conv.awb} · ${conv.shipment?.brand ?? ''} · ${conv.state}`
                    : 'Verified NDR Recovery Desk'}
                </div>
              </div>
            </div>
            {conv?.outcome && (
              <span className="rounded-full bg-white/15 px-2.5 py-1 text-[10px] font-medium text-white">
                {OUTCOME_LABELS[conv.outcome] ?? conv.outcome}
              </span>
            )}
          </div>

          {/* Message Feed */}
          <div className="chat-wallpaper ops-scroll flex-1 space-y-2.5 overflow-auto p-4">
            {!conv ? (
              <div className="flex h-full items-center justify-center">
                <div className="rounded-xl border border-black/5 bg-white/90 px-5 py-4 text-center text-xs text-muted-foreground shadow-xs">
                  Select an existing conversation or start a fresh sandbox NDR on the left.
                </div>
              </div>
            ) : (
              <>
                {isHumanMode && (
                  <div className="mx-auto flex max-w-md items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 shadow-xs">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    Operations desk has taken over this chat. Automated replies are paused.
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
                        className={`max-w-[82%] rounded-xl px-3.5 py-2 text-[13px] shadow-xs ${
                          isCustomer
                            ? 'rounded-tr-xs bg-[#d9fdd3] text-slate-900'
                            : isOps
                              ? 'rounded-tl-xs border border-amber-200 bg-amber-50 text-slate-900'
                              : 'rounded-tl-xs bg-white text-slate-900'
                        }`}
                      >
                        {isOps && (
                          <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700">
                            Dellivery Ops Desk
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
                        className="mt-2.5 inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-sky-700 py-2 text-xs font-medium text-white hover:bg-sky-800"
                      >
                        Open Payment Link <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </CardContent>
                  </Card>
                )}

                {conv.state === 'AWAITING_CONFIRMATION' && conv.pending_action && !isLocked && (
                  <Card className="mx-auto max-w-sm border-slate-300 bg-card shadow-sm">
                    <CardContent className="p-3.5">
                      <div className="text-xs font-semibold text-foreground">
                        Confirm Delivery Change
                      </div>
                      <pre className="mt-2 overflow-x-auto rounded-md border border-border bg-muted/50 p-2.5 text-[11px] text-foreground">
                        {JSON.stringify(conv.pending_action, null, 2)}
                      </pre>
                      <div className="mt-3 flex gap-2">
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

          {/* Slot Picker Drawer */}
          {conv && !isLocked && panel === 'slot' && (
            <div className="border-t border-border bg-muted/40 p-3">
              <div className="mb-2 flex items-center justify-between text-xs font-semibold text-foreground">
                <span>Pick Valid Delivery Slot (IST, No Sunday)</span>
                <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>
                  Close
                </Button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {allowedDates.map((d) => (
                  <Button
                    key={d.date}
                    size="xs"
                    variant={selectedDate === d.date ? 'default' : 'outline'}
                    onClick={() => setSelectedDate(d.date)}
                    className={
                      selectedDate === d.date
                        ? 'bg-[#075E54] text-white hover:bg-[#064c44]'
                        : 'bg-card'
                    }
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
                    className={`capitalize ${selectedSlot === sl ? '' : 'bg-card'}`}
                  >
                    {sl}
                  </Button>
                ))}
                <Button
                  size="xs"
                  onClick={() => void sendText(`Please deliver on ${selectedDate} in the ${selectedSlot}`)}
                  className="ml-auto bg-[#075E54] text-white hover:bg-[#064c44]"
                >
                  Send Slot
                </Button>
              </div>
            </div>
          )}

          {/* Address Correction Drawer */}
          {conv && !isLocked && panel === 'address' && (
            <div className="space-y-2 border-t border-border bg-muted/40 p-3">
              <div className="flex items-center justify-between text-xs font-semibold text-foreground">
                <span>Update Address & Validate Pincode</span>
                <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>
                  Close
                </Button>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <Input
                  id="addr-line1"
                  name="line1"
                  value={addrLine1}
                  onChange={(e) => setAddrLine1(e.target.value)}
                  placeholder="House/Flat & Street"
                  className="h-8 bg-card text-xs sm:col-span-2"
                />
                <Input
                  id="addr-landmark"
                  name="landmark"
                  value={addrLandmark}
                  onChange={(e) => setAddrLandmark(e.target.value)}
                  placeholder="Landmark"
                  className="h-8 bg-card text-xs"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  id="addr-pincode"
                  name="pincode"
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
                  className="ml-auto bg-[#075E54] text-white hover:bg-[#064c44]"
                >
                  Send Address
                </Button>
              </div>
            </div>
          )}

          {/* Quick Actions */}
          {conv && !isLocked && (
            <div className="flex flex-wrap items-center gap-1.5 border-t border-border bg-card px-3 py-2">
              <Button
                variant="outline"
                size="xs"
                disabled={isTerminal || sending}
                onClick={() => setPanel(panel === 'slot' ? 'none' : 'slot')}
                className="rounded-full text-[11px] shadow-none"
              >
                <CalendarClock className="h-3 w-3 text-emerald-700" /> Slot
              </Button>
              <Button
                variant="outline"
                size="xs"
                disabled={isTerminal || sending}
                onClick={() => setPanel(panel === 'address' ? 'none' : 'address')}
                className="rounded-full text-[11px] shadow-none"
              >
                <MapPin className="h-3 w-3 text-amber-700" /> Address
              </Button>
              <Button
                variant="outline"
                size="xs"
                disabled={isTerminal || sending}
                onClick={() => void sendText('I did not have cash. Can I pay online instead?')}
                className="rounded-full text-[11px] shadow-none"
              >
                <CreditCard className="h-3 w-3 text-sky-700" /> Pay Online
              </Button>
              <Button
                variant="outline"
                size="xs"
                disabled={isTerminal || sending}
                onClick={() => void sendText('I do not want it anymore, cancel it.')}
                className="rounded-full text-[11px] shadow-none"
              >
                <XCircle className="h-3 w-3 text-slate-600" /> Cancel / RTO
              </Button>
              <Button
                variant="outline"
                size="xs"
                disabled={sending}
                onClick={() => void sendText('STOP')}
                className="ml-auto rounded-full border-rose-200 bg-rose-50 text-[11px] text-rose-700 shadow-none hover:bg-rose-100"
              >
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
                name="message"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void sendText(draft)}
                disabled={!conv || sending}
                placeholder={
                  isTerminal
                    ? `Conversation ${conv?.state.toLowerCase()} — type STOP to opt out or send a follow-up...`
                    : 'Reply in English, हिंदी, Hinglish, or தமிழ்...'
                }
                className="flex-1 rounded-full border-slate-200 bg-white px-4 shadow-none focus-visible:border-[#075E54]"
              />
              <Button
                size="icon"
                onClick={() => void sendText(draft)}
                disabled={!conv || !draft.trim() || sending}
                className="rounded-full bg-[#075E54] text-white shadow-none hover:bg-[#064c44]"
                aria-label="Send message"
              >
                <Send className="h-4 w-4" />
              </Button>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
