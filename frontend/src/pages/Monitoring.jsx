import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { PageHead, Section, Select, SourceLine, Status, useApi } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'

const COLORS = ['var(--c-ink)', 'var(--c-s1)', 'var(--c-s3)', 'var(--c-warn)', 'var(--c-crit)']
const MAX = 5
const TASHKENT = 'г. Ташкент'

function monthsAgo(n) {
  const d = new Date()
  d.setMonth(d.getMonth() - n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`
}

/** Price of one product in 3-5 chosen regions over 24 months. */
function RegionTrend({ pid, unit, rows, allRegions }) {
  const { t } = useT()
  const [picked, setPicked] = useState([])
  // defaults per product: the country, the capital and the most expensive region
  useEffect(() => {
    const top = rows.find((r) => r.region !== NATIONAL && r.region !== TASHKENT)?.region
    setPicked([NATIONAL, TASHKENT, top].filter(Boolean))
  }, [pid, rows])

  const key = picked.join('|')
  const series = useApi(
    () => Promise.all(picked.map((region) => get('/prices', { product_id: pid, region, date_from: monthsAgo(24) }))),
    [pid, key],
  )
  const data = useMemo(() => {
    if (!series.data) return []
    const byPeriod = new Map()
    series.data.forEach((s, i) =>
      s.series.forEach((pt) => byPeriod.set(pt.period, { ...byPeriod.get(pt.period), period: pt.period, [picked[i]]: pt.price })),
    )
    return [...byPeriod.values()].sort((a, b) => a.period.localeCompare(b.period))
  }, [series.data, picked])

  const toggle = (region) =>
    setPicked((p) => (p.includes(region) ? p.filter((r) => r !== region) : p.length < MAX ? [...p, region] : p))

  return (
    <Section title={t('Динамика за 24 месяца')} note={t('выберите от 1 до {n} регионов', { n: MAX })} className="mb-10">
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label={t('Регионы на графике')}>
        {allRegions.map((r) => {
          const i = picked.indexOf(r)
          const on = i >= 0
          const full = !on && picked.length >= MAX
          return (
            <button
              key={r}
              type="button"
              aria-pressed={on}
              disabled={full}
              onClick={() => toggle(r)}
              className={`flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm disabled:opacity-40 ${
                on ? 'border-ink bg-surface font-medium text-ink' : 'border-line text-muted hover:border-muted'
              }`}
            >
              {on && <span aria-hidden="true" className="size-2.5 rounded-full" style={{ background: COLORS[i] }} />}
              {t(r)}
            </button>
          )
        })}
      </div>
      {!picked.length ? (
        <p className="py-8 text-muted">{t('Выберите хотя бы один регион, чтобы увидеть график.')}</p>
      ) : (
        <Status state={series} empty={() => !data.length}>
          {() => (
            <>
              <div className="h-72">
                <ResponsiveContainer>
                  <LineChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
                    <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                    <XAxis dataKey="period" tick={{ fontSize: 12, fill: 'var(--c-muted)' }} minTickGap={40} />
                    <YAxis tick={{ fontSize: 12, fill: 'var(--c-muted)' }} width={64} domain={['auto', 'auto']} tickFormatter={(v) => fmt(v)} />
                    <Tooltip formatter={(v, n) => [`${fmt(v)} ${t('сум')}`, t(n)]} />
                    {picked.map((r, i) => (
                      <Line key={r} isAnimationActive={false} dataKey={r} stroke={COLORS[i]} strokeWidth={2} dot={false} connectNulls />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <SourceLine source="SIAT, дехканские рынки" period={data.at(-1)?.period} unit={unit} />
            </>
          )}
        </Status>
      )}
    </Section>
  )
}

export default function Monitoring() {
  const { t, pn } = useT()
  const products = useApi(() => get('/products'), [])
  const [pid, setPid] = useState('siat-017')
  const cmp = useApi(() => get('/regions/compare', { product_id: pid }), [pid])
  const unit = products.data?.find((p) => p.product_id === pid)?.unit_label

  return (
    <>
      <PageHead title={t('Цены по регионам')}>
        {products.data && (
          <Select
            label={t('Товар')}
            value={pid}
            onChange={setPid}
            options={products.data.map((p) => ({ value: p.product_id, label: pn(p.name_ru) }))}
          />
        )}
      </PageHead>
      <Status state={cmp} empty={(d) => !d.regions.length}>
        {(d) => (
          <>
            <p className="mb-4 text-muted">
              {pn(d.name)}, {d.period}. {t('Средняя по республике')}: <b className="text-ink">{fmt(d.national_price)} {t(unit)}</b>
            </p>
            <RegionTrend pid={pid} unit={unit} rows={d.regions} allRegions={[NATIONAL, ...d.regions.map((r) => r.region).filter((r) => r !== NATIONAL)]} />
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[15px]">
                <thead className="border-b border-line text-sm text-muted">
                  <tr>
                    <th className="py-2 font-medium">{t('Регион')}</th>
                    <th className="py-2 text-right font-medium">{t('Цена')}, {t(unit)}</th>
                    <th className="py-2 text-right font-medium">{t('К средней по стране')}</th>
                    <th className="py-2 text-right font-medium">{t('За год')}</th>
                    <th className="py-2"></th>
                  </tr>
                </thead>
                <tbody>
                  {d.regions.map((r) => (
                    <tr key={r.region} className="border-b border-line/70">
                      <td className="py-2.5">{t(r.region)}</td>
                      <td className="py-2.5 text-right font-medium">{fmt(r.price)}</td>
                      <td className={`py-2.5 text-right ${r.vs_national_pct > 10 ? 'font-semibold text-pomegranate' : ''}`}>
                        {pct(r.vs_national_pct)}
                      </td>
                      <td className="py-2.5 text-right">{pct(r.yoy_pct)}</td>
                      <td className="py-2.5 text-right">
                        <Link
                          className="text-sm text-cobalt underline underline-offset-4"
                          to={`/product?pid=${pid}&region=${encodeURIComponent(r.region)}`}
                        >
                          {t('Почему такая цена')}
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <SourceLine source="SIAT, дехканские рынки" period={d.period} unit={unit} />
          </>
        )}
      </Status>
    </>
  )
}
