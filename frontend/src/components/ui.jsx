import { useEffect, useState } from 'react'
import { post } from '../api.js'

export function useApi(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  useEffect(() => {
    let alive = true
    setState((s) => ({ ...s, loading: true, error: null }))
    fn()
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }))
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return state
}

export function Status({ state, empty, children }) {
  if (state.loading) return <p className="py-10 text-muted">Загружаем данные…</p>
  if (state.error)
    return (
      <div className="rounded-md border border-pomegranate/30 bg-pomegranate/5 p-4 text-sm">
        <p className="font-medium text-pomegranate">API не отвечает: {state.error.message}</p>
        <p className="mt-1 text-muted">Проверьте, что сервер запущен: <code>uvicorn backend.app.main:app --port 8000</code></p>
      </div>
    )
  if (empty && empty(state.data)) return <p className="py-10 text-muted">Нет данных для выбранных фильтров. Смените регион или товар.</p>
  return children(state.data)
}

export function PageHead({ title, children }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <h1 className="min-w-0 break-words text-2xl font-semibold leading-tight tracking-[-0.01em] md:text-[28px]">{title}</h1>
      <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:flex-wrap sm:items-center">{children}</div>
    </header>
  )
}

export function Section({ title, note, children, className = '' }) {
  return (
    <section className={`border-t border-line pt-5 ${className}`}>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {note && <p className="text-sm text-muted">{note}</p>}
      </div>
      {children}
    </section>
  )
}

export function Select({ label, value, onChange, options }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-sm text-muted">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full min-w-0 max-w-full truncate rounded-md border border-line bg-white px-3 py-2.5 text-base text-ink sm:w-auto sm:min-w-52 sm:py-2 sm:text-sm"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </label>
  )
}

export function SourceLine({ source, period, frequency = 'ежемесячно', unit }) {
  return (
    <p className="mt-2 text-xs text-muted">
      Источник: {source}. Наблюдение: {period}. Периодичность: {frequency}. Валюта: UZS{unit ? `, ${unit}` : ''}.
    </p>
  )
}

export function DemoBadge() {
  return (
    <span className="rounded-full border border-saffron bg-saffron/10 px-2.5 py-0.5 text-xs font-medium text-[#7a5a08]">
      Синтетические данные
    </span>
  )
}

const VERDICT = {
  fake: ['Фиктивная скидка', 'bg-pomegranate text-white'],
  suspicious: ['Требует проверки', 'bg-saffron text-ink'],
  ok: ['Скидка подтверждена', 'bg-teal text-white'],
}
export function Verdict({ v }) {
  const [label, cls] = VERDICT[v] || [v, 'bg-line']
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${cls}`}>{label}</span>
}

/** Explanation: shows the deterministic text instantly, asks the local LLM on demand. */
export function Explain({ kind, facts }) {
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  async function ask() {
    setBusy(true)
    try {
      setRes(await post('/explain', { kind, facts }))
    } catch (e) {
      setRes({ text: `Объяснение не получено: ${e.message}`, engine: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-3">
      {res ? (
        <div className="rounded-md bg-cobalt-soft p-3 text-sm leading-relaxed">
          <p>{res.text}</p>
          <p className="mt-2 text-xs text-muted">
            {res.engine === 'template' ? 'Локальная модель недоступна — показан шаблон по тем же цифрам.' : `Сформулировано моделью ${res.engine} по цифрам выше. Это сигнал, а не вывод о нарушении.`}
          </p>
        </div>
      ) : (
        <button
          onClick={ask}
          disabled={busy}
          className="rounded-md border border-cobalt px-3 py-1.5 text-sm font-medium text-cobalt hover:bg-cobalt-soft disabled:opacity-60"
        >
          {busy ? 'Модель формулирует объяснение…' : 'Объяснить простым языком'}
        </button>
      )}
    </div>
  )
}
