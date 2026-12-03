import { useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'

/**
 * A filter kept in the address bar, so a link opens the same view for a colleague.
 * The default is not written to the URL; the history entry is replaced, not added.
 */
export function useQueryState(key, def) {
  const [params, setParams] = useSearchParams()
  const value = params.get(key) ?? def
  const set = useCallback(
    (v) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p)
          if (v == null || v === '' || String(v) === String(def)) n.delete(key)
          else n.set(key, String(v))
          return n
        },
        { replace: true },
      ),
    [key, def, setParams],
  )
  return [value, set]
}
