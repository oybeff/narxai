import { useMemo, useState } from 'react'
import Icon from './icons.jsx'
import { useT } from '../i18n/index.jsx'

/**
 * The one table of the app: click a header to sort, «Скачать CSV» saves exactly the rows on screen
 * (Excel-ready: UTF-8 with BOM, ";" separator, decimal comma).
 *
 * columns: [{ key, label, fmt?(v, r), value?(r) (raw value for sorting and CSV), csv?(v, r), left?, sort? (default true), wrap? }]
 * The first column is left-aligned by default, the others right-aligned (numbers).
 */
export function SmartTable({ columns, rows, name = 'table', rowKey, onRow, isActive, max = '', minW = 0, toolbar = true, note }) {
  const { t } = useT()
  const [sort, setSort] = useState(null) // { key, dir: 1 | -1 }
  const cols = columns.map((c, i) => ({ left: i === 0, sort: true, ...c }))
  const raw = (c, r) => (c.value ? c.value(r) : r[c.key])

  const shown = useMemo(() => {
    if (!sort) return rows
    const c = cols.find((x) => x.key === sort.key)
    if (!c) return rows
    return [...rows].sort((a, b) => {
      const x = raw(c, a)
      const y = raw(c, b)
      if (x == null || x === '') return 1
      if (y == null || y === '') return -1
      const d = typeof x === 'number' && typeof y === 'number' ? x - y : String(t(String(x))).localeCompare(String(t(String(y))), 'ru')
      return d * sort.dir
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, sort, columns])

  function clickHead(c) {
    if (!c.sort) return
    const v = rows.map((r) => raw(c, r)).find((x) => x != null)
    const first = typeof v === 'number' ? -1 : 1 // numbers: largest first; text: А → Я
    setSort((s) => (s?.key !== c.key ? { key: c.key, dir: first } : s.dir === first ? { key: c.key, dir: -first } : null))
  }

  function download() {
    const cell = (v) => {
      if (v == null) return ''
      if (typeof v === 'number') return String(Math.round(v * 10000) / 10000).replace('.', ',')
      const s = String(v)
      return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
    }
    const csvOf = (c, r) => {
      const v = raw(c, r)
      if (c.csv) return c.csv(v, r)
      return typeof v === 'string' ? t(v) : v
    }
    const lines = [cols.map((c) => cell(c.label)).join(';'), ...shown.map((r) => cols.map((c) => cell(csvOf(c, r))).join(';'))]
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `narxai-${name}-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }

  return (
    <div className="min-w-0">
      {toolbar && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[13px] text-muted print:hidden">
          <span>{note ?? t('{n} строк · нажмите на заголовок, чтобы отсортировать', { n: rows.length })}</span>
          <button type="button" onClick={download}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-2.5 font-medium text-ink hover:border-muted/60 hover:bg-sunken">
            <Icon name="download" size={15} />{t('Скачать CSV')}
          </button>
        </div>
      )}
      <div className={`overflow-auto rounded-lg border border-line print:max-h-none print:overflow-visible ${max}`}>
        <table className="w-full border-collapse text-sm" style={minW ? { minWidth: minW } : undefined}>
          <thead className="sticky top-0 z-[1] bg-sunken">
            <tr className="text-muted">
              {cols.map((c) => {
                const on = sort?.key === c.key
                return (
                  <th key={c.key} scope="col" aria-sort={on ? (sort.dir > 0 ? 'ascending' : 'descending') : undefined}
                    className={`px-3 py-2 align-bottom font-medium ${c.left ? 'text-left' : 'text-right'}`}>
                    {c.sort ? (
                      <button type="button" onClick={() => clickHead(c)}
                        className={`inline-flex items-center gap-1 hover:text-ink ${c.left ? '' : 'flex-row-reverse'} ${on ? 'text-ink' : ''}`}>
                        <span className="text-left">{c.label}</span>
                        <Icon name="chevron" size={13} className={`transition-transform ${on ? (sort.dir > 0 ? 'rotate-180' : '') : 'opacity-0'}`} />
                      </button>
                    ) : c.label}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((r, j) => {
              const active = isActive?.(r)
              return (
                <tr key={rowKey ? rowKey(r) : j}
                  onClick={onRow ? () => onRow(r) : undefined}
                  tabIndex={onRow ? 0 : undefined}
                  onKeyDown={onRow ? (e) => e.key === 'Enter' && onRow(r) : undefined}
                  className={`border-t border-line ${onRow ? 'cursor-pointer' : ''} ${active ? 'bg-cobalt-soft' : onRow ? 'hover:bg-sunken' : ''}`}>
                  {cols.map((c) => {
                    const v = r[c.key]
                    return (
                      <td key={c.key} className={`px-3 py-2 ${c.left ? 'text-left' : 'text-right tabular-nums'} ${c.wrap ? '' : 'whitespace-nowrap'}`}>
                        {c.fmt ? c.fmt(v, r) : v}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/** A status chip: colour dot + words, never colour alone. tone: crit | warn | ok | neutral */
export function StatusChip({ tone = 'neutral', children }) {
  const color = { crit: 'var(--c-crit)', warn: 'var(--c-warn)', ok: 'var(--c-ok)', neutral: 'var(--c-neutral)' }[tone]
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-sunken px-2.5 py-0.5 text-[13px] font-medium text-ink">
      <span aria-hidden="true" className="inline-block h-2 w-2 shrink-0 rounded-full" style={{ background: color }} />{children}
    </span>
  )
}
