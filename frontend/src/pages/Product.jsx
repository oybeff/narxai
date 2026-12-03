import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQueryState } from '../url.js'
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { AXIS, ChartFrame, DataTable, Explain, PageHead, Section, Select, SourceLine, Status, useApi } from '../components/ui.jsx'
import { Corridor, Supply } from '../components/market.jsx'
import { useT } from '../i18n/index.jsx'

const FACTOR_COLOR = {
  trend: 'var(--c-s1)',
  usd: 'var(--q4)',
  market: 'var(--c-s3)',
  season: 'color-mix(in srgb, var(--c-s3) 55%, var(--c-surface))',
  unexplained: 'var(--c-warn)',
}

/** The signature element: where the price change came from, factor by factor. */
function Waterfall({ dec, info }) {
  const { t } = useT()
  let acc = 0
  const rows = dec.contributions.map((c) => {
    const start = acc
    acc += c.pp
    return { ...c, start, end: acc }
  })
  const lo = Math.min(0, ...rows.map((r) => Math.min(r.start, r.end)))
  const hi = Math.max(0, ...rows.map((r) => Math.max(r.start, r.end)))
  const span = hi - lo || 1
  const x = (v) => ((v - lo) / span) * 100
  const why = Object.fromEntries((info || []).map((f) => [f.factor, f]))

  return (
    <div>
      <p className="mb-5 text-[17px] leading-relaxed">
        {t('С {a} по {b} цена изменилась на', { a: dec.from, b: dec.to })}{' '}
        <b className="text-2xl font-semibold">{pct(dec.total_change_pct)}</b>.{' '}
        {t('{n}% движения объясняют курс, общая инфляция, сезон и тренд.', { n: Math.round(dec.explained_share * 100) })}
      </p>
      <div className="space-y-3">
        {rows.map((r) => (
          <details key={r.factor} className="group">
            <summary className="grid cursor-pointer list-none grid-cols-[minmax(96px,1fr)_minmax(70px,1fr)_84px] items-center gap-2 sm:grid-cols-[minmax(150px,220px)_1fr_96px] sm:gap-3">
              <span className="text-sm underline sm:text-[15px] decoration-line decoration-dotted underline-offset-4 group-open:decoration-cobalt">
                {t(r.label)}
              </span>
              <span className="relative h-7 rounded-sm bg-sunken">
                <span className="absolute top-0 bottom-0 w-px bg-muted/50" style={{ left: `${x(0)}%` }} />
                <span
                  className="absolute top-1 bottom-1 rounded-sm"
                  style={{
                    left: `${x(Math.min(r.start, r.end))}%`,
                    width: `${Math.max(0.6, Math.abs(x(r.end) - x(r.start)))}%`,
                    background: FACTOR_COLOR[r.factor],
                    opacity: r.factor === 'unexplained' && r.pp < 0 ? 0.45 : 1,
                  }}
                />
              </span>
              <span className={`whitespace-nowrap text-right font-semibold ${r.factor === 'unexplained' && r.pp > 2 ? 'text-warn-ink' : ''}`}>
                {r.pp > 0 ? '+' : ''}
                {fmt(r.pp, 1)} {t('п.п.')}
              </span>
            </summary>
            {why[r.factor] && (
              <div className="mt-2 mb-1 ml-0 max-w-[72ch] text-sm leading-relaxed text-ink/80 sm:ml-[232px]">
                <p>{t(why[r.factor].why)}</p>
                <p className="mt-1 text-muted">{t(why[r.factor].how_to_read)}</p>
              </div>
            )}
          </details>
        ))}
      </div>
      <p className="mt-4 text-xs text-muted">{t('Нажмите на фактор, чтобы увидеть, зачем он в модели и как его читать.')}</p>
    </div>
  )
}

function ForecastChart({ fc, scenario }) {
  const { t } = useT()
  const data = useMemo(() => {
    const rows = fc.history.map((h) => ({ period: h.period, price: h.price }))
    const last = rows[rows.length - 1]
    if (last) Object.assign(last, { p50: last.price, band: [last.price, last.price] })
    for (const f of fc.forecast) rows.push({ period: f.period.slice(0, 7), p50: f.p50, band: [f.p10, f.p90] })
    for (const s of fc.scenarios[scenario] || []) rows.push({ period: s.period.slice(0, 7), sc: s.p50, scband: [s.p10, s.p90] })
    const lastModel = rows.findLast((r) => r.p50 !== undefined && r.price === undefined)
    if (lastModel) Object.assign(lastModel, { sc: lastModel.p50, scband: lastModel.band })
    // numeric x (index) keeps lines and range areas on one scale
    return rows.map((r, i) => ({ ...r, i }))
  }, [fc, scenario])
  const lastHist = fc.history.length - 1
  const label = (i) => data[Math.round(i)]?.period ?? ''
  return (
    <div className="h-72">
      <ResponsiveContainer>
        <ComposedChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
          <CartesianGrid stroke="var(--c-grid)" vertical={false} />
          <XAxis dataKey="i" type="number" domain={[0, data.length - 1]} tickFormatter={label}
            tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={40} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
          <Tooltip
            labelFormatter={label}
            formatter={(v, n) => [Array.isArray(v) ? `${fmt(v[0])} – ${fmt(v[1])}` : fmt(v), {
              price: t('Факт'), p50: t('Прогноз модели'), band: t('Интервал 80%'), sc: t('Сценарий'), scband: t('Диапазон сценария'),
            }[n] || n]}
          />
          <Area isAnimationActive={false} dataKey="scband" stroke="none" fill="var(--c-warn)" fillOpacity={0.14} />
          <Area isAnimationActive={false} dataKey="band" stroke="none" fill="var(--c-band)" fillOpacity={0.16} />
          <Line isAnimationActive={false} dataKey="price" stroke="var(--c-ink)" strokeWidth={2} dot={false} />
          <Line isAnimationActive={false} dataKey="p50" stroke="var(--c-s1)" strokeWidth={2} strokeDasharray="5 3" dot={false} />
          <Line isAnimationActive={false} dataKey="sc" stroke="var(--c-warn-ink)" strokeWidth={2} strokeDasharray="2 3" dot={false} />
          {lastHist >= 0 && <ReferenceLine x={lastHist} stroke="var(--c-muted)" strokeDasharray="3 3" />}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function Product() {
  const { t, pn } = useT()
  const [params, setParams] = useSearchParams()
  const pid = params.get('pid') || 'siat-0036'
  const region = params.get('region') || NATIONAL
  const [months, setMonths] = useQueryState('months', '12')
  const [scenario, setScenario] = useQueryState('scenario', 'base')
  const set = (k, v) => setParams((p) => { p.set(k, v); return p })

  const products = useApi(() => get('/products'), [])
  const regions = useApi(() => get('/regions'), [])
  const factors = useApi(() => get('/factors', { product_id: pid, region, months }), [pid, region, months])
  const fc = useApi(() => get('/forecast', { product_id: pid, region }), [pid, region])
  const info = useApi(() => get('/factors/info'), [])

  return (
    <>
      <PageHead title={pn(products.data?.find((p) => p.product_id === pid)?.name_ru) || t('Карточка товара')}
        lead={t('Откуда взялось изменение цены, что будет дальше и как цена расходится по регионам.')}>
        {products.data && (
          <Select label={t('Товар')} value={pid} onChange={(v) => set('pid', v)}
            options={products.data.map((p) => ({ value: p.product_id, label: pn(p.name_ru) }))} />
        )}
        {regions.data && (
          <Select label={t('Регион')} value={region} onChange={(v) => set('region', v)}
            options={regions.data.map((r) => ({ value: r.region, label: t(r.region) }))} />
        )}
        <Select label={t('Период разбора')} value={months} onChange={setMonths}
          options={[['6', '6 месяцев'], ['12', '12 месяцев'], ['24', '24 месяца'], ['36', '36 месяцев']].map(([value, label]) => ({ value, label: t(label) }))} />
      </PageHead>

      <Section title={t('Почему изменилась цена')}>
        <Status state={factors} empty={(d) => d.status !== 'ok' || !d.decomposition}>
          {(d) => (
            <>
              <Waterfall dec={d.decomposition} info={info.data?.factors} />
              <p className="mt-4 text-xs text-muted">
                {t('Модель')}: {t(d.model)}. {t('Качество вне выборки (R², все товары региона)')}: {fmt(d.model_quality.oos_r2_region_all_products, 2)}.{' '}
                {t('Эластичность к курсу')}: {fmt(d.elasticities.usd, 2)}, {t('к общей инфляции')}: {fmt(d.elasticities.market, 2)}.
              </p>
              <Explain kind="decomposition" facts={{ name: d.name, region: d.region, ...d.decomposition }} />
            </>
          )}
        </Status>
      </Section>

      <Status state={fc} empty={(d) => d.status !== 'ok'}>
        {(d) => {
          const h1 = d.metrics?.horizons?.['1']
          const h12 = d.metrics?.horizons?.['12']
          const table = [
            ...d.history.slice(-12).map((h) => ({ period: h.period, kind: t('Факт'), p50: h.price })),
            ...d.forecast.map((f) => ({ period: f.period.slice(0, 7), kind: t('Прогноз модели'), p50: f.p50, lo: f.p10, hi: f.p90 })),
            ...(d.scenarios[scenario] || []).map((x) => ({ period: x.period.slice(0, 7), kind: t('Сценарий'), p50: x.p50, lo: x.p10, hi: x.p90 })),
          ]
          return (
            <ChartFrame className="mt-6"
              title={t('Прогноз и сценарии до 2029 года')}
              subtitle={t('Сплошная линия: факт. Пунктир: прогноз модели на 12 месяцев с интервалом 80%. Дальше: сценарий.')}
              controls={<Select label={t('Сценарий после 12 месяцев')} value={scenario} onChange={setScenario}
                options={Object.entries(d.scenario_labels).map(([value, label]) => ({ value, label: t(label) }))} />}
              views={[
                { id: 'line', label: 'Линия', icon: 'line', render: () => <ForecastChart fc={d} scenario={scenario} /> },
                { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                  <DataTable columns={[['period', t('Месяц')], ['kind', t('Ряд')], ['p50', t('Цена, сум'), (v) => fmt(v)],
                    ['lo', t('Интервал 80%'), (v, r) => (r.lo == null ? '—' : `${fmt(r.lo)} – ${fmt(r.hi)}`)]]} rows={table} />
                ) },
              ]}
              footer={<>
                <SourceLine source="SIAT + курс ЦБ" period={d.history.at(-1)?.period} unit={d.unit_label} />
                <p className="mt-1 max-w-[80ch] text-xs leading-relaxed text-muted">{t(d.note)}</p>
                {h1 && (
                  <p className="mt-1 text-xs text-muted">
                    {t('Проверка на истории: ошибка на месяц вперёд {a}% ({m}; простое «как в прошлом месяце» — {b}%). На год вперёд — {c}% ({y}).', {
                      a: fmt(h1[h1.best].WAPE * 100, 1), m: h1.best, b: fmt(h1.naive.WAPE * 100, 1),
                      c: fmt(h12?.[h12?.best]?.WAPE * 100, 1), y: h12?.best,
                    })}
                  </p>
                )}
              </>}
            />
          )
        }}
      </Status>

      <Corridor pid={pid} />
      <Supply pid={pid} />
    </>
  )
}
