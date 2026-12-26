import { useEffect, useState } from 'react'
import { Bell, Globe, Lock, ShieldCheck, Store } from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import type { AllowedDate, HealthResponse } from '@/types'

interface SettingsViewProps {
  health: HealthResponse | null
}

export function SettingsView({ health }: SettingsViewProps) {
  const [brands, setBrands] = useState<string[]>([])
  const [dates, setDates] = useState<AllowedDate[]>([])
  const [slots, setSlots] = useState<string[]>([])

  useEffect(() => {
    api
      .shipments({ per_page: 1 })
      .then((res) => setBrands(res.brands))
      .catch(() => {})
    api
      .dates()
      .then((d) => {
        setDates(d.allowed_dates)
        setSlots(d.slots)
      })
      .catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-foreground">Settings & Policies</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Live backend-enforced recovery rules, active brands, and environment-managed integrations. No secrets are exposed in the browser.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Integration Health */}
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-slate-700" />
              <CardTitle className="text-sm font-semibold">Integration Health</CardTitle>
            </div>
            <Badge variant="secondary" className="text-[10px]">Env-managed</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <SettingRow label="Database" value={health?.database === 'connected' ? 'PostgreSQL Connected' : 'Disconnected'} />
            <SettingRow label="NLU Provider" value={health?.llm_provider ?? '—'} />
            <SettingRow label="Rate Limiter" value={`${health?.rate_limiter_backend ?? 'database'} (${health?.tms_rate_limit_rpm ?? 28} rpm)`} />
            <SettingRow label="Evaluator Endpoints" value={health?.eval_endpoints_enabled ? 'Enabled' : 'Disabled'} />
            <SettingRow label="Environment" value={health?.environment ?? '—'} />
            <SettingRow label="API Secrets" value="Server-side only (hidden)" />
          </CardContent>
        </Card>

        {/* Recovery Policies */}
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-teal-700" />
              <CardTitle className="text-sm font-semibold">Recovery Policies</CardTitle>
            </div>
            <Badge variant="outline" className="text-[10px]">Read-only</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <SettingRow label="Reattempt Window" value="Today to +3 days (IST), no Sundays" />
            <SettingRow label="Allowed Dates (Next)" value={dates.map((d) => d.date).join(', ') || '—'} mono />
            <SettingRow label="Delivery Slots" value={slots.join(' · ') || 'morning · afternoon · evening'} />
            <SettingRow label="Pincode Validation" value="Mandatory live TMS check" />
            <SettingRow label="Promised Discounts/Refunds" value="Blocked by policy guard" />
          </CardContent>
        </Card>

        {/* Reminder Configuration */}
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-amber-700" />
              <CardTitle className="text-sm font-semibold">Reminder Configuration</CardTitle>
            </div>
            <Badge variant="outline" className="text-[10px]">Read-only</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <SettingRow label="Max Reminders / Conversation" value="1 (strictly enforced)" />
            <SettingRow label="Post-limit Action" value="Escalate to Operations Desk" />
            <SettingRow label="STOP Opt-Out Override" value="Suppresses all reminders" />
            <p className="pt-1 text-[11px] text-muted-foreground">
              Runtime editing of reminder thresholds is unavailable because this policy is enforced deterministically in the backend orchestrator.
            </p>
          </CardContent>
        </Card>

        {/* Language Preferences */}
        <Card className="shadow-none">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-sky-700" />
              <CardTitle className="text-sm font-semibold">Language Support</CardTitle>
            </div>
            <Badge variant="outline" className="text-[10px]">Auto-detected</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <div className="flex flex-wrap gap-2">
              {['English (en)', 'Hinglish (Roman)', 'Hindi (देवनागरी)', 'Tamil (தமிழ்)'].map((l) => (
                <Badge key={l} variant="success" className="px-2.5 py-1 text-[11px] font-medium">
                  {l}
                </Badge>
              ))}
            </div>
            <p className="text-[11px] text-muted-foreground">
              Conversations dynamically match customer script on every inbound turn and respond in the corresponding native script.
            </p>
          </CardContent>
        </Card>

        {/* Brand Configuration */}
        <Card className="shadow-none lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <Store className="h-4 w-4 text-slate-700" />
              <CardTitle className="text-sm font-semibold">Active D2C Brands</CardTitle>
            </div>
            <Badge variant="secondary" className="text-[10px]">{brands.length} synced</Badge>
          </CardHeader>
          <CardContent className="pt-4">
            {brands.length === 0 ? (
              <p className="text-xs text-muted-foreground">No brands synced yet.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {brands.map((b) => (
                  <span
                    key={b}
                    className="rounded-md border border-border bg-muted/40 px-2.5 py-1 text-xs font-medium text-foreground"
                  >
                    {b}
                  </span>
                ))}
              </div>
            )}
            <p className="mt-3 text-[11px] text-muted-foreground">
              Per-brand custom override editing is unavailable in the current backend API. Brands inherit global recovery, SLA, and consent policies.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function SettingRow({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border/50 pb-2 last:border-b-0 last:pb-0">
      <span className="shrink-0 text-muted-foreground">{label}</span>
      <span className={`text-right font-medium text-foreground ${mono ? 'font-mono text-[11px]' : ''}`}>
        {value}
      </span>
    </div>
  )
}
