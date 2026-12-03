import { useEffect, useState } from 'react'
import { useT } from '../i18n/index.jsx'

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
  const { t } = useT()
  if (state.loading) return <p className="py-10 text-muted">{t('Загружаем данные…')}</p>
  if (state.error)
    return (
      <div className="rounded-md border border-pomegranate/30 bg-pomegranate/5 p-4 text-sm">
        <p className="font-medium text-pomegranate">{t('API не отвечает')}: {state.error.message}</p>
        <p className="mt-1 text-muted">{t('Проверьте, что сервер запущен')}: <code>uvicorn backend.app.main:app --port 8000</code></p>
      </div>
    )
  if (empty && empty(state.data)) return <p className="py-10 text-muted">{t('Нет данных для выбранных фильтров. Смените регион или товар.')}</p>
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
  const { t } = useT()
  return (
    <p className="mt-2 text-xs text-muted">
      {t('Источник: {source}. Наблюдение: {period}. Периодичность: {frequency}. Валюта: UZS{unit}.', {
        source: t(source), period: period ?? '—', frequency: t(frequency), unit: unit ? `, ${t(unit)}` : '',
      })}
    </p>
  )
}

export function DemoBadge() {
  const { t } = useT()
  return (
    <span className="rounded-full border border-saffron bg-saffron/10 px-2.5 py-0.5 text-xs font-medium text-[#7a5a08]">
      {t('Синтетические данные')}
    </span>
  )
}

const VERDICT = {
  fake: ['Фиктивная скидка', 'bg-pomegranate text-white'],
  suspicious: ['Требует проверки', 'bg-saffron text-ink'],
  ok: ['Скидка подтверждена', 'bg-teal text-white'],
}
export function Verdict({ v }) {
  const { t } = useT()
  const [label, cls] = VERDICT[v] || [v, 'bg-line']
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${cls}`}>{t(label)}</span>
}

/** Explanation from the local LLM, streamed word by word; validated on the server before it is kept. */
export function Explain({ kind, facts }) {
  const { t } = useT()
  const [text, setText] = useState('')
  const [meta, setMeta] = useState(null)
  const [news, setNews] = useState(null)
  const [state, setState] = useState('idle') // idle | streaming | done | error
  async function ask() {
    setState('streaming')
    setText('')
    setMeta(null)
    try {
      const r = await fetch(`${import.meta.env.VITE_API_BASE || ''}/api/explain/stream`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind, facts }),
      })
      if (!r.ok || !r.body) throw new Error(`${r.status}`)
      const reader = r.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let i
        while ((i = buf.indexOf('\n')) >= 0) {
          const line = buf.slice(0, i).trim()
          buf = buf.slice(i + 1)
          if (!line) continue
          const ev = JSON.parse(line)
          if (ev.news_hypotheses) setNews(ev.news_hypotheses)
          if (ev.delta) setText((x) => x + ev.delta)
          if (ev.done) {
            if (ev.replace) setText(ev.replace)
            setMeta(ev)
          }
        }
      }
      setState('done')
    } catch (e) {
      setText(t('Объяснение не получено: {m}. Проверьте, что сервер API запущен.', { m: e.message }))
      setState('error')
    }
  }
  if (state === 'idle')
    return (
      <div className="mt-3">
        <button
          onClick={ask}
          className="rounded-md border border-cobalt px-3 py-1.5 text-sm font-medium text-cobalt hover:bg-cobalt-soft"
        >
          {t('Объяснить простым языком')}
        </button>
      </div>
    )
  const note = !meta
    ? t('Модель пишет объяснение…')
    : meta.engine === 'template'
      ? t('Локальная модель недоступна или ответ не прошёл проверку — показан шаблон по тем же цифрам.')
      : t('Сформулировано моделью {e}{c}. Числа сверены с фактами. Это сигнал, а не вывод о нарушении.', {
          e: meta.engine, c: meta.cached ? t(' (из кеша)') : '',
        })
  return (
    <div className="mt-3 rounded-md bg-cobalt-soft p-3 text-sm leading-relaxed" aria-live="polite">
      <p className="whitespace-pre-line">{text || '…'}</p>
      {news && news.length > 0 && (
        <div className="mt-3 border-t border-line pt-2">
          <p className="text-xs font-medium text-muted">{t('Новости за период — гипотезы для проверки, не доказанная причина')}</p>
          <ul className="mt-1 space-y-0.5 text-xs text-ink/80">
            {news.map((n) => <li key={n}>{n}</li>)}
          </ul>
        </div>
      )}
      <p className="mt-2 text-xs text-muted">{note}</p>
    </div>
  )
}

export function Export({ s }) {
  const { t, lang } = useT()
  if (!s.id) return null
  const base = `/api/signals/${encodeURIComponent(s.id)}/export?lang=${lang}`
  return (
    <span className="flex items-center gap-3">
      <a className="text-cobalt underline underline-offset-4" href={`${base}&format=html`} target="_blank" rel="noreferrer">
        {t('Скачать карточку (печать в PDF)')}
      </a>
      <a className="text-cobalt underline underline-offset-4" href={`${base}&format=csv`}>CSV</a>
    </span>
  )
}
