import { useCallback, useEffect, useRef, useState } from 'react'
import {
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

function msgTime(iso?: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
}

const selectClassName =
  'border-input bg-background text-foreground h-8 rounded-md border px-2 text-xs shadow-xs outline-none focus-visible:border-ring focus-visible:ring-ring/40 focus-visible:ring-[2px]'

export function CustomerChat({ initialConversationId, onToast }: CustomerChatProps) {
  const [recentShipments, setRecentShipments] = useState<ShipmentSummary[]>([])
  const [activeConvId, setActiveConvId] = useState<string | null>(initialConversationId)
  const [conv, setConv] = useState<ConversationDetail | null>(null)
  const [allowedDates, setAllowedDates] = useState<AllowedDate[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)

  // Quick drawer states
  const [panel, setPanel] = useState<'none' | 'slot' | 'address'>('none')
  const [selectedDate, setSelectedDate] = useState('')
  const [selectedSlot, setSelectedSlot] = useState<'morning' | 'afternoon' | 'evening'>('evening')

  const [addrLine1, setAddrLine1] = useState('')
  const [addrLandmark, setAddrLandmark] = useState('')
  const [addrPin, setAddrPin] = useState('')
  const [pinStatus, setPinStatus] = useState<{ checked: boolean; ok: boolean; msg: string } | null>(null)

  // New sandbox chat form
  const [newLang, setNewLang] = useState('en')
  const [newReason, setNewReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [creating, setCreating] = useState(false)

  const bottomRef = useRef<HTMLDivElement>(null)

  const loadSidebar = useCallback(async () => {
    try {
      const res = await api.shipments({ per_page: 20 })
      const withConv = res.data.filter((s) => Boolean(s.conversation_id))
      setRecentShipments(withConv)
      if (!activeConvId && withConv.length > 0 && withConv[0].conversation_id) {
        setActiveConvId(withConv[0].conversation_id)
      }
    } catch {
      // silent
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
        setPinStatus({
          checked: true,
          ok: true,
          msg: res.serviceable ? 'Serviceable' : 'Valid 6-digit format',
        })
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
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Left conversation sidebar */}
      <Card className="lg:col-span-4">
        <div className="border-b border-border/60 p-3.5">
          <h2 className="text-sm font-semibold text-foreground">Start Live Sandbox Chat</h2>
          <div className="mt-2 grid grid-cols-2 gap-2">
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
            className="mt-2 w-full bg-[#075E54] text-white hover:bg-[#064c44]"
          >
            {creating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Plus className="h-3.5 w-3.5" />
            )}
            Create Fresh NDR & Start Chat
          </Button>
        </div>

        <div className="max-h-[480px] flex-1 divide-y divide-border/60 overflow-auto">
          {recentShipments.length === 0 ? (
            <p className="p-6 text-center text-xs text-muted-foreground">
              No active chats yet. Create one above.
            </p>
          ) : (
            recentShipments.map((s) => (
              <button
                key={s.awb}
                type="button"
                onClick={() => s.conversation_id && setActiveConvId(s.conversation_id)}
                className={`w-full cursor-pointer px-3.5 py-3 text-left transition-colors hover:bg-muted/50 ${
                  s.conversation_id === activeConvId ? 'bg-emerald-50/70' : ''
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-semibold text-foreground">{s.awb}</span>
                  <Badge variant="secondary" className="rounded px-1.5 py-0 text-[10px] uppercase">
                    {s.preferred_language}
                  </Badge>
                </div>
                <div className="mt-0.5 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>{s.brand}</span>
                  <span>{s.outcome ?? s.conversation_state}</span>
                </div>
              </button>
            ))
          )}
        </div>
      </Card>

      {/* Right WhatsApp-style Chat */}
      <Card className="h-[640px] overflow-hidden shadow-sm lg:col-span-8">
        {/* Chat Header */}
        <div className="flex items-center justify-between bg-[#075E54] px-4 py-3 text-white">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold">Dellivery Delivery Support</span>
              {conv && (
                <Badge className="border-0 bg-white/20 text-[10px] font-semibold uppercase text-white">
                  {conv.language}
                </Badge>
              )}
            </div>
            <div className="text-[11px] text-emerald-100">
              {conv
                ? `${conv.awb} · ${conv.shipment?.brand ?? ''} · ${conv.state}`
                : 'Select or create a shipment conversation'}
            </div>
          </div>
          {conv && (
            <Badge className="border-0 bg-emerald-900/50 px-2.5 py-1 text-[10px] font-medium text-white">
              {conv.outcome ? `Outcome: ${conv.outcome}` : 'Active'}
            </Badge>
          )}
        </div>

        {/* Messages */}
        <div className="chat-wallpaper flex-1 space-y-2.5 overflow-auto p-4">
          {!conv ? (
            <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
              Create a fresh sandbox NDR on the left to test the multilingual recovery chat.
            </div>
          ) : (
            <>
              {isHumanMode && (
                <div className="mx-auto flex max-w-md items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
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
                      className={`max-w-[82%] rounded-xl px-3.5 py-2 text-sm shadow-xs ${
                        isCustomer
                          ? 'rounded-tr-none bg-[#d9fdd3] text-slate-900'
                          : isOps
                            ? 'rounded-tl-none border border-amber-200 bg-amber-50 text-slate-900'
                            : 'rounded-tl-none bg-white text-slate-900'
                      }`}
                    >
                      {isOps && (
                        <div className="mb-0.5 text-[10px] font-semibold uppercase text-amber-700">
                          Dellivery Ops Desk
                        </div>
                      )}
                      <div className="whitespace-pre-wrap leading-relaxed">{m.text}</div>
                      <div className="mt-1 flex items-center justify-end gap-1 text-[10px] text-slate-500">
                        <span>{msgTime(m.created_at)}</span>
                        {isCustomer && <CheckCheck className="h-3 w-3 text-sky-600" />}
                      </div>
                    </div>
                  </div>
                )
              })}

              {/* Official Payment Link Handoff Card */}
              {conv.shipment?.payment_link && (
                <Card className="mx-auto max-w-sm border-sky-200 shadow-sm">
                  <CardContent className="p-3.5">
                    <div className="flex items-center gap-2 text-xs font-semibold text-sky-800">
                      <CreditCard className="h-4 w-4" /> Official TMS Prepaid Payment Link
                    </div>
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      Generated directly by Dellivery TMS (never fabricated).
                    </p>
                    <Button
                      asChild
                      size="sm"
                      className="mt-2 w-full bg-sky-600 text-white hover:bg-sky-700"
                    >
                      <a href={conv.shipment.payment_link} target="_blank" rel="noreferrer">
                        Open Payment Link <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </Button>
                  </CardContent>
                </Card>
              )}

              {/* Confirmation Card when awaiting confirmation */}
              {conv.state === 'AWAITING_CONFIRMATION' && conv.pending_action && !isLocked && (
                <Card className="mx-auto max-w-sm border-indigo-200 shadow-sm">
                  <CardContent className="p-3.5">
                    <div className="text-xs font-semibold text-indigo-800">
                      Confirm Delivery Action
                    </div>
                    <pre className="mt-1.5 overflow-x-auto rounded bg-muted p-2 text-[11px] text-foreground">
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
                    Processing & verifying with TMS...
                  </div>
                </div>
              )}
              <div ref={bottomRef} />
            </>
          )}
        </div>

        {/* Structured Helper Panels */}
        {conv && !isLocked && panel === 'slot' && (
          <div className="border-t border-border bg-muted/50 p-3">
            <div className="mb-2 flex items-center justify-between text-xs font-semibold text-foreground">
              <span>Pick Valid Delivery Slot (IST, No Sunday)</span>
              <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>
                Close
              </Button>
            </div>
            <div className="flex flex-wrap gap-2">
              {allowedDates.map((d) => (
                <Button
                  key={d.date}
                  size="xs"
                  variant={selectedDate === d.date ? 'default' : 'outline'}
                  onClick={() => setSelectedDate(d.date)}
                  className={
                    selectedDate === d.date
                      ? 'border-[#075E54] bg-[#075E54] text-white hover:bg-[#064c44]'
                      : 'bg-card'
                  }
                >
                  {d.label}
                </Button>
              ))}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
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

        {conv && !isLocked && panel === 'address' && (
          <div className="space-y-2 border-t border-border bg-muted/50 p-3">
            <div className="flex items-center justify-between text-xs font-semibold text-foreground">
              <span>Update Address & Validate Pincode</span>
              <Button variant="ghost" size="xs" onClick={() => setPanel('none')}>
                Close
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <Input
                value={addrLine1}
                onChange={(e) => setAddrLine1(e.target.value)}
                placeholder="House/Flat & Street"
                className="h-8 bg-card text-xs sm:col-span-2"
              />
              <Input
                value={addrLandmark}
                onChange={(e) => setAddrLandmark(e.target.value)}
                placeholder="Landmark"
                className="h-8 bg-card text-xs"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={addrPin}
                onChange={(e) => {
                  setAddrPin(e.target.value)
                  setPinStatus(null)
                }}
                placeholder="6-digit pincode"
                className="h-8 w-36 bg-card text-xs"
              />
              <Button variant="outline" size="xs" onClick={handleCheckPincode} className="bg-card">
                Check Pincode
              </Button>
              {pinStatus && (
                <span
                  className={`text-xs font-medium ${pinStatus.ok ? 'text-emerald-700' : 'text-rose-700'}`}
                >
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

        {/* Quick Actions Bar */}
        {conv && !isLocked && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-border bg-card px-3 py-2">
            <Button
              variant="outline"
              size="xs"
              disabled={isTerminal || sending}
              onClick={() => setPanel(panel === 'slot' ? 'none' : 'slot')}
              className="rounded-full text-[11px]"
            >
              <CalendarClock className="h-3 w-3 text-emerald-700" /> Slot
            </Button>
            <Button
              variant="outline"
              size="xs"
              disabled={isTerminal || sending}
              onClick={() => setPanel(panel === 'address' ? 'none' : 'address')}
              className="rounded-full text-[11px]"
            >
              <MapPin className="h-3 w-3 text-primary" /> Address
            </Button>
            <Button
              variant="outline"
              size="xs"
              disabled={isTerminal || sending}
              onClick={() => void sendText('I did not have cash. Can I pay online instead?')}
              className="rounded-full text-[11px]"
            >
              <CreditCard className="h-3 w-3 text-sky-600" /> Pay Online
            </Button>
            <Button
              variant="outline"
              size="xs"
              disabled={isTerminal || sending}
              onClick={() => void sendText('I do not want it anymore, cancel it.')}
              className="rounded-full text-[11px]"
            >
              <XCircle className="h-3 w-3 text-amber-600" /> Cancel / RTO
            </Button>
            <Button
              variant="outline"
              size="xs"
              disabled={sending}
              onClick={() => void sendText('STOP')}
              className="ml-auto rounded-full border-rose-200 bg-rose-50 text-[11px] text-rose-700 hover:bg-rose-100 hover:text-rose-800"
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
                  : 'Type a message in English, हिंदी, Hinglish, or தமிழ்...'
              }
              className="flex-1 rounded-full bg-white px-4 focus-visible:border-[#075E54]"
            />
            <Button
              size="icon"
              onClick={() => void sendText(draft)}
              disabled={!conv || !draft.trim() || sending}
              className="rounded-full bg-[#075E54] text-white hover:bg-[#064c44]"
              aria-label="Send message"
            >
              <Send className="h-4 w-4" />
            </Button>
          </div>
        )}
      </Card>
    </div>
  )
}
