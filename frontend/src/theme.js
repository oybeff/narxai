import { useCallback, useState } from 'react'

const KEY = 'narxai.theme'

/** Light by default; the choice is remembered. index.html applies it before the first paint. */
export function useTheme() {
  const [theme, set] = useState(() => document.documentElement.dataset.theme || 'light')
  const toggle = useCallback(() => {
    const next = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try { localStorage.setItem(KEY, next) } catch { /* storage blocked: still switch for this visit */ }
    set(next)
  }, [theme])
  return [theme, toggle]
}
