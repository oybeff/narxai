// Thin API client. All endpoints are documented in docs/API.md.
const base = import.meta.env.VITE_API_BASE || ''

// Reference data never changes during a session: keep it in memory (the promise, so parallel callers share one request).
const STATIC = new Set(['/products', '/regions', '/factors/info'])
const cache = new Map()

export function get(path, params = {}) {
  if (!STATIC.has(path)) return request(path, params)
  const key = `${path}?${JSON.stringify(params)}`
  if (!cache.has(key)) cache.set(key, request(path, params).catch((e) => { cache.delete(key); throw e }))
  return cache.get(key)
}

async function request(path, params) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== '')).toString()
  const r = await fetch(`${base}/api${path}${qs ? `?${qs}` : ''}`)
  if (!r.ok) throw new Error(`${r.status}: ${(await r.text()).slice(0, 200)}`)
  return r.json()
}

export async function post(path, body) {
  const r = await fetch(`${base}/api${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`${r.status}: ${(await r.text()).slice(0, 200)}`)
  return r.json()
}

export const NATIONAL = 'Республика Узбекистан'

export const fmt = (v, d = 0) =>
  v === null || v === undefined ? '—' : Number(v).toLocaleString('ru-RU', { maximumFractionDigits: d, minimumFractionDigits: d })
export const pct = (v, d = 1) => (v === null || v === undefined ? '—' : `${v > 0 ? '+' : ''}${fmt(v, d)}%`)
