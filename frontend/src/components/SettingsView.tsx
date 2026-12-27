import { useEffect, useState } from 'react'
import { Bell, Check, Globe, Lock, Save, ShieldCheck, Store } from 'lucide-react'
import { api } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import type { AllowedDate, BrandPolicy, HealthResponse } from '@/types'

interface SettingsViewProps {
  health: HealthResponse | null
}

const ALL_SLOTS: ('morning' | 'afternoon' | 'evening')[] = ['morning', 'afternoon', 'evening']

export function SettingsView({ health }: SettingsViewProps) {
  const [policies, setPolicies] = useState<BrandPolicy[]>([])
  const [savingBrand, setSavingBrand] = useState<string | null>(null)
  const [savedBrand, setSavedBrand] = useState<string | null>(null)
  const [policyError, setPolicyError] = useState<string | null>(null)
  const [dates, setDates] = useState<AllowedDate[]>([])
  const [slots, setSlots] = useState<string[]>([])

  useEffect(() => {
    api
      .brandPolicies()
      .then((res) => setPolicies(res.policies))
      .catch((err) => setPolicyError(err instanceof Error ? err.message : 'Failed to load brand policies'))
    api
      .dates()
      .then((d) => {
        setDates(d.allowed_dates)
        setSlots(d.slots)
      })
      .catch(() => {})
  }, [])

  function updateLocalPolicy(brand: string, patch: Partial<BrandPolicy>) {
    setPolicies((prev) => prev.map((p) => (p.brand === brand ? { ...p, ...patch } : p)))
  }

  function toggleSlot(brand: string, slot: 'morning' | 'afternoon' | 'evening') {
    setPolicies((prev) =>
      prev.map((p) => {
        if (p.brand !== brand) return p
        const exists = p.allowed_slots.includes(slot)
        if (exists && p.allowed_slots.length === 1) return p // require at least one slot
        const next = exists
          ? p.allowed_slots.filter((s) => s !== slot)
          : ALL_SLOTS.filter((s) => s === slot || p.allowed_slots.includes(s))
        return { ...p, allowed_slots: next }
      }),
    )
  }

  async function savePolicy(policy: BrandPolicy) {
    setSavingBrand(policy.brand)
    setPolicyError(null)
    try {
      const updated = await api.updateBrandPolicy(policy.brand, {
        default_language: policy.default_language,
        allowed_slots: policy.allowed_slots,
        reminder_enabled: policy.reminder_enabled,
      })
      setPolicies((prev) => prev.map((p) => (p.brand === policy.brand ? updated : p)))
      setSavedBrand(policy.brand)
      window.setTimeout(() => setSavedBrand((b) => (b === policy.brand ? null : b)), 1800)
    } catch (err) {
      setPolicyError(err instanceof Error ? err.message : 'Failed to save policy')
    } finally {
      setSavingBrand(null)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-foreground">Settings & Policies</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Live backend-enforced recovery rules, editable per-brand policies, and environment-managed integrations. No secrets are exposed in the browser.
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
              <CardTitle className="text-sm font-semibold">Global Recovery Guardrails</CardTitle>
            </div>
            <Badge variant="outline" className="text-[10px]">Read-only</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <SettingRow label="Reattempt Window" value="Today to +3 days (IST), no Sundays" />
            <SettingRow label="Allowed Dates (Next)" value={dates.map((d) => d.date).join(', ') || '—'} mono />
            <SettingRow label="Global Delivery Slots" value={slots.join(' · ') || 'morning · afternoon · evening'} />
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
            <Badge variant="outline" className="text-[10px]">Hard cap</Badge>
          </CardHeader>
          <CardContent className="space-y-2.5 pt-4 text-xs">
            <SettingRow label="Max Reminders / Conversation" value="1 (strictly enforced)" />
            <SettingRow label="Post-limit Action" value="Escalate to Operations Desk" />
            <SettingRow label="STOP Opt-Out Override" value="Suppresses all reminders" />
            <p className="pt-1 text-[11px] text-muted-foreground">
              Individual brands can disable reminders below, but no brand can exceed the global hard cap of 1 reminder per conversation.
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
              Conversations use the brand default language when customer preference is unset, and dynamically match customer script on every inbound turn.
            </p>
          </CardContent>
        </Card>

        {/* Per-Brand Policy Overrides (Backed by PostgreSQL brand_policies) */}
        <Card className="shadow-none lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between border-b border-border/70 pb-3">
            <div className="flex items-center gap-2">
              <Store className="h-4 w-4 text-slate-700" />
              <CardTitle className="text-sm font-semibold">Per-Brand Recovery Policies</CardTitle>
            </div>
            <Badge variant="success" className="text-[10px]">{policies.length} brands</Badge>
          </CardHeader>
          <CardContent className="pt-4">
            {policyError && (
              <div className="mb-3 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                {policyError}
              </div>
            )}
            {policies.length === 0 ? (
              <p className="text-xs text-muted-foreground">No brands synced yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-[11px] text-muted-foreground">
                      <th className="py-2 pr-3 font-medium">Brand</th>
                      <th className="py-2 pr-3 font-medium">Default Language</th>
                      <th className="py-2 pr-3 font-medium">Allowed Slots</th>
                      <th className="py-2 pr-3 font-medium">Reminders (max 1)</th>
                      <th className="py-2 text-right font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {policies.map((p) => (
                      <tr key={p.brand}>
                        <td className="py-2.5 pr-3 font-medium text-foreground">
                          <div className="flex items-center gap-2">
                            <span>{p.brand}</span>
                            {p.is_custom && (
                              <Badge variant="secondary" className="text-[9px]">Custom</Badge>
                            )}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3">
                          <select
                            aria-label={`${p.brand} default language`}
                            value={p.default_language}
                            onChange={(e) =>
                              updateLocalPolicy(p.brand, {
                                default_language: e.target.value as BrandPolicy['default_language'],
                              })
                            }
                            className="rounded-md border border-input bg-background px-2 py-1 text-xs text-foreground"
                          >
                            <option value="en">English (en)</option>
                            <option value="hinglish">Hinglish</option>
                            <option value="hi">Hindi (hi)</option>
                            <option value="ta">Tamil (ta)</option>
                          </select>
                        </td>
                        <td className="py-2.5 pr-3">
                          <div className="flex flex-wrap gap-1.5">
                            {ALL_SLOTS.map((slot) => {
                              const active = p.allowed_slots.includes(slot)
                              return (
                                <button
                                  key={slot}
                                  type="button"
                                  onClick={() => toggleSlot(p.brand, slot)}
                                  className={`cursor-pointer rounded border px-2 py-0.5 text-[11px] font-medium capitalize transition-colors ${
                                    active
                                      ? 'border-teal-600 bg-teal-50 text-teal-800'
                                      : 'border-border bg-card text-muted-foreground hover:bg-muted'
                                  }`}
                                >
                                  {slot}
                                </button>
                              )
                            })}
                          </div>
                        </td>
                        <td className="py-2.5 pr-3">
                          <label className="inline-flex cursor-pointer items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={p.reminder_enabled}
                              onChange={(e) =>
                                updateLocalPolicy(p.brand, { reminder_enabled: e.target.checked })
                              }
                              className="h-3.5 w-3.5 rounded border-border accent-teal-700"
                            />
                            <span className="text-[11px] text-foreground">
                              {p.reminder_enabled ? 'Enabled' : 'Disabled'}
                            </span>
                          </label>
                        </td>
                        <td className="py-2.5 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 gap-1 px-2.5 text-[11px]"
                            disabled={savingBrand === p.brand}
                            onClick={() => void savePolicy(p)}
                          >
                            {savedBrand === p.brand ? (
                              <>
                                <Check className="h-3 w-3 text-emerald-600" />
                                Saved
                              </>
                            ) : (
                              <>
                                <Save className="h-3 w-3" />
                                {savingBrand === p.brand ? 'Saving...' : 'Save'}
                              </>
                            )}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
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
