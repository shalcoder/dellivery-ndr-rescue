import { useCallback, useEffect, useState } from 'react'
import { LayoutDashboard, MessageCircle, PackageCheck } from 'lucide-react'
import { api } from '@/api'
import { CustomerChat } from '@/components/CustomerChat'
import { OpsConsole } from '@/components/OpsConsole'
import { Badge } from '@/components/ui/badge'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import type { HealthResponse } from '@/types'

type Toast = { id: number; message: string; tone: 'info' | 'error' | 'success' }

export function App() {
  const [view, setView] = useState<'ops' | 'chat'>('ops')
  const [chatConvId, setChatConvId] = useState<string | null>(null)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [toast, setToast] = useState<Toast | null>(null)

  const onToast = useCallback((message: string, tone: 'info' | 'error' | 'success' = 'info') => {
    const id = Date.now()
    setToast({ id, message, tone })
    window.setTimeout(() => {
      setToast((prev) => (prev?.id === id ? null : prev))
    }, 4000)
  }, [])

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth({ status: 'offline', today_ist: '', llm_provider: '' }))
  }, [])

  function openChat(conversationId: string) {
    setChatConvId(conversationId)
    setView('chat')
  }

  const isHealthy = health?.status === 'ok'
  const isDegraded = health?.status === 'degraded'

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-20 border-b border-border bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs">
              <PackageCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-foreground">
                Dellivery NDR Rescue
              </h1>
              <p className="text-[11px] text-muted-foreground">
                Multilingual Delivery Recovery · Deterministic TMS Orchestration
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Badge
              variant="outline"
              className="hidden items-center gap-1.5 bg-muted/50 px-2.5 py-1 text-[11px] font-normal text-muted-foreground sm:inline-flex"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isHealthy
                    ? 'bg-emerald-500'
                    : isDegraded
                      ? 'bg-amber-500'
                      : 'bg-rose-500'
                }`}
              />
              {isHealthy || isDegraded ? (
                <span>
                  {isDegraded ? 'API Degraded' : 'API Online'} · IST {health.today_ist} · NLU:{' '}
                  {health.llm_provider === 'none' ? 'deterministic' : health.llm_provider}
                  {health.outbox_pending != null && health.outbox_pending > 0
                    ? ` · Outbox: ${health.outbox_pending}`
                    : ''}
                </span>
              ) : (
                <span>API Offline</span>
              )}
            </Badge>

            <Tabs
              value={view}
              onValueChange={(v) => setView(v as 'ops' | 'chat')}
              className="gap-0"
            >
              <TabsList className="h-9 border border-border bg-muted p-0.5">
                <TabsTrigger
                  value="ops"
                  className="px-3 py-1.5 text-xs data-[state=active]:text-primary"
                >
                  <LayoutDashboard className="h-3.5 w-3.5" />
                  Operations Console
                </TabsTrigger>
                <TabsTrigger
                  value="chat"
                  className="px-3 py-1.5 text-xs data-[state=active]:text-[#075E54]"
                >
                  <MessageCircle className="h-3.5 w-3.5" />
                  Customer Chat
                </TabsTrigger>
              </TabsList>
            </Tabs>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-5">
        {view === 'ops' ? (
          <OpsConsole onOpenChat={openChat} onToast={onToast} />
        ) : (
          <CustomerChat initialConversationId={chatConvId} onToast={onToast} />
        )}
      </main>

      {toast && (
        <div className="fixed bottom-4 right-4 z-50" role="status" aria-live="polite">
          <div
            className={`rounded-xl border px-4 py-2.5 text-xs font-medium shadow-lg ${
              toast.tone === 'error'
                ? 'border-rose-200 bg-rose-50 text-rose-800'
                : toast.tone === 'success'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-border bg-card text-card-foreground'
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
