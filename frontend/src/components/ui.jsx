import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Icon from './icons.jsx'
import { SmartTable, StatusChip } from './table.jsx'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { fmt } from '../api.js'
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

export function Status({ state, empty, emptyText, children }) {
  const { t } = useT()
  if (state.loading) return <div className="py-6" aria-busy="true"><span className="sr-only">{t('Загружаем данные…')}</span><div className="h-3 w-2/5 animate-pulse rounded bg-sunken" /><div className="mt-3 h-40 animate-pulse rounded-lg bg-sunken" /></div>
  if (state.error)
    return (
      <div className="rounded-lg border border-pomegranate/30 bg-pomegranate/5 p-4 text-sm">
        <p className="font-medium text-pomegranate">{t('API не отвечает')}: {state.error.message}</p>
        <p className="mt-1 text-muted">{t('Проверьте, что сервер запущен')}: <code>uvicorn backend.app.main:app --port 8000</code></p>
      </div>
    )
  if (empty && empty(state.data)) return <p className="py-10 text-muted">{emptyText ?? t('Нет данных для выбранных фильтров. Смените регион или товар.')}</p>
  return children(state.data)
}

/** Copy the current address: the filters live in it. Works on plain http too (no clipboard API there). */
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text)
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  document.execCommand('copy')
  ta.remove()
  return Promise.resolve()
}

function PageActions() {
  const { t } = useT()
  const [copied, setCopied] = useState(false)
  const btn = 'inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-[13px] font-medium text-muted hover:bg-sunken hover:text-ink'
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1 -ml-2 print:hidden">
      <button type="button" className={btn} onClick={() => window.print()}>
        <Icon name="print" size={16} />{t('Печать / PDF')}
      </button>
      <button type="button" className={btn} aria-live="polite"
        onClick={() => copyText(window.location.href).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000) })}>
        <Icon name={copied ? 'check' : 'link'} size={16} />{copied ? t('Ссылка скопирована') : t('Ссылка с фильтрами')}
      </button>
    </div>
  )
}

export function PageHead({ title, lead, children }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
      <div className="min-w-0">
        <h1 className="break-words text-[26px] font-bold leading-tight tracking-[-0.025em] md:text-[32px]">{title}</h1>
        {lead && <p className="mt-1.5 max-w-[68ch] text-[15px] leading-relaxed text-muted">{lead}</p>}
        <PageActions />
      </div>
      <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:flex-wrap sm:items-end">{children}</div>
    </header>
  )
}

/** A panel with a serif title: the unit every page is built from. */
export function Section({ title, note, children, className = '', aside }) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-4 md:p-6 ${className}`}>
      {(title || note || aside) && (
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <div className="min-w-0">
            {title && <h2 className="font-serif text-[20px] font-bold leading-snug tracking-[-0.01em]">{title}</h2>}
            {note && <p className="mt-0.5 text-sm text-muted">{note}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  )
}

/**
 * A chart as an exhibit, after Our World in Data: title and subtitle, view tabs (line / map / bars / table)
 * switching in place, the source under the chart. `views` = [{ id, label, icon, render }].
 */
export function ChartFrame({ title, subtitle, views, footer, className = '', controls }) {
  const { t } = useT()
  const [on, setOn] = useState(views[0].id)
  const view = views.find((v) => v.id === on) ?? views[0]
  return (
    <section className={`flex flex-col rounded-xl border border-line bg-surface p-4 md:p-6 break-inside-avoid ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-[70ch]">
          <h2 className="font-serif text-[20px] font-bold leading-snug tracking-[-0.01em]">{title}</h2>
          {subtitle && <p className="mt-1 text-[14px] leading-relaxed text-muted">{subtitle}</p>}
        </div>
        {controls}
      </div>
      {views.length > 1 && (
        <div role="tablist" aria-label={t('Вид')} className="mt-4 inline-flex w-fit rounded-lg border border-line p-0.5 print:hidden">
          {views.map((v) => (
            <button key={v.id} type="button" role="tab" aria-selected={v.id === view.id} onClick={() => setOn(v.id)}
              className={`flex h-8 items-center gap-1.5 rounded-md px-3 text-[13px] font-medium transition-colors duration-150 ${
                v.id === view.id ? 'bg-cobalt-soft text-cobalt' : 'text-muted hover:text-ink'}`}>
              <Icon name={v.icon} size={16} />{t(v.label)}
            </button>
          ))}
        </div>
      )}
      <div className="mt-4 min-w-0 flex-1" role="tabpanel">{view.render()}</div>
      {footer && <div className="mt-3 border-t border-line pt-3">{footer}</div>}
    </section>
  )
}

/** Four figures in one strip, separated by hairlines (not four floating cards). */
export function StatStrip({ items }) {
  return (
    <dl className="mb-6 grid grid-cols-2 overflow-hidden rounded-xl border border-line bg-surface md:grid-cols-4">
      {items.map(({ label, value, note, to }, i) => (
        <div key={label} className={`min-w-0 p-4 md:p-5 ${i % 2 ? 'border-l border-line' : ''} ${i > 1 ? 'border-t border-line md:border-t-0' : ''} ${i === 2 ? 'md:border-l' : ''}`}>
          <dt className="text-[13px] text-muted">{label}</dt>
          <dd className="mt-1 text-[28px] font-semibold leading-tight tracking-[-0.02em] md:text-[32px]">
            {to ? <Link to={to} className="hover:text-cobalt">{value}</Link> : value}
          </dd>
          {note && <dd className="mt-0.5 text-[13px] leading-snug text-muted">{note}</dd>}
        </div>
      ))}
    </dl>
  )
}

/** The table view of an exhibit: columns = [[key, label, format?]]; sortable and downloadable. */
export function DataTable({ columns, rows, max = 'max-h-[360px]', name }) {
  return <SmartTable name={name} max={max} rows={rows} columns={columns.map(([key, label, fmt]) => ({ key, label, fmt }))} />
}

export function Select({ label, value, onChange, options }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-[13px] text-muted">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-10 w-full min-w-0 max-w-full truncate rounded-lg border border-line bg-surface px-3 text-base text-ink hover:border-muted/60 sm:w-auto sm:min-w-52 sm:text-sm"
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
    <span className="inline-flex items-center gap-1.5 rounded-full border border-saffron/50 bg-saffron/10 px-2.5 py-0.5 text-xs font-medium text-warn-ink">
      {t('Синтетические данные')}
    </span>
  )
}

// Evidence wording, not a verdict: the inspector decides.
export const VERDICT = {
  fake: ['Скидка не подтверждается историей цены', 'crit'],
  suspicious: ['Требует проверки', 'warn'],
  ok: ['Скидка подтверждена', 'ok'],
  no_promo: ['Без акции', 'neutral'],
}
export function Verdict({ v }) {
  const { t } = useT()
  const [label, tone] = VERDICT[v] || [v, 'neutral']
  return <StatusChip tone={tone}>{t(label)}</StatusChip>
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
      <div className="mt-3 print:hidden">
        <button
          onClick={ask}
          className="h-9 rounded-lg border border-cobalt/40 px-3.5 text-sm font-medium text-cobalt transition-colors duration-150 hover:bg-cobalt-soft"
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
    <div className="mt-3 rounded-lg bg-cobalt-soft p-4 text-sm leading-relaxed" aria-live="polite">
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

// shared by the market and weekly pages
export const AXIS = { fontSize: 12, fill: 'var(--c-muted)' }

export function Table({ head, children }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] border-collapse text-sm">
        <thead>
          <tr className="border-b border-line text-left text-muted">
            {head.map((h, i) => <th key={h} className={`px-2 py-2 font-medium ${i ? 'text-right' : ''}`}>{h}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

export const Td = ({ children, left }) => <td className={`px-2 py-2 ${left ? '' : 'whitespace-nowrap text-right'}`}>{children}</td>

export function Tip({ active, payload, render }) {
  if (!active || !payload?.length) return null
  return <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-[0_6px_20px_-8px_rgb(15_25_40/0.25)]">{render(payload[0].payload)}</div>
}

export function Legend2({ items }) {
  return (
    <ul className="mb-2 flex flex-wrap gap-4 text-sm">
      {items.map(([label, color]) => (
        <li key={label} className="flex items-center gap-2"><span className="inline-block h-0.5 w-5" style={{ background: color }} />{label}</li>
      ))}
    </ul>
  )
}

export function TwoLines({ rows, a, b, labelA, labelB, unit = '' }) {
  const f = (v) => `${fmt(v, 1)}${unit}`
  return (
    <>
      <Legend2 items={[[labelA, 'var(--c-s1)'], [labelB, 'var(--c-s2)']]} />
      <div className="h-64">
        <ResponsiveContainer>
          <LineChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
            <CartesianGrid stroke="var(--c-grid)" vertical={false} />
            <XAxis dataKey="x" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={40} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52} tickFormatter={f} domain={['auto', 'auto']} />
            <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.x}</p><p>{labelA}: {f(r[a])}</p><p>{labelB}: {f(r[b])}</p></>} />} />
            <Line isAnimationActive={false} dataKey={a} stroke="var(--c-s1)" strokeWidth={2} dot={false} />
            <Line isAnimationActive={false} dataKey={b} stroke="var(--c-s2)" strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  )
}
