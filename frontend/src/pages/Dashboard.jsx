import { useEffect, useState } from 'react'
import Icon from '../components/icons.jsx'
import { useQueryState } from '../url.js'
import { SmartTable, StatusChip } from '../components/table.jsx'
import { Area, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { ChartFrame, DemoBadge, PageHead, Section, Select, SourceLine, StatStrip, Status, useApi } from '../components/ui.jsx'
import { AXIS } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'
import UzMap, { MapPlayer } from '../components/UzMap.jsx'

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

const mixFill = (score, threshold) => {
  const lv = level(score, threshold)
  return `color-mix(in srgb, ${LEVEL[lv][1]} ${lv === 2 ? 85 : 55}%, var(--c-surface))`
}

/**
 * Regions by highest score, playable week by week (4-week window, as in the queue). The last week is
 * today's map. Clicking a region chooses it for the whole page; the map glides to it and opens its card.
 */
function RiskMap({ data, latest, at, setAt, region, setRegion, threshold }) {
  const { t, pn } = useT()
  const points = data.regions.filter((r) => r.values[at] != null).map((r) => ({ region: r.region, risk_score: r.values[at], series: r.values }))
  const zoom = region !== NATIONAL ? region : null
  const sel = points.find((p) => p.region === zoom)
  const now = latest.find((p) => p.region === zoom)
  const isLast = at === data.frames.length - 1
  return (
    <div className="mx-auto w-full max-w-[860px]">
      <UzMap points={points} t={t} picked={zoom} zoom={zoom} ariaLabel={t('Карта регионов по наибольшему баллу')}
        onPick={(r) => setRegion(r === region ? NATIONAL : r)} onReset={() => setRegion(NATIONAL)}
        fill={(p) => mixFill(p.risk_score, threshold)} label={(p) => fmt(p.risk_score)}
        tip={(p) => `${t(p.region)}: ${fmt(p.risk_score)} (${t(LEVEL[level(p.risk_score, threshold)][0])})`}
        detail={sel && (
          <>
            <p className="font-serif text-[18px] font-bold leading-snug">{t(sel.region)}</p>
            <p className="mt-1 text-[13px] text-muted">{t('Наибольший балл за 4 недели к {d}', { d: data.frames[at] })}</p>
            <div className="mt-2 flex items-center gap-3">
              <span className="text-[30px] font-semibold leading-none tabular-nums">{fmt(sel.risk_score)}</span>
              <LevelChip score={sel.risk_score} threshold={threshold} />
            </div>
            {isLast && now && <p className="mt-2 text-[13px]">{t('Сейчас выше всех')}: <b>{pn(now.product_name)}</b></p>}
            <a href="#queue" className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-cobalt hover:underline">
              {t('Очередь региона')}<Icon name="arrow" size={14} className="rotate-90" />
            </a>
          </>
        )} />
      <MapPlayer frames={data.frames} at={at} setAt={setAt} t={t} speed={600} />
    </div>
  )
}

function LevelChip({ score, threshold, withScore }) {
  const { t } = useT()
  const lv = level(score, threshold)
  return <StatusChip tone={['neutral', 'warn', 'crit'][lv]}>{withScore ? `${fmt(score)} · ` : ''}{t(LEVEL[lv][0])}</StatusChip>
}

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
        <h3 className="font-serif text-[19px] font-bold leading-snug">{pn(row.product_name)}, {t(row.region)}</h3>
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
              <div className="h-56">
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
  const [productId, setProductId] = useQueryState('product', 'siat-0036')
  const [region, setRegion] = useQueryState('region', NATIONAL)
  const [thr, setThreshold] = useQueryState('threshold', '60')
  const committed = Number(thr) || 60
  // the slider moves a local value: colours and levels follow it at once (computed in the browser);
  // the server is asked once the hand stops for a moment, not on every step
  const [threshold, setDraft] = useState(committed)
  useEffect(() => setDraft(committed), [committed])
  useEffect(() => {
    if (threshold === committed) return undefined
    const id = setTimeout(() => setThreshold(threshold), 350)
    return () => clearTimeout(id)
  }, [threshold, committed, setThreshold])
  const [picked, setPicked] = useQueryState('open', '')
  const [usd, setUsd] = useState(5)

  const meta = useApi(() => get('/priceguard/meta'), [])
  const data = useApi(() => get('/priceguard/overview', { product_id: productId, region, threshold: committed }), [productId, region, committed])
  const queue = useApi(() => get('/priceguard/queue', { region, threshold: committed }), [region, committed])
  const pass = useApi(() => get('/priceguard/passthrough'), [])
  const demo = useApi(() => get('/priceguard/demo'), [])
  const risk = useApi(() => get('/maps/risk'), [])
  const [at, setAt] = useState(null) // week on the map; null = the latest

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
            <Select label={t('Регион')} value={region} onChange={(v) => { setRegion(v); setPicked('') }}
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

              <ChartFrame className="mb-6" height={660}
                title={t('Регионы: что смотреть в первую очередь')}
                subtitle={t('Наибольший балл за 4 недели, по всем товарам. Нажмите на регион, чтобы открыть его очередь.')}
                views={[
                  { id: 'map', label: 'Карта', icon: 'map', render: () => (
                    <Status state={risk} empty={(f) => !f.frames.length}>
                      {(f) => {
                        const last = f.frames.length - 1
                        const cur = at ?? last
                        return <RiskMap data={f} latest={d.map} at={cur} setAt={(v) => setAt(typeof v === 'function' ? v(cur) : v)}
                          region={region} setRegion={(r) => { setRegion(r); setPicked('') }} threshold={threshold} />
                      }}
                    </Status>
                  ) },
                  { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                    <SmartTable name="regions-score" max="max-h-[420px]" rows={[...d.map].sort((a, b) => b.risk_score - a.risk_score)}
                      columns={[
                        { key: 'region', label: t('Регион'), fmt: (v) => t(v) },
                        { key: 'product_name', label: t('Товар'), left: true, fmt: (v) => pn(v), csv: (v) => pn(v) },
                        { key: 'risk_score', label: t('Балл'), fmt: (v) => fmt(v) },
                        { key: 'lvl', label: t('Уровень'), value: (r) => r.risk_score, csv: (v, r) => t(LEVEL[level(r.risk_score, threshold)][0]),
                          fmt: (v, r) => <LevelChip score={r.risk_score} threshold={threshold} /> },
                      ]} />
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
                  <div className="h-72">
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
                  <div className="h-72">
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

      <Section title={t('Очередь проверки')} note={t('последние 4 недели')} className="mt-6 scroll-mt-32" id="queue">
        <label className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          {t('Порог проверки')}: <b className="w-6 tabular-nums">{threshold}</b>
          <input type="range" min="40" max="80" step="1" value={threshold} onChange={(e) => setDraft(Number(e.target.value))}
            aria-describedby="threshold-help" className="w-56 accent-[var(--c-accent)]" />
          {data.data && <span className="text-muted">{t('выше порога: {a}, под наблюдением: {b}, всего рядов: {c}', { a: data.data.counts.first, b: data.data.counts.watch, c: data.data.counts.series })}</span>}
        </label>
        <p id="threshold-help" className="-mt-1 mb-3 max-w-[80ch] text-[13px] text-muted">
          {t('Балл от 0 до 100: насколько необычно ведёт себя цена товара в регионе. Не ниже порога — «Проверить первым», до 20 баллов ниже порога — «Наблюдать». Ниже порог — больше рядов в очереди, выше — только самые сильные.')}
        </p>
        <Status state={queue} empty={(d) => !d.rows.length}
          emptyText={t('В этом регионе нет рядов с баллом выше порога за 4 недели. Понизьте порог или выберите «Республика Узбекистан».')}>
          {(d) => (
            <>
              <SmartTable name="queue" minW={760} max="max-h-[460px]" rows={d.rows}
                rowKey={(r) => `${r.region}|${r.canonical_product_id}`}
                onRow={(r) => setPicked(`${r.region}|${r.canonical_product_id}`)}
                isActive={(r) => open && r.region === open.region && r.canonical_product_id === open.canonical_product_id}
                columns={[
                  { key: 'product_name', label: t('Товар'), fmt: (v) => <span className="font-medium">{pn(v)}</span>, csv: (v) => pn(v) },
                  { key: 'region', label: t('Регион'), left: true, fmt: (v) => t(v) },
                  { key: 'current_price', label: t('Цена, сум'), fmt: (v) => fmt(v) },
                  { key: 'change_4w_pct', label: t('4 недели'), fmt: (v) => pct(v) },
                  { key: 'risk_score', label: t('Балл'), fmt: (v) => <LevelChip score={v} threshold={threshold} withScore /> },
                  { key: 'reasons', label: t('Причины'), left: true, wrap: true, sort: false, fmt: (v) => <span className="text-muted">{String(v ?? '').split('; ').map((r) => t(r)).join('; ')}</span>, csv: (v) => String(v ?? '').split('; ').map((r) => t(r)).join('; ') },
                ]} />
              <p className="mt-2 text-xs text-muted">{t(d.disclaimer)}</p>
              {open && <div className="mt-4" id="evidence"><Evidence row={open} threshold={threshold} /></div>}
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
                <div className="min-w-0">
                  <SmartTable name="fx-passthrough" minW={520} max="max-h-[360px]" rows={d.rows}
                    isActive={(r) => r.canonical_product_id === productId}
                    columns={[
                      { key: 'product_name', label: t('Товар'), fmt: (v) => pn(v), csv: (v) => pn(v) },
                      { key: 'driver', label: t('Фактор'), left: true, fmt: (v) => t(v) },
                      { key: 'passthrough_3m', label: t('Перенос за 3 мес.'), fmt: (v) => fmt(v, 2) },
                      { key: 't_stat', label: 't', fmt: (v) => fmt(v, 1) },
                      { key: 'significant_5pct', label: t('Подтверждено'), fmt: (v) => (v ? t('да') : t('нет')), csv: (v) => (v ? t('да') : t('нет')) },
                    ]} />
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
              <SmartTable name="discounts-demo" minW={760} max="max-h-[420px]" rows={d.rows}
                columns={[
                  { key: 'date', label: t('Дата') },
                  { key: 'product_name', label: t('Товар'), left: true, fmt: (v) => pn(v), csv: (v) => pn(v) },
                  { key: 'merchant_id', label: t('Магазин'), left: true },
                  { key: 'current_price', label: t('Цена'), fmt: (v) => fmt(v) },
                  { key: 'old_price', label: t('Старая цена'), fmt: (v) => fmt(v) },
                  { key: 'min_price_30d', label: t('Минимум 30 дней'), fmt: (v) => fmt(v) },
                  { key: 'action', label: t('Что проверить'), left: true, wrap: true, fmt: (v) => t(v) },
                ]} />
              <h3 className="mt-6 mb-2 text-[15px] font-semibold">{t('Качество на отложенном периоде тестового стенда')}</h3>
              <SmartTable name="detector-quality" minW={520} rows={d.metrics} toolbar={false}
                columns={[
                  { key: 'detector', label: t('Метод'), fmt: (v) => t(v) },
                  { key: 'scope', label: t('Что оценивали'), left: true, fmt: (v) => <span className="text-muted">{t(v)}</span> },
                  { key: 'precision', label: 'Precision', fmt: (v) => fmt(v, 2) },
                  { key: 'recall', label: 'Recall', fmt: (v) => fmt(v, 2) },
                  { key: 'f1', label: 'F1', fmt: (v) => fmt(v, 2) },
                ]} />
            </>
          )}
        </Status>
      </Section>
    </>
  )
}
