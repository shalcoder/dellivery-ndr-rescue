import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  LayoutDashboard,
  Menu,
  MessageSquare,
  Package,
  Settings,
  X,
} from 'lucide-react'
import { api } from '@/api'
import { AnalyticsView } from '@/components/AnalyticsView'
import { BrandMark } from '@/components/BrandMark'
import { CommandCenterView } from '@/components/CommandCenterView'
import { CustomerChat } from '@/components/CustomerChat'
import { SettingsView } from '@/components/SettingsView'
import { ShipmentDetailView } from '@/components/ShipmentDetailView'
import { ShipmentsView } from '@/components/ShipmentsView'
import { SystemHealthView } from '@/components/SystemHealthView'
import { Breadcrumbs, type Crumb } from '@/components/ui/breadcrumbs'
import type { HealthResponse } from '@/types'

type NavView = 'command' | 'shipments' | 'detail' | 'chat' | 'analytics' | 'reliability' | 'settings'
type Toast = { id: number; message: string; tone: 'info' | 'error' | 'success' }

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

  function navigate(target: NavView) {
    setView(target)
    setMobileMenuOpen(false)
  }

  function openShipment(awb: string) {
    setSelectedAwb(awb)
    setView('detail')
    setMobileMenuOpen(false)
  }

  function openChat(conversationId: string) {
    setChatConvId(conversationId)
    setView('chat')
    setMobileMenuOpen(false)
  }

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
                  className={`flex w-full cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-xs font-medium transition-colors ${
                    active
                      ? 'bg-[#14171f] text-white'
                      : 'text-slate-700 hover:bg-muted'
                  }`}
                >
                  <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-emerald-400' : 'text-slate-500'}`} />
                  <span className="truncate">{item.label}</span>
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
                  isHealthy ? 'bg-emerald-500' : isDegraded ? 'bg-amber-500' : 'bg-rose-500'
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
            className="fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-50 flex w-64 flex-col bg-card shadow-xl">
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
            <span className="hidden items-center gap-1.5 rounded-full border border-border bg-muted/40 px-2.5 py-1 sm:inline-flex">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isHealthy ? 'bg-emerald-500' : isDegraded ? 'bg-amber-500' : 'bg-rose-500'
                }`}
              />
              {health?.rate_limiter_backend ?? 'database'} limiter · {health?.tms_rate_limit_rpm ?? 28} rpm
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 py-5 sm:px-6 lg:py-6">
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

      {toast && (
        <div className="fixed bottom-4 right-4 z-50" role="status" aria-live="polite">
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
