// Views over the analytics warehouse (analytics/site/export.py writes src/data/*.json).
import { useMemo } from 'react'
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { fmt, pct } from '../api.js'
import { AXIS, Section, SourceLine, Status, Tip, useApi } from './ui.jsx'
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
  const { lang } = useT()
  return (pid) => (names?.[pid] ? (lang === 'uz' ? names[pid].uz : names[pid].ru) : pid)
}

/** J7: regional price corridor. */
export function Corridor({ pid }) {
  const { t } = useT()
  const st = useData('corridor')
  return (
    <Section title={t('Коридор цены по регионам')} className="mt-10">
      <Status state={st} empty={(d) => !d.series[pid]?.length}>
        {(d) => {
          const rows = d.series[pid].map(([period, avg, min, max, a, b, n]) => ({ period, avg, band: [min, max], min, max, n, minR: d.regions[a], maxR: d.regions[b] }))
          const hi = rows.reduce((x, r) => (r.max > x.max ? r : x))
          const lo = rows.reduce((x, r) => (r.min < x.min ? r : x))
          const change = (rows.at(-1).avg / rows[0].avg - 1) * 100
          return (
            <>
              <dl className="mb-4 grid gap-4 sm:grid-cols-3">
                <div><dt className="text-sm text-muted">{t('Самая высокая цена')}</dt><dd className="text-lg font-semibold">{fmt(hi.max)}</dd><dd className="text-sm text-muted">{t(hi.maxR)}, {hi.period}</dd></div>
                <div><dt className="text-sm text-muted">{t('Самая низкая цена')}</dt><dd className="text-lg font-semibold">{fmt(lo.min)}</dd><dd className="text-sm text-muted">{t(lo.minR)}, {lo.period}</dd></div>
                <div><dt className="text-sm text-muted">{t('Изменение средней цены')}</dt><dd className="text-lg font-semibold">{pct(change)}</dd><dd className="text-sm text-muted">{rows[0].period} – {rows.at(-1).period}</dd></div>
              </dl>
              <div className="h-72">
                <ResponsiveContainer>
                  <ComposedChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                    <CartesianGrid stroke="#DCE2E9" vertical={false} />
                    <XAxis dataKey="period" tick={AXIS} minTickGap={40} />
                    <YAxis tick={AXIS} width={64} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
                    <Tooltip content={<Tip render={(r) => (
                      <>
                        <p className="font-medium">{r.period}</p>
                        <p>{t('Максимум')}: {fmt(r.max)}, {t(r.maxR)}</p>
                        <p>{t('Средняя')}: {fmt(r.avg)} ({r.n} / 14)</p>
                        <p>{t('Минимум')}: {fmt(r.min)}, {t(r.minR)}</p>
                      </>
                    )} />} />
                    <Area isAnimationActive={false} dataKey="band" stroke="none" fill="#1F4E8C" fillOpacity={0.15} />
                    <Line isAnimationActive={false} dataKey="avg" stroke="#1F4E8C" strokeWidth={2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-sm text-muted">{t('Линия: средняя цена регионов (в месяце не менее 12 из 14). Полоса: от самой низкой до самой высокой.')}</p>
              <SourceLine source="SIAT" period={rows.at(-1).period} />
            </>
          )
        }}
      </Status>
    </Section>
  )
}

/** J8: production and price of one product, on two charts (two units, two axes). */
export function Supply({ pid }) {
  const { t } = useT()
  const st = useData('supply')
  return (
    <Section title={t('Производство и цена')} className="mt-10">
      <Status state={st} empty={(d) => !d.series[pid]?.length}>
        {(d) => {
          const all = d.series[pid]
          const brk = all.findLast((r) => r.output_break)?.year
          const rows = brk ? all.filter((r) => r.year >= brk) : all
          return (
            <>
              <div className="grid gap-6 md:grid-cols-2">
                <div>
                  <h3 className="mb-2 text-sm font-medium">{t(d.label[pid])}, {t(d.unit[pid])}</h3>
                  <div className="h-56">
                    <ResponsiveContainer>
                      <BarChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                        <CartesianGrid stroke="#DCE2E9" vertical={false} />
                        <XAxis dataKey="year" tick={AXIS} />
                        <YAxis tick={AXIS} width={56} tickFormatter={(v) => fmt(v)} />
                        <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.year}</p><p>{fmt(r.output, 1)} ({pct(r.output_chg)})</p></>} />} />
                        <Bar isAnimationActive={false} dataKey="output" fill="#2A8C82" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
                <div>
                  <h3 className="mb-2 text-sm font-medium">{t('Средняя цена за год, сум')}</h3>
                  <div className="h-56">
                    <ResponsiveContainer>
                      <LineChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                        <CartesianGrid stroke="#DCE2E9" vertical={false} />
                        <XAxis dataKey="year" tick={AXIS} />
                        <YAxis tick={AXIS} width={64} tickFormatter={(v) => fmt(v)} />
                        <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.year}</p><p>{fmt(r.price)}</p></>} />} />
                        <Line isAnimationActive={false} dataKey="price" stroke="#1F4E8C" strokeWidth={2} dot={{ r: 4 }} />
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
          <CartesianGrid stroke="#DCE2E9" vertical={false} />
          <XAxis dataKey="week" tick={AXIS} minTickGap={50} />
          <YAxis tick={AXIS} width={64} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
          <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.week}</p><p>{t('Республика')}: {fmt(r.p)}</p><p>{t('Регионы')}: {fmt(r.lo)} – {fmt(r.hi)}</p></>} />} />
          <Area isAnimationActive={false} dataKey="band" stroke="none" fill="#2A8C82" fillOpacity={0.18} />
          <Line isAnimationActive={false} dataKey="p" stroke="#2A8C82" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}
