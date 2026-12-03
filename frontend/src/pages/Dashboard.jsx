import { useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { ChartFrame, DataTable, DemoBadge, PageHead, Section, Select, SourceLine, StatStrip, Status, useApi } from '../components/ui.jsx'
import { AXIS } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'
import UzMap from '../components/UzMap.jsx'

const PART_LABELS = [
  ['c_local', 'Рост сильнее, чем в других регионах'],
  ['c_move', 'Необычно быстрый рост за 4 недели'],
  ['c_gap', 'Наценка к другим регионам выше обычной'],
  ['c_persist', 'Несколько повышений подряд'],
]

const level = (score, threshold) => (score >= threshold ? 2 : score >= threshold - 20 ? 1 : 0)
const LEVEL = [
  ['Норма', 'var(--c-neutral)'],
  ['Наблюдать', 'var(--c-warn)'],
  ['Проверить первым', 'var(--c-crit)'],
]

function BandTip({ active, payload, t }) {
  if (!active || !payload?.length) return null
  const r = payload[0].payload
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-sm">
      <p className="font-medium">{r.date}</p>
      <p>{t('Максимум')}: {fmt(r.max)}, {t(r.max_region)}</p>
      <p>{t('Медиана')}: {fmt(r.median)}</p>
      <p>{t('Минимум')}: {fmt(r.min)}, {t(r.min_region)}</p>
    </div>
  )
}

function Evidence({ row, threshold }) {
  const { t, pn } = useT()
  const history = useApi(() => get('/priceguard/history', { region: row.region, product_id: row.canonical_product_id }),
    [row.region, row.canonical_product_id])
  const [name, color] = LEVEL[level(row.risk_score, threshold)]
  return (
    <div className="rounded-lg bg-sunken p-4 md:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-lg font-semibold">{pn(row.product_name)}, {t(row.region)}</h3>
        <p className="text-sm font-medium">
          <span className="mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: color }} />
          {t(name)}, {t('балл')} {fmt(row.risk_score)}
        </p>
      </div>
      <p className="mt-2 max-w-[75ch] text-sm leading-relaxed">
        {t('На {d} цена {p} сум. За неделю {w}, за 4 недели {m}. К медиане регионов {g}.', {
          d: row.date, p: fmt(row.current_price), w: pct(row.change_week_pct), m: pct(row.change_4w_pct), g: pct(row.gap_to_median_pct),
        })}
      </p>
      <div className="mt-4 grid gap-6 lg:grid-cols-[1fr_280px]">
        <Status state={history}>
          {(h) => (
            <div>
              <div className="h-52">
                <ResponsiveContainer>
                  <LineChart data={h.rows} margin={{ left: 4, right: 8, top: 4 }}>
                    <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                    <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={48} />
                    <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52} domain={['auto', 'auto']} />
                    <Tooltip formatter={(v, n) => [fmt(v), n]} />
                    <Line isAnimationActive={false} name={t(row.region)} dataKey="current_price" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
                    <Line isAnimationActive={false} name={t('Медиана регионов')} dataKey="median_regions" stroke="var(--c-neutral)" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-1 text-xs text-muted">
                <span className="mr-1 inline-block h-0.5 w-4 bg-cobalt align-middle" />{t(row.region)}
                <span className="ml-4 mr-1 inline-block h-0.5 w-4 bg-[var(--c-neutral)] align-middle" />{t('Медиана регионов')}
              </p>
              <p className="mt-1 text-xs text-muted">{t(h.source)}</p>
            </div>
          )}
        </Status>
        <div>
          <p className="mb-2 text-sm font-medium">{t('Из чего складывается балл')}</p>
          <ul className="space-y-3">
            {PART_LABELS.map(([key, label]) => (
              <li key={key} className="text-sm">
                <div className="flex justify-between gap-3"><span>{t(label)}</span><span className="tabular-nums">{fmt(row[key] * 25)}</span></div>
                <div className="mt-1 h-1.5 rounded-full bg-line"><div className="h-1.5 rounded-full bg-cobalt" style={{ width: `${row[key] * 100}%` }} /></div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}

export default function Dashboard() {
  const { t, pn } = useT()
  const [productId, setProductId] = useState('siat-0036')
  const [region, setRegion] = useState(NATIONAL)
  const [threshold, setThreshold] = useState(60)
  const [picked, setPicked] = useState(null)
  const [usd, setUsd] = useState(5)

  const meta = useApi(() => get('/priceguard/meta'), [])
  const data = useApi(() => get('/priceguard/overview', { product_id: productId, region, threshold }), [productId, region, threshold])
  const queue = useApi(() => get('/priceguard/queue', { region, threshold }), [region, threshold])
  const pass = useApi(() => get('/priceguard/passthrough'), [])
  const demo = useApi(() => get('/priceguard/demo'), [])

  const rows = queue.data?.rows ?? []
  const open = rows.find((r) => `${r.region}|${r.canonical_product_id}` === picked) ?? rows[0]
  const product = meta.data?.products.find((p) => p.canonical_product_id === productId)

  return (
    <>
      <PageHead title={t('Панель инспектора')} lead={t('Где цены ведут себя необычно и с чего начать проверку. Балл — повод проверить, не вывод о нарушении.')}>
        {meta.data && (
          <>
            <Select label={t('Товар')} value={productId} onChange={setProductId}
              options={meta.data.products.map((p) => ({ value: p.canonical_product_id, label: pn(p.product_name) }))} />
            <Select label={t('Регион')} value={region} onChange={(v) => { setRegion(v); setPicked(null) }}
              options={[NATIONAL, ...meta.data.regions].map((r) => ({ value: r, label: t(r) }))} />
          </>
        )}
      </PageHead>

      <Status state={data}>
        {(d) => {
          const last = d.band[d.band.length - 1]
          return (
            <>
              <StatStrip items={[
                { label: t('Индекс корзины, 8 товаров'), value: fmt(d.last_index.basket_index, 1), note: t('первая неделя 2023 = 100') },
                { label: t('За год'), value: pct(d.last_index.change_year_pct), note: d.last_index.date },
                { label: t('Дешевле всего'), value: fmt(last.min), note: t(last.min_region) },
                { label: t('Дороже всего'), value: fmt(last.max), note: t(last.max_region) },
              ]} />

              <ChartFrame className="mb-6"
                title={t('Регионы: что смотреть в первую очередь')}
                subtitle={t('Наибольший балл за 4 недели, по всем товарам. Нажмите на регион, чтобы открыть его очередь.')}
                views={[
                  { id: 'map', label: 'Карта', icon: 'map', render: () => (
                    <div className="mx-auto max-w-[860px]">
                      <UzMap points={d.map} picked={region} onPick={(r) => { setRegion(r); setPicked(null) }} t={t}
                        ariaLabel={t('Карта регионов по наибольшему баллу')}
                        fill={(p) => `color-mix(in srgb, ${LEVEL[level(p.risk_score, threshold)][1]} ${level(p.risk_score, threshold) === 2 ? 85 : 55}%, var(--c-surface))`}
                        label={(p) => fmt(p.risk_score)}
                        tip={(p) => `${t(p.region)}: ${fmt(p.risk_score)} (${t(LEVEL[level(p.risk_score, threshold)][0])}), ${pn(p.product_name)}`} />
                    </div>
                  ) },
                  { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                    <DataTable columns={[['region', t('Регион'), (v) => t(v)], ['product_name', t('Товар'), (v) => pn(v)],
                      ['risk_score', t('Балл'), (v) => fmt(v)], ['lvl', t('Уровень'), (v, r) => t(LEVEL[level(r.risk_score, threshold)][0])]]}
                      rows={[...d.map].sort((a, b) => b.risk_score - a.risk_score)} />
                  ) },
                ]}
                footer={
                  <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
                    {LEVEL.map(([name, color]) => (
                      <span key={name} className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: color }} />{t(name)}</span>
                    ))}
                    <span>{t('Границы: geoBoundaries / OpenStreetMap (ODbL).')}</span>
                  </div>
                }
              />

              <div className="grid gap-6 lg:grid-cols-2">
                <Section title={t('Индекс корзины')} note={t(d.region)}>
                  <div className="h-64">
                    <ResponsiveContainer>
                      <LineChart data={d.index} margin={{ left: 0, right: 8, top: 4 }}>
                        <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                        <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={48} />
                        <YAxis tick={AXIS} tickLine={false} axisLine={false} width={40} domain={['auto', 'auto']} />
                        <Tooltip formatter={(v) => [fmt(v, 1), t('Индекс')]} />
                        <Line isAnimationActive={false} dataKey="basket_index" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <SourceLine source="NarxStat (narx.stat.uz)" period={d.last_index.date} frequency="еженедельно" />
                </Section>

                <Section title={product ? pn(product.product_name) : ''} note={t('минимум, медиана и максимум по регионам')}>
                  <div className="h-64">
                    <ResponsiveContainer>
                      <ComposedChart data={d.band.map((r) => ({ ...r, range: [r.min, r.max] }))} margin={{ left: 4, right: 8, top: 4 }}>
                        <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                        <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={48} />
                        <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52} domain={['auto', 'auto']} />
                        <Tooltip content={<BandTip t={t} />} />
                        <Area isAnimationActive={false} dataKey="range" stroke="none" fill="var(--c-s1)" fillOpacity={0.16} />
                        <Line isAnimationActive={false} dataKey="median" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="mt-2 text-xs text-muted">{t('Линия: медиана регионов. Полоса: от минимума до максимума. Цены в сумах.')}</p>
                </Section>
              </div>
            </>
          )
        }}
      </Status>

      <Section title={t('Очередь проверки')} note={t('последние 4 недели')} className="mt-6">
        <label className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          {t('Порог проверки')}: <b className="tabular-nums">{threshold}</b>
          <input type="range" min="40" max="80" step="5" value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} className="w-56 accent-[var(--c-accent)]" />
          {data.data && <span className="text-muted">{t('выше порога: {a}, под наблюдением: {b}, всего рядов: {c}', { a: data.data.counts.first, b: data.data.counts.watch, c: data.data.counts.series })}</span>}
        </label>
        <Status state={queue} empty={(d) => !d.rows.length}>
          {(d) => (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-muted">
                      {['Товар', 'Регион', 'Цена, сум', '4 недели', 'Балл', 'Причины'].map((h) => <th key={h} className="py-2 pr-3 font-medium">{t(h)}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {d.rows.map((r) => {
                      const key = `${r.region}|${r.canonical_product_id}`
                      const on = open && key === `${open.region}|${open.canonical_product_id}`
                      return (
                        <tr key={key} onClick={() => setPicked(key)} className={`cursor-pointer border-b border-line ${on ? 'bg-cobalt-soft' : 'hover:bg-sunken'}`}>
                          <td className="py-2 pr-3"><button className="text-left underline underline-offset-4" onClick={() => setPicked(key)}>{pn(r.product_name)}</button></td>
                          <td className="py-2 pr-3">{t(r.region)}</td>
                          <td className="py-2 pr-3 tabular-nums">{fmt(r.current_price)}</td>
                          <td className="py-2 pr-3 tabular-nums">{pct(r.change_4w_pct)}</td>
                          <td className="py-2 pr-3 tabular-nums">
                            <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: LEVEL[level(r.risk_score, threshold)][1] }} />
                            {fmt(r.risk_score)}
                          </td>
                          <td className="py-2 text-muted">{r.reasons}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-muted">{t(d.disclaimer)}</p>
              {open && <div className="mt-4"><Evidence row={open} threshold={threshold} /></div>}
            </>
          )}
        </Status>
      </Section>

      <Section title={t('Курс доллара и цены')} note={t('эконометрика по данным SIAT')} className="mt-6">
        <Status state={pass}>
          {(d) => {
            const fx = d.rows.find((r) => r.canonical_product_id === productId && r.driver === 'курс USD/UZS')
            const confirmed = fx && fx.significant_5pct === 1 && fx.passthrough_3m > 0
            const price = data.data?.band[data.data.band.length - 1]?.median
            return (
              <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
                <div>
                  <label className="block text-sm">
                    {t('Сценарий: курс растёт на')} <b>{usd}%</b>
                    <input type="range" min="0" max="20" step="1" value={usd} onChange={(e) => setUsd(Number(e.target.value))} className="mt-2 block w-full accent-[var(--c-accent)]" />
                  </label>
                  {confirmed && price ? (
                    <p className="mt-3 text-sm leading-relaxed">
                      {t('Медианная цена {a} сум, при сценарии около {b} сум. Это сценарий, а не прогноз.', { a: fmt(price), b: fmt(price * (1 + (usd / 100) * fx.passthrough_3m)) })}
                    </p>
                  ) : (
                    <p className="mt-3 text-sm leading-relaxed">{t('Для этого товара связь с курсом статистически не подтверждена, поэтому сценарий не считается.')}</p>
                  )}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[520px] border-collapse text-sm">
                    <thead>
                      <tr className="border-b border-line text-left text-muted">
                        {['Товар', 'Фактор', 'Перенос за 3 мес.', 't', 'Подтверждено'].map((h) => <th key={h} className="py-2 pr-3 font-medium">{t(h)}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {d.rows.map((r) => (
                        <tr key={r.canonical_product_id + r.driver} className={`border-b border-line ${r.canonical_product_id === productId ? 'bg-cobalt-soft' : ''}`}>
                          <td className="py-1.5 pr-3">{pn(r.product_name)}</td>
                          <td className="py-1.5 pr-3">{t(r.driver)}</td>
                          <td className="py-1.5 pr-3 tabular-nums">{fmt(r.passthrough_3m, 2)}</td>
                          <td className="py-1.5 pr-3 tabular-nums">{fmt(r.t_stat, 1)}</td>
                          <td className="py-1.5">{r.significant_5pct ? t('да') : t('нет')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="mt-2 text-xs text-muted">{t(d.method)}</p>
                </div>
              </div>
            )
          }}
        </Status>
      </Section>

      <Section title={t('Скидки и одновременный рост цен')} className="mt-6">
        <div className="mb-3"><DemoBadge /></div>
        <Status state={demo}>
          {(d) => (
            <>
              <p className="mb-3 max-w-[80ch] text-sm text-muted">{t(d.note)}</p>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-muted">
                      {['Дата', 'Товар', 'Магазин', 'Цена', 'Старая цена', 'Минимум 30 дней', 'Что проверить'].map((h) => <th key={h} className="py-2 pr-3 font-medium">{t(h)}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {d.rows.map((r) => (
                      <tr key={r.date + r.merchant_id + r.product_name} className="border-b border-line">
                        <td className="whitespace-nowrap py-1.5 pr-3">{r.date}</td>
                        <td className="py-1.5 pr-3">{pn(r.product_name)}</td>
                        <td className="whitespace-nowrap py-1.5 pr-3">{r.merchant_id}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{fmt(r.current_price)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{fmt(r.old_price)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{fmt(r.min_price_30d)}</td>
                        <td className="py-1.5">{t(r.action)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <h3 className="mb-2 mt-5 text-sm font-semibold">{t('Качество на отложенном периоде тестового стенда')}</h3>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-muted">
                      {['Метод', 'Что оценивали', 'Precision', 'Recall', 'F1'].map((h) => <th key={h} className="py-2 pr-3 font-medium">{t(h)}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {d.metrics.map((m) => (
                      <tr key={m.detector} className="border-b border-line">
                        <td className="py-1.5 pr-3">{t(m.detector)}</td>
                        <td className="py-1.5 pr-3 text-muted">{t(m.scope)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{fmt(m.precision, 2)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{fmt(m.recall, 2)}</td>
                        <td className="py-1.5 tabular-nums">{fmt(m.f1, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Status>
      </Section>
    </>
  )
}
