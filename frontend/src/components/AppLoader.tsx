import { useEffect, useState } from 'react'
import { BrandMark } from '@/components/BrandMark'

interface AppLoaderProps {
  ready: boolean
}

/**
 * Branded Control Tower boot loader.
 * Smoothly exits once /api/health resolves (or after a short 950ms ceiling so it never blocks).
 */
export function AppLoader({ ready }: AppLoaderProps) {
  const [minElapsed, setMinElapsed] = useState(false)
  const [maxElapsed, setMaxElapsed] = useState(false)
  const [unmounted, setUnmounted] = useState(false)

  useEffect(() => {
    const tMin = window.setTimeout(() => setMinElapsed(true), 420)
    const tMax = window.setTimeout(() => setMaxElapsed(true), 950)
    return () => {
      window.clearTimeout(tMin)
      window.clearTimeout(tMax)
    }
  }, [])

  const exiting = (ready && minElapsed) || maxElapsed

  useEffect(() => {
    if (!exiting) return
    const t = window.setTimeout(() => setUnmounted(true), 300)
    return () => window.clearTimeout(t)
  }, [exiting])

  if (unmounted) return null

  return (
    <div
      className={`dlv-splash fixed inset-0 z-50 flex flex-col items-center justify-center bg-background ${
        exiting ? 'dlv-splash-exit' : 'opacity-100'
      }`}
      role="status"
      aria-live="polite"
      aria-label="Loading Dellivery NDR Control Tower"
    >
      <div className="relative flex h-20 w-20 items-center justify-center">
        <div
          className="dlv-orbit-ring absolute inset-0 rounded-2xl border-2 border-transparent border-t-teal-600 border-r-emerald-500/40"
          aria-hidden="true"
        />
        <div className="flex h-14 w-14 items-center justify-center rounded-xl border border-border bg-card shadow-sm">
          <BrandMark className="h-9 w-9" />
        </div>
      </div>

      <div className="mt-5 text-center">
        <div className="text-sm font-semibold tracking-tight text-foreground">
          Dellivery NDR Rescue
        </div>
        <div className="mt-1 text-[11px] text-muted-foreground">
          Connecting to Control Tower…
        </div>
      </div>

      <div className="mt-5 h-1 w-44 overflow-hidden rounded-full bg-border/80">
        <div className="dlv-progress-bar h-full w-full rounded-full bg-gradient-to-r from-teal-600 via-emerald-500 to-teal-700" />
      </div>
    </div>
  )
}
