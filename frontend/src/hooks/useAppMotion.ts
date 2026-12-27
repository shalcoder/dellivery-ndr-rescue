import { useEffect, useState } from 'react'

/** Returns a debounced copy of `value` after `delayMs` milliseconds. */
export function useDebouncedValue<T>(value: T, delayMs = 220): T {
  const [debounced, setDebounced] = useState<T>(value)
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(value), delayMs)
    return () => window.clearTimeout(t)
  }, [value, delayMs])
  return debounced
}

/** Tracks browser online/offline connectivity state cleanly. */
export function useOnlineStatus(): boolean {
  const [online, setOnline] = useState<boolean>(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  )

  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
    }
  }, [])

  return online
}

interface ShortcutOptions {
  onNavigate?: (index: number) => void
  onEscape?: () => void
  onRefresh?: () => void
}

/**
 * Keyboard power-user shortcuts for the Control Tower:
 * - 1..6: quick switch between sidebar screens
 * - R: refresh health status
 * - Escape: close open drawers/modals
 * Automatically ignored while typing inside inputs, textareas, or selects.
 */
export function useKeyboardShortcuts({ onNavigate, onEscape, onRefresh }: ShortcutOptions): void {
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        onEscape?.()
        return
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const target = e.target as HTMLElement | null
      const tag = target?.tagName?.toLowerCase()
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable) {
        return
      }
      if (e.key >= '1' && e.key <= '6') {
        onNavigate?.(Number(e.key) - 1)
      } else if (e.key.toLowerCase() === 'r') {
        onRefresh?.()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onNavigate, onEscape, onRefresh])
}
