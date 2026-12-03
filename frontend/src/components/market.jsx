// Views over the analytics warehouse (analytics/site/export.py writes src/data/*.json).
import { useMemo } from 'react'
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, fmt, pct } from '../api.js'
import { AXIS, ChartFrame, DataTable, DemoBadge, Section, SourceLine, Status, Tip, useApi } from './ui.jsx'
import { useT } from '../i18n/index.jsx'

const load = {
  corridor: () => import('../data/corridor.json').then((m) => m.default),
  supply: () => import('../data/supply.json').then((m) => m.default),
  inflation: () => import('../data/inflation.json').then((m) => m.default),
  world: () => import('../data/world.json').then((m) => m.default),
  weekly: () => import('../data/weekly.json').then((m) => m.default),
}
export const useData = (name) => useApi(load[name], [name])

export function useName(names) {
  const { lang, pn } = useT()
  return (pid) => {
    const v = names?.[pid]
    if (!v) return pid
    if (lang !== 'uz') return v.ru
    // some rows carry the Russian name in `uz`: take the Uzbek one from the product list
    return v.uz && v.uz !== v.ru ? v.uz : pn(v.ru)
  }
}

/** J7: regional price corridor. */
export function Corridor({ pid }) {
  const { t } = useT()
  const st = useData('corridor')
  const has = st.data?.series?.[pid]?.length
  if (!st.loading && !st.error && !has) return null
  return (
    <Status state={st}>
      {(d) => {
        const rows = d.series[pid].map(([period, avg, min, max, a, b, n]) => ({ period, avg, band: [min, max], min, max, n, minR: d.regions[a], maxR: d.regions[b] }))
        const hi = rows.reduce((x, r) => (r.max > x.max ? r : x))
        const lo = rows.reduce((x, r) => (r.min < x.min ? r : x))
        const change = (rows.at(-1).avg / rows[0].avg - 1) * 100
        return (
          <ChartFrame className="mt-6" height={400}
            title={t('Коридор цены по регионам')}
            subtitle={t('Линия: средняя цена регионов (в месяце не менее 12 из 14). Полоса: от самой низкой до самой высокой.')}
            views={[
              { id: 'line', label: 'Линия', icon: 'line', render: () => (
                <>
                  <dl className="mb-4 grid gap-4 sm:grid-cols-3">
                    <div><dt className="text-[13px] text-muted">{t('Самая высокая цена')}</dt><dd className="text-lg font-semibold">{fmt(hi.max)}</dd><dd className="text-[13px] text-muted">{t(hi.maxR)}, {hi.period}</dd></div>
                    <div><dt className="text-[13px] text-muted">{t('Самая низкая цена')}</dt><dd className="text-lg font-semibold">{fmt(lo.min)}</dd><dd className="text-[13px] text-muted">{t(lo.minR)}, {lo.period}</dd></div>
                    <div><dt className="text-[13px] text-muted">{t('Изменение средней цены')}</dt><dd className="text-lg font-semibold">{pct(change)}</dd><dd className="text-[13px] text-muted">{rows[0].period} – {rows.at(-1).period}</dd></div>
                  </dl>
                  <div className="h-72">
                    <ResponsiveContainer>
                      <ComposedChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                        <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                        <XAxis dataKey="period" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={40} />
                        <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
                        <Tooltip content={<Tip render={(r) => (
                          <>
                            <p className="font-medium">{r.period}</p>
                            <p>{t('Максимум')}: {fmt(r.max)}, {t(r.maxR)}</p>
                            <p>{t('Средняя')}: {fmt(r.avg)} ({r.n} / 14)</p>
                            <p>{t('Минимум')}: {fmt(r.min)}, {t(r.minR)}</p>
                          </>
                        )} />} />
                        <Area isAnimationActive={false} dataKey="band" stroke="none" fill="var(--c-band)" fillOpacity={0.16} />
                        <Line isAnimationActive={false} dataKey="avg" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                </>
              ) },
              { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                <DataTable columns={[['period', t('Месяц')], ['min', t('Минимум'), (v, r) => `${fmt(v)} · ${t(r.minR)}`], ['avg', t('Средняя'), (v) => fmt(v)], ['max', t('Максимум'), (v, r) => `${fmt(v)} · ${t(r.maxR)}`]]}
                  rows={[...rows].reverse()} />
              ) },
            ]}
            footer={<><SourceLine source="SIAT" period={rows.at(-1).period} /><Stores pid={pid} /></>}
          />
        )
      }}
    </Status>
  )
}

/** J8: production and price of one product, on two charts (two units, two axes). */
export function Supply({ pid }) {
  const { t } = useT()
  const st = useData('supply')
  return (
    <Section title={t('Производство и цена')} className="mt-6">
      <Status state={st} empty={(d) => !d.series[pid]?.length}>
        {(d) => {
          const all = d.series[pid]
          const brk = all.findLast((r) => r.output_break)?.year
          const rows = brk ? all.filter((r) => r.year >= brk) : all
          return (
            <>
              <div className="grid gap-6 md:grid-cols-2">
                <div>
                  <h3 className="mb-2 text-[15px] font-semibold">{t(d.label[pid])}, {t(d.unit[pid])}</h3>
                  <div className="h-56">
                    <ResponsiveContainer>
                      <BarChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                        <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                        <XAxis dataKey="year" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} />
                        <YAxis tick={AXIS} tickLine={false} axisLine={false} width={56} tickFormatter={(v) => fmt(v)} />
                        <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.year}</p><p>{fmt(r.output, 1)} ({pct(r.output_chg)})</p></>} />} />
                        <Bar isAnimationActive={false} dataKey="output" fill="var(--c-s3)" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
                <div>
                  <h3 className="mb-2 text-[15px] font-semibold">{t('Средняя цена за год, сум')}</h3>
                  <div className="h-56">
                    <ResponsiveContainer>
                      <LineChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                        <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                        <XAxis dataKey="year" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} />
                        <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={(v) => fmt(v)} />
                        <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.year}</p><p>{fmt(r.price)}</p></>} />} />
                        <Line isAnimationActive={false} dataKey="price" stroke="var(--c-s1)" strokeWidth={2} dot={{ r: 4 }} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
              {brk && <p className="mt-2 text-sm text-muted">{t('С {y} в ряду SIAT сменилась единица или определение: показаны годы после этого.', { y: brk })}</p>}
              <p className="mt-2 max-w-[75ch] text-sm text-muted">{t('Объём продаж SIAT не публикует: показано производство. Импорт, экспорт и запасы не учтены.')}</p>
              <SourceLine source="SIAT" period={rows.at(-1).year} frequency="ежегодно" />
            </>
          )
        }}
      </Status>
    </Section>
  )
}

export function WeekChart({ d, pid }) {
  const { t } = useT()
  const rows = useMemo(() => d.weeks.map((week, i) => {
    const [p, lo, hi] = d.series[pid]?.[i] ?? []
    return { week, p, lo, hi, band: lo == null ? null : [lo, hi] }
  }), [d, pid])
  return (
    <div className="h-72">
      <ResponsiveContainer>
        <ComposedChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
          <CartesianGrid stroke="var(--c-grid)" vertical={false} />
          <XAxis dataKey="week" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={50} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
          <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.week}</p><p>{t('Республика')}: {fmt(r.p)}</p><p>{t('Регионы')}: {fmt(r.lo)} – {fmt(r.hi)}</p></>} />} />
          <Area isAnimationActive={false} dataKey="band" stroke="none" fill="var(--c-s3)" fillOpacity={0.18} />
          <Line isAnimationActive={false} dataKey="p" stroke="var(--c-s3)" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

/** J7: spread between shops. The shop data are synthetic, so this sits apart and is labelled. */
function Stores({ pid }) {
  const { t } = useT()
  const st = useApi(() => get('/market/corridor', { product_id: pid }), [pid])
  const d = st.data?.product_id === pid ? st.data.stores : null
  if (st.loading || !d?.series?.length) return null
  const n = Math.max(...d.series.map((r) => r.n_stores || 0))
  const rows = d.series.map((r) => ({ date: r.date, avg: r.avg, band: [r.min, r.max], min: r.min, max: r.max, minS: r.min_store, maxS: r.max_store }))
  return (
    <div className="mt-6">
      <div className="mb-2 flex flex-wrap items-center gap-3"><h3 className="text-[15px] font-semibold">{t('Магазины: разброс цен по дням')}</h3>{d.is_demo && <DemoBadge />}</div>
      <div className="h-56">
        <ResponsiveContainer>
          <ComposedChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
            <CartesianGrid stroke="var(--c-grid)" vertical={false} />
            <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={50} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} width={72} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
            <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.date}</p><p>{t('Максимум')}: {fmt(r.max)}, {r.maxS}</p><p>{t('Средняя')}: {fmt(r.avg)}</p><p>{t('Минимум')}: {fmt(r.min)}, {r.minS}</p></>} />} />
            <Area isAnimationActive={false} dataKey="band" stroke="none" fill="var(--c-warn)" fillOpacity={0.18} />
            <Line isAnimationActive={false} dataKey="avg" stroke="var(--c-warn-ink)" strokeWidth={2} dot={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-2 text-sm text-muted">{d.is_demo ? t('Синтетические цены {n} магазинов, ежедневно. Не смешивать с месячными ценами SIAT выше.', { n }) : t('Цены {n} магазинов, ежедневно. Не смешивать с месячными ценами SIAT выше.', { n })}</p>
    </div>
  )
}

/** API sentences that carry numbers cannot be dictionary keys: translate them by pattern, fall back to t(). */
const API_PATTERNS = [
  [/^В Узбекистане рост на ([\d.,]+) п\.п\. (слабее|сильнее), чем у соседей \(в долларах\)$/,
    (m) => `O'zbekistonda o'sish qo'shnilarnikidan ${m[1]} f.p. ${m[2] === 'слабее' ? 'sekinroq' : 'tezroq'} (dollarda)`],
  [/^Предупреждение занимает ([\d.,]+)% рекламы \(требуется не менее ([\d.,]+)%\); оценка по доле текста$/,
    (m) => `Ogohlantirish reklamaning ${m[1]}% ini egallaydi (kamida ${m[2]}% talab qilinadi); matn ulushi bo'yicha baho`],
  [/^Предупреждение найдено: (.+)$/, (m) => `Ogohlantirish topildi: ${m[1]}`],
]
export function useApiText() {
  const { t, lang } = useT()
  return (s) => {
    if (lang !== 'uz' || !s) return t(s)
    for (const [re, f] of API_PATTERNS) {
      const m = s.match(re)
      if (m) return f(m)
    }
    return t(s)
  }
}
