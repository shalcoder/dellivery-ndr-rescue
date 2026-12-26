import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  BarChart3,
  LayoutDashboard,
  Menu,
  MessageCircle,
  X,
} from 'lucide-react'
import { api } from '@/api'
import { AnalyticsView } from '@/components/AnalyticsView'
import { BrandMark } from '@/components/BrandMark'
import { CustomerChat } from '@/components/CustomerChat'
import { OpsConsole } from '@/components/OpsConsole'
import { SystemHealthView } from '@/components/SystemHealthView'
import type { HealthResponse } from '@/types'

type NavView = 'ops' | 'chat' | 'analytics' | 'system'
type Toast = { id: number; message: string; tone: 'info' | 'error' | 'success' }

const NAV_ITEMS: { id: NavView; label: string; desc: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'ops', label: 'Operations', desc: 'Queue & inspector', icon: LayoutDashboard },
  { id: 'chat', label: 'Customer Chat', desc: 'WhatsApp recovery', icon: MessageCircle },
  { id: 'analytics', label: 'Analytics & Eval', desc: 'Economics & 300-case', icon: BarChart3 },
  { id: 'system', label: 'TMS & Reliability', desc: 'Health & eval API', icon: Activity },
]

export function App() {
  const [view, setView] = useState<NavView>('ops')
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

  function openChat(conversationId: string) {
    setChatConvId(conversationId)
    setView('chat')
    setMobileMenuOpen(false)
  }

  function navigate(target: NavView) {
    setView(target)
    setMobileMenuOpen(false)
  }

  const isHealthy = health?.status === 'ok'
  const isDegraded = health?.status === 'degraded'

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Desktop Left Navigation Rail */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-border bg-card lg:flex">
        <div className="flex items-center gap-2.5 border-b border-border px-4 py-4">
          <BrandMark className="h-8 w-8 shrink-0" />
          <div className="min-w-0">
            <h1 className="truncate text-sm font-bold tracking-tight text-foreground">
              Dellivery NDR
            </h1>
            <p className="truncate text-[11px] text-muted-foreground">Recovery Control Tower</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = view === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => navigate(item.id)}
                className={`flex w-full cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors ${
                  active
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-700 hover:bg-muted/80'
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-emerald-400' : 'text-slate-500'}`} />
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold leading-tight">{item.label}</div>
                  <div className={`truncate text-[10px] ${active ? 'text-slate-300' : 'text-muted-foreground'}`}>
                    {item.desc}
                  </div>
                </div>
              </button>
            )
          })}
        </nav>

        {/* System Status Footer */}
        <div className="border-t border-border p-3">
          <div className="rounded-lg border border-border bg-muted/40 p-2.5 text-[11px]">
            <div className="flex items-center gap-2 font-medium text-foreground">
              <span
                className={`h-2 w-2 rounded-full ${
                  isHealthy ? 'bg-emerald-500' : isDegraded ? 'bg-amber-500' : 'bg-rose-500'
                }`}
              />
              {isHealthy ? 'API Online' : isDegraded ? 'API Degraded' : 'API Offline'}
            </div>
            <div className="mt-1 space-y-0.5 text-[10px] text-muted-foreground">
              <div>IST Date: <span className="font-mono text-foreground">{health?.today_ist || '—'}</span></div>
              <div>NLU: <span className="font-mono text-foreground">{health?.llm_provider || '—'}</span></div>
              <div>Limiter: <span className="font-mono text-foreground">{health?.rate_limiter_backend || 'database'}</span></div>
            </div>
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-50 flex w-64 flex-col bg-card shadow-xl">
            <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
              <div className="flex items-center gap-2">
                <BrandMark className="h-7 w-7" />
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
            <nav className="space-y-1 p-3">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon
                const active = view === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => navigate(item.id)}
                    className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-xs font-semibold ${
                      active ? 'bg-slate-900 text-white' : 'text-slate-700 hover:bg-muted'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </button>
                )
              })}
            </nav>
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile Top Bar */}
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-border bg-card/95 px-4 py-3 backdrop-blur lg:hidden">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation"
              className="rounded-md border border-border p-1.5 text-foreground"
            >
              <Menu className="h-4 w-4" />
            </button>
            <BrandMark className="h-6 w-6" />
            <span className="text-sm font-bold tracking-tight">Dellivery NDR</span>
          </div>
          <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <span
              className={`h-2 w-2 rounded-full ${
                isHealthy ? 'bg-emerald-500' : isDegraded ? 'bg-amber-500' : 'bg-rose-500'
              }`}
            />
            {isHealthy ? 'Online' : isDegraded ? 'Degraded' : 'Offline'}
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 py-5 sm:px-6 lg:py-6">
          {view === 'ops' && (
            <OpsConsole
              onOpenChat={openChat}
              onOpenAnalytics={() => navigate('analytics')}
              onToast={onToast}
            />
          )}
          {view === 'chat' && (
            <CustomerChat initialConversationId={chatConvId} onToast={onToast} />
          )}
          {view === 'analytics' && <AnalyticsView onToast={onToast} />}
          {view === 'system' && (
            <SystemHealthView health={health} onRefresh={fetchHealth} onToast={onToast} />
          )}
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
