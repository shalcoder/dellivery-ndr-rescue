import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  LayoutDashboard,
  Lock,
  Menu,
  MessageSquare,
  Package,
  Settings,
  X,
} from 'lucide-react'
import { api, getOpsToken, setOpsToken } from '@/api'
import { AnalyticsView } from '@/components/AnalyticsView'
import { AppLoader } from '@/components/AppLoader'
import { BrandMark } from '@/components/BrandMark'
import { CommandCenterView } from '@/components/CommandCenterView'
import { CustomerChat } from '@/components/CustomerChat'
import { SettingsView } from '@/components/SettingsView'
import { ShipmentDetailView } from '@/components/ShipmentDetailView'
import { ShipmentsView } from '@/components/ShipmentsView'
import { SystemHealthView } from '@/components/SystemHealthView'
import { Breadcrumbs, type Crumb } from '@/components/ui/breadcrumbs'
import { useKeyboardShortcuts, useOnlineStatus } from '@/hooks/useAppMotion'
import type { HealthResponse } from '@/types'

type NavView = 'command' | 'shipments' | 'detail' | 'chat' | 'analytics' | 'reliability' | 'settings'
type Toast = { id: number; message: string; tone: 'info' | 'error' | 'success' }

const DEMO_OPS_TOKEN = (import.meta.env.VITE_DEMO_OPS_TOKEN as string | undefined)?.trim() ?? ''
const DEMO_OPS_LABEL = (import.meta.env.VITE_DEMO_OPS_EXPIRES_LABEL as string | undefined)?.trim() || '31 Jan 2027'

const NAV_ITEMS: {
  id: Exclude<NavView, 'detail'>
  label: string
  group: 'Operations' | 'Intelligence' | 'System'
  icon: React.ComponentType<{ className?: string }>
}[] = [
  { id: 'command', label: 'Command Center', group: 'Operations', icon: LayoutDashboard },
  { id: 'shipments', label: 'Shipments', group: 'Operations', icon: Package },
  { id: 'chat', label: 'Conversation Studio', group: 'Operations', icon: MessageSquare },
  { id: 'analytics', label: 'Analytics & BI', group: 'Intelligence', icon: BarChart3 },
  { id: 'reliability', label: 'TMS Reliability', group: 'System', icon: Activity },
  { id: 'settings', label: 'Settings', group: 'System', icon: Settings },
]

const VIEW_LABEL: Record<NavView, string> = {
  command: 'Command Center',
  shipments: 'Shipments',
  detail: 'Shipment Detail',
  chat: 'Conversation Studio',
  analytics: 'Analytics & BI',
  reliability: 'TMS Reliability',
  settings: 'Settings',
}

export function App() {
  const [view, setView] = useState<NavView>('command')
  const [selectedAwb, setSelectedAwb] = useState<string | null>(null)
  const [chatConvId, setChatConvId] = useState<string | null>(null)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [toast, setToast] = useState<Toast | null>(null)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [authRequired, setAuthRequired] = useState(false)
  const [tokenInput, setTokenInput] = useState(() => getOpsToken() || DEMO_OPS_TOKEN)
  const [authNonce, setAuthNonce] = useState(0)
  const [navProgressKey, setNavProgressKey] = useState(0)
  const isOnline = useOnlineStatus()

  useEffect(() => {
    const handler = () => setAuthRequired(true)
    window.addEventListener('dlv:auth-required', handler)
    return () => window.removeEventListener('dlv:auth-required', handler)
  }, [])

  const onToast = useCallback((message: string, tone: 'info' | 'error' | 'success' = 'info') => {
    const id = Date.now()
    setToast({ id, message, tone })
    window.setTimeout(() => {
      setToast((prev) => (prev?.id === id ? null : prev))
    }, 4000)
  }, [])

  const fetchHealth = useCallback(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth({ status: 'offline', today_ist: '', llm_provider: '' }))
  }, [])

  useEffect(() => {
    fetchHealth()
  }, [fetchHealth])

  const navigate = useCallback((target: NavView) => {
    setView(target)
    setNavProgressKey((k) => k + 1)
    setMobileMenuOpen(false)
  }, [])

  const openShipment = useCallback((awb: string) => {
    setSelectedAwb(awb)
    setView('detail')
    setNavProgressKey((k) => k + 1)
    setMobileMenuOpen(false)
  }, [])

  const openChat = useCallback((conversationId: string) => {
    setChatConvId(conversationId)
    setView('chat')
    setNavProgressKey((k) => k + 1)
    setMobileMenuOpen(false)
  }, [])

  useKeyboardShortcuts({
    onNavigate: (idx) => {
      const target = NAV_ITEMS[idx]
      if (target) navigate(target.id)
    },
    onEscape: () => {
      setMobileMenuOpen(false)
      setAuthRequired(false)
    },
    onRefresh: () => {
      fetchHealth()
      setNavProgressKey((k) => k + 1)
      onToast('Refreshing Control Tower telemetry…', 'info')
    },
  })

  const isHealthy = health?.status === 'ok'
  const isDegraded = health?.status === 'degraded'

  const crumbs: Crumb[] = [
    { label: 'Control Tower', onClick: () => navigate('command') },
    ...(view === 'detail' && selectedAwb
      ? [
          { label: 'Shipments', onClick: () => navigate('shipments') },
          { label: selectedAwb },
        ]
      : [{ label: VIEW_LABEL[view] }]),
  ]

  const renderNavGroups = (onPick: (id: Exclude<NavView, 'detail'>) => void) => (
    <div className="space-y-5">
      {(['Operations', 'Intelligence', 'System'] as const).map((group) => (
        <div key={group}>
          <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            {group}
          </div>
          <div className="space-y-0.5">
            {NAV_ITEMS.filter((i) => i.group === group).map((item) => {
              const Icon = item.icon
              const active = view === item.id || (view === 'detail' && item.id === 'shipments')
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onPick(item.id)}
                  className={`flex w-full cursor-pointer items-center justify-between gap-2.5 rounded-md px-2.5 py-2 text-left text-xs font-medium transition-all duration-150 ${
                    active
                      ? 'bg-[#14171f] text-white shadow-sm'
                      : 'text-slate-700 hover:translate-x-0.5 hover:bg-muted'
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-2.5">
                    <Icon className={`h-4 w-4 shrink-0 transition-transform duration-150 ${active ? 'text-emerald-400' : 'text-slate-500'}`} />
                    <span className="truncate">{item.label}</span>
                  </span>
                  <kbd
                    className={`hidden rounded px-1 py-0.5 font-mono text-[9px] lg:inline-block ${
                      active ? 'bg-white/15 text-slate-200' : 'bg-muted text-muted-foreground'
                    }`}
                  >
                    {NAV_ITEMS.findIndex((n) => n.id === item.id) + 1}
                  </kbd>
                </button>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <AppLoader ready={health !== null} />
      {/* Desktop Left Sidebar */}
      <aside className="hidden w-56 shrink-0 flex-col border-r border-border bg-card lg:flex">
        <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
          <BrandMark className="h-7 w-7 shrink-0" />
          <div className="min-w-0">
            <h1 className="truncate text-sm font-bold tracking-tight text-foreground">
              Dellivery NDR
            </h1>
            <p className="truncate text-[10px] text-muted-foreground">Enterprise Ops Tower</p>
          </div>
        </div>

        <nav className="flex-1 p-3" aria-label="Main navigation">
          {renderNavGroups(navigate)}
        </nav>

        <div className="border-t border-border p-3">
          <div className="rounded-lg border border-border bg-muted/35 p-2.5 text-[10px]">
            <div className="flex items-center gap-1.5 font-semibold text-foreground">
              <span
                className={`h-2 w-2 rounded-full ${
                  isHealthy
                    ? 'dlv-pulse-dot bg-emerald-500 text-emerald-500'
                    : isDegraded
                      ? 'bg-amber-500'
                      : 'bg-rose-500'
                }`}
              />
              {isHealthy ? 'Systems Operational' : isDegraded ? 'Degraded' : 'API Offline'}
            </div>
            <div className="mt-1.5 space-y-0.5 text-muted-foreground">
              <div className="flex justify-between">
                <span>DB</span>
                <span className="font-mono text-foreground">{health?.database ?? '—'}</span>
              </div>
              <div className="flex justify-between">
                <span>NLU</span>
                <span className="font-mono text-foreground">{health?.llm_provider ?? '—'}</span>
              </div>
              <div className="flex justify-between">
                <span>IST</span>
                <span className="font-mono text-foreground">{health?.today_ist || '—'}</span>
              </div>
            </div>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="dlv-backdrop-enter fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="dlv-modal-enter relative z-50 flex w-64 flex-col bg-card shadow-xl">
            <div className="flex h-14 items-center justify-between border-b border-border px-4">
              <div className="flex items-center gap-2">
                <BrandMark className="h-6 w-6" />
                <span className="text-sm font-bold text-foreground">Dellivery NDR</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                aria-label="Close navigation"
                className="rounded-md p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav className="flex-1 p-3">{renderNavGroups(navigate)}</nav>
          </div>
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Top Bar with Breadcrumbs */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-border bg-card/95 px-4 backdrop-blur sm:px-6">
          {navProgressKey > 0 && (
            <div
              key={navProgressKey}
              className="dlv-progress-bar pointer-events-none absolute inset-x-0 bottom-0 h-[2px] bg-gradient-to-r from-teal-600 via-emerald-500 to-teal-700"
              aria-hidden="true"
            />
          )}
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation"
              className="rounded-md border border-border p-1.5 text-foreground lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <Breadcrumbs items={crumbs} />
          </div>

          <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
            {!isOnline && (
              <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-[10px] font-medium text-rose-800">
                Offline
              </span>
            )}
            <span className="hidden items-center gap-1.5 rounded-full border border-border bg-muted/40 px-2.5 py-1 sm:inline-flex">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isHealthy ? 'bg-emerald-500' : isDegraded ? 'bg-amber-500' : 'bg-rose-500'
                }`}
              />
              {health?.rate_limiter_backend ?? 'database'} limiter · {health?.tms_rate_limit_rpm ?? 28} rpm
            </span>
            <button
              type="button"
              onClick={() => {
                setTokenInput(getOpsToken() || DEMO_OPS_TOKEN)
                setAuthRequired(true)
              }}
              aria-label="Operator authentication"
              title={getOpsToken() ? 'Operator token active (session)' : 'Set operator token'}
              className="rounded-md border border-border bg-card p-1.5 text-muted-foreground transition-colors hover:border-slate-300 hover:text-foreground"
            >
              <Lock className={`h-3.5 w-3.5 ${getOpsToken() ? 'text-emerald-600' : ''}`} />
            </button>
          </div>
        </header>

        <main
          key={`${view}-${selectedAwb ?? ''}-${authNonce}`}
          className="dlv-route-enter mx-auto w-full max-w-[1520px] flex-1 px-4 py-5 sm:px-6 lg:py-6"
        >
          {view === 'command' && (
            <CommandCenterView
              onSelectShipment={openShipment}
              onOpenChat={openChat}
              onNavigate={navigate}
              onToast={onToast}
            />
          )}
          {view === 'shipments' && (
            <ShipmentsView
              onSelectShipment={openShipment}
              onOpenChat={openChat}
              onToast={onToast}
            />
          )}
          {view === 'detail' && selectedAwb && (
            <ShipmentDetailView
              awb={selectedAwb}
              onBack={() => navigate('shipments')}
              onOpenChat={openChat}
              onToast={onToast}
            />
          )}
          {view === 'chat' && (
            <CustomerChat
              initialConversationId={chatConvId}
              onSelectShipment={openShipment}
              onToast={onToast}
            />
          )}
          {view === 'analytics' && <AnalyticsView onToast={onToast} />}
          {view === 'reliability' && (
            <SystemHealthView
              health={health}
              onRefresh={fetchHealth}
              onSelectShipment={openShipment}
              onToast={onToast}
            />
          )}
          {view === 'settings' && <SettingsView health={health} />}
        </main>
      </div>

      {authRequired && (
        <div className="dlv-backdrop-enter fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]" role="dialog" aria-modal="true" aria-labelledby="ops-auth-title">
          <form
            className="dlv-modal-enter w-full max-w-sm space-y-4 rounded-xl border border-border bg-card p-5 shadow-xl"
            onSubmit={(e) => {
              e.preventDefault()
              setOpsToken(tokenInput)
              setAuthRequired(false)
              setAuthNonce((n) => n + 1)
              fetchHealth()
              onToast(tokenInput.trim() ? 'Operator token saved for this session' : 'Operator token cleared', 'info')
            }}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Lock className="h-4 w-4 text-teal-700" />
                <h2 id="ops-auth-title" className="text-sm font-semibold text-foreground">
                  Operator Authentication
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setAuthRequired(false)}
                aria-label="Close auth dialog"
                className="rounded p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-xs text-muted-foreground">
              Enter the server&apos;s <code className="font-mono text-[11px]">OPS_API_TOKEN</code> to access protected operations routes. Stored only in <code className="font-mono text-[11px]">sessionStorage</code>.
            </p>
            {DEMO_OPS_TOKEN && (
              <div className="rounded-md border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-[11px] text-emerald-900">
                Judge demo token pre-filled (valid until <strong>{DEMO_OPS_LABEL}</strong>). Click <strong>Unlock Console</strong> to continue.
              </div>
            )}
            <input
              id="ops-api-token"
              name="ops_api_token"
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Paste operator bearer token"
              autoFocus
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:border-ring"
            />
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setOpsToken('')
                  setTokenInput('')
                  setAuthRequired(false)
                }}
                className="rounded-md border border-border px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-muted"
              >
                Clear
              </button>
              <button
                type="submit"
                className="rounded-md bg-[#14171f] px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                Unlock Console
              </button>
            </div>
          </form>
        </div>
      )}

      {toast && (
        <div className="dlv-toast-enter fixed bottom-4 right-4 z-50" role="status" aria-live="polite">
          <div
            className={`rounded-lg border px-4 py-2.5 text-xs font-medium shadow-lg ${
              toast.tone === 'error'
                ? 'border-rose-200 bg-rose-50 text-rose-800'
                : toast.tone === 'success'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-border bg-card text-foreground'
            }`}
          >
            {toast.message}
          </div>
        </div>
      )}
    </div>
  )
}

export default App
