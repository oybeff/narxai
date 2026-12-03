import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { AXIS, ChartFrame, DataTable, Section, Select, SourceLine, StatStrip, Status, Tip, useApi } from '../components/ui.jsx'
import UzMap, { MapPlayer, SeqLegend, seqColor, UzSilhouette } from '../components/UzMap.jsx'
import { Search } from '../components/Header.jsx'
import Icon from '../components/icons.jsx'
import { useQueryState } from '../url.js'
import { useT } from '../i18n/index.jsx'

function useNarrow(px = 640) {
  const q = `(max-width: ${px}px)`
  const [n, setN] = useState(() => window.matchMedia(q).matches)
  useEffect(() => {
    const m = window.matchMedia(q)
    const f = () => setN(m.matches)
    m.addEventListener('change', f)
    return () => m.removeEventListener('change', f)
  }, [q])
  return n
}

function IndexLine({ d }) {
  const { t } = useT()
  return (
    <div className="min-h-72 flex-1">
      <ResponsiveContainer>
        <LineChart data={d.series} margin={{ left: 0, right: 12, top: 8 }}>
          <CartesianGrid stroke="var(--c-grid)" vertical={false} />
          <XAxis dataKey="period" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={48} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} domain={['auto', 'auto']} width={44} />
          <Tooltip content={<Tip render={(r) => <><p className="font-medium">{r.period}</p><p>{t('Индекс')}: <b>{fmt(r.index, 1)}</b></p></>} />} />
          <Line isAnimationActive={false} dataKey="index" stroke="var(--c-s1)" strokeWidth={2} dot={false}
            activeDot={{ r: 5, stroke: 'var(--c-surface)', strokeWidth: 2 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

function RegionBars({ d, narrow }) {
  const { t } = useT()
  return (
    <div style={{ height: d.length * 30 + 24 }}>
      <ResponsiveContainer>
        <BarChart data={d} layout="vertical" margin={{ left: 4, right: 40 }} barCategoryGap={6}>
          <XAxis type="number" tick={AXIS} tickLine={false} axisLine={false} unit="%" />
          <YAxis type="category" dataKey="region" tickFormatter={(v) => t(v)} width={narrow ? 110 : 190}
            tick={{ fontSize: narrow ? 11 : 13, fill: 'var(--c-ink)' }} tickLine={false} axisLine={false} interval={0} />
          <Tooltip cursor={{ fill: 'var(--c-sunken)' }} content={<Tip render={(r) => <><p className="font-medium">{t(r.region)}</p><p>{t('Рост корзины')}: <b>{pct(r.change_pct)}</b></p><p className="text-muted">{r.from} – {r.to}</p></>} />} />
          <Bar isAnimationActive={false} dataKey="change_pct" radius={[0, 4, 4, 0]} label={{ position: 'right', fontSize: 12, fill: 'var(--c-muted)', formatter: (v) => pct(v) }}>
            {d.map((r) => <Cell key={r.region} fill={r.region === NATIONAL ? 'var(--c-ink)' : 'var(--c-s1)'} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/** The card that opens beside a region when the map glides to it. */
function RegionCard({ p, frames, at }) {
  const { t } = useT()
  const rows = frames.map((f, i) => ({ f, v: p.series[i] }))
  return (
    <>
      <p className="font-serif text-[18px] font-bold leading-snug">{t(p.region)}</p>
      <p className="mt-1 text-[13px] text-muted">{t('Рост корзины за 12 месяцев к {p}', { p: frames[at] })}</p>
      <p className="mt-1 text-[30px] font-semibold leading-none tracking-[-0.02em] tabular-nums">{pct(p.change_pct, 1)}</p>
      <div className="mt-2 h-14">
        <ResponsiveContainer>
          <LineChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
            <YAxis hide domain={['auto', 'auto']} />
            <Line isAnimationActive={false} dataKey="v" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
            <ReferenceDot x={frames[at]} y={p.series[at]} r={4} fill="var(--c-s1)" stroke="var(--c-surface)" strokeWidth={2} ifOverflow="visible" />
            <XAxis dataKey="f" hide />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-[12px] text-muted">{t('{a} – {b}, по месяцам', { a: frames[0], b: frames.at(-1) })}</p>
      <Link to={`/signals?region=${encodeURIComponent(p.region)}`} className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-cobalt hover:underline">
        {t('Сигналы региона')}<Icon name="arrow" size={14} />
      </Link>
    </>
  )
}

/**
 * Where the basket grew most, playable month by month. The colour scale is fixed over all frames,
 * so a colour means the same number in every month. Clicking a region chooses it for the whole page.
 */
function GrowthMap({ data, at, setAt, region, setRegion }) {
  const { t } = useT()
  const regs = data.regions.filter((r) => !r.national)
  const all = regs.flatMap((r) => r.values).filter((v) => v != null)
  const lo = Math.floor(Math.min(...all))
  const hi = Math.ceil(Math.max(...all))
  const points = regs.filter((r) => r.values[at] != null).map((r) => ({ region: r.region, change_pct: r.values[at], series: r.values }))
  const zoom = region !== NATIONAL ? region : null
  const sel = points.find((p) => p.region === zoom)
  return (
    <>
      <UzMap points={points} t={t} ariaLabel={t('Карта: рост корзины по регионам')}
        fill={(p) => seqColor(p.change_pct, lo, hi)} label={(p) => pct(p.change_pct, 1)}
        tip={(p) => `${t(p.region)}: ${pct(p.change_pct)}`}
        onPick={(r) => setRegion(r === region ? NATIONAL : r)} picked={zoom} zoom={zoom}
        onReset={() => setRegion(NATIONAL)}
        detail={sel && <RegionCard p={sel} frames={data.frames} at={at} />} />
      <SeqLegend lo={lo} hi={hi} format={(v) => `${fmt(v, 0)}%`} t={t} />
      <MapPlayer frames={data.frames} at={at} setAt={setAt} t={t} />
    </>
  )
}

/**
 * The overview opens like Our World in Data: a navy band with the country as a faint silhouette, the page title
 * in gold serif, the product search and the region choice. Region lives in the URL, so the hero and the content
 * below read the same value without a second request.
 */
export function OverviewHero() {
  const { t } = useT()
  const [region, setRegion] = useQueryState('region', NATIONAL)
  const regions = useApi(() => get('/regions'), [])
  return (
    <section className="relative overflow-hidden bg-nav text-white print:hidden" aria-labelledby="overview-title">
      <UzSilhouette className="pointer-events-none absolute left-1/2 top-1/2 w-[1100px] max-w-none -translate-x-1/2 -translate-y-1/2 md:w-[1180px]" />
      <div className="relative mx-auto flex max-w-[1280px] flex-col items-center px-4 py-12 text-center md:px-8 md:py-16">
        <h1 id="overview-title" className="font-serif text-[32px] font-bold leading-tight text-gold md:text-[42px]">{t('Обзор рынка')}</h1>
        <p className="mt-3 max-w-[60ch] text-[15px] leading-relaxed text-white/80 md:text-base">
          {t('Как меняется стоимость корзины основных продуктов по регионам и что из этого стоит проверить.')}
        </p>
        <div className="mt-7 flex w-full max-w-[860px] flex-col items-stretch gap-3 text-left sm:flex-row sm:items-end">
          <div className="min-w-0 flex-1">
            <span className="mb-1 block text-[13px] text-white/75">{t('Найти товар')}</span>
            <Search hero />
          </div>
          {regions.data && (
            <Select label={t('Регион')} value={region} onChange={setRegion} onDark big
              options={regions.data.map((r) => ({ value: r.region, label: t(r.region) }))} />
          )}
        </div>
      </div>
    </section>
  )
}

export default function Overview() {
  const { t, pn } = useT()
  const narrow = useNarrow()
  const [region, setRegion] = useQueryState('region', NATIONAL)
  const frames = useApi(() => get('/maps/index'), [])
  const [at, setAt] = useState(null) // frame on the map; null = the latest
  const index = useApi(() => get('/index', { region }), [region])
  const byRegion = useApi(() => get('/index/regions', { months: 12 }), [])
  const signals = useApi(() => get('/anomalies', { months: 3 }), [])
  const info = useApi(() => get('/factors/info'), [])

  const d = index.data?.status === 'unavailable' ? null : index.data
  const sig = signals.data

  return (
    <>
      {/* printed copies keep the title the hero shows on screen */}
      <h1 className="mb-4 hidden text-[26px] font-bold print:block">{t('Обзор рынка')} · {t(region)}</h1>

      <StatStrip items={[
        { label: d ? t('Индекс на {p}', { p: d.last.period }) : t('Индекс'), value: d ? fmt(d.last.index, 1) : '—', note: d && t('база {p} = 100', { p: d.base_period }) },
        { label: t('За 12 месяцев'), value: d ? pct(d.yoy_pct) : '—', note: t(region) },
        { label: t('Покрытие корзины'), value: d ? `${fmt(d.last.coverage * 100)}%` : '—', note: d && t('{a} из {b} товаров', { a: d.last.n_items, b: d.basket.length }) },
        { label: t('Сигналы за последние 3 месяца'), value: sig ? fmt(sig.count) : '—', note: t('открыть список'), to: '/signals' },
      ]} />

      {/* four columns on a wide screen, as on Our World in Data; a chart takes two so it stays readable */}
      <div className="grid gap-6 lg:grid-cols-4">
      <div className="flex min-w-0 flex-col lg:col-span-2">
      <Status state={index} empty={(x) => x.status === 'unavailable'}>
        {(x) => (
          <ChartFrame height={480}
            title={t('Индекс цен продуктовой корзины')}
            subtitle={t('Фиксированная корзина на ценах SIAT, {r}. База {p} = 100.', { r: t(region), p: x.base_period })}
            views={[
              { id: 'line', label: 'Линия', icon: 'line', render: () => <IndexLine d={x} /> },
              { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                <DataTable columns={[['period', t('Месяц')], ['index', t('Индекс'), (v) => fmt(v, 1)]]} rows={[...x.series].reverse()} />
              ) },
            ]}
            footer={<>
              <SourceLine source="SIAT, средние цены на дехканских рынках" period={x.last.period} />
              <p className="mt-1 max-w-[80ch] text-xs text-muted">
                {t(x.note)}{x.basket_source && <> {x.basket_source.live ? t('Корзина: живой запрос к NarxStat') : t('Корзина: встроенная копия, NarxStat недоступен')}.</>}
              </p>
            </>}
          />
        )}
      </Status>
      </div>

        <div className="flex min-w-0 flex-col lg:col-span-2">
        <Status state={byRegion} empty={(x) => !x.length}>
          {(x) => {
            return (
              <ChartFrame height={480}
                title={t('Где корзина подорожала сильнее')}
                subtitle={t('Изменение стоимости корзины за 12 месяцев, {a} – {b}.', { a: x[0].from, b: x[0].to })}
                views={[
                  { id: 'map', label: 'Карта', icon: 'map', render: () => (
                    <Status state={frames} empty={(f) => !f.frames.length}>
                      {(f) => <GrowthMap data={f} at={at ?? f.frames.length - 1} setAt={(v) => setAt(typeof v === 'function' ? v(at ?? f.frames.length - 1) : v)}
                        region={region} setRegion={setRegion} />}
                    </Status>
                  ) },
                  { id: 'bars', label: 'Столбцы', icon: 'bars', render: () => <RegionBars d={x} narrow={narrow} /> },
                  { id: 'table', label: 'Таблица', icon: 'table', render: () => (
                    <DataTable columns={[['region', t('Регион'), (v) => t(v)], ['change_pct', t('Рост корзины'), (v) => pct(v)], ['coverage', t('Покрытие'), (v) => `${fmt(v * 100)}%`]]} rows={x} />
                  ) },
                ]}
                footer={<SourceLine source="SIAT, средние цены на дехканских рынках" period={x[0].to} />}
              />
            )
          }}
        </Status>
        </div>

        <Section title={t('Сигналы за последние 3 месяца')} className="lg:col-span-2">
          <Status state={signals}>
            {(s) => (
              <>
                <p className="text-[15px] leading-relaxed">
                  <b className="text-[40px] font-semibold leading-none tracking-[-0.02em]">{s.count}</b>{' '}
                  {t('эпизодов, где рост цены не объясняется курсом, общей инфляцией и сезоном, или регион ушёл выше своей обычной наценки.')}
                </p>
                <ul className="mt-5 divide-y divide-line border-y border-line">
                  {s.signals.slice(0, 7).map((x) => (
                    <li key={`${x.type}-${x.product_id}-${x.region}`}>
                      <Link to={`/product?pid=${x.product_id}&region=${encodeURIComponent(x.region)}`}
                        className="flex items-baseline justify-between gap-3 py-2.5 text-sm hover:text-cobalt">
                        <span className="min-w-0">{pn(x.name)}, {t(x.region)}</span>
                        <span className="shrink-0 tabular-nums text-muted">{x.period}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
                <Link to="/signals" className="mt-4 inline-flex items-center gap-1.5 font-medium text-cobalt hover:underline hover:underline-offset-4">
                  {t('Открыть сигналы')}<Icon name="arrow" size={16} />
                </Link>
                <p className="mt-5 text-[13px] leading-relaxed text-muted">{t(s.disclaimer)}</p>
              </>
            )}
          </Status>
        </Section>

      <Section title={t('Зачем это специалисту и людям')} className="lg:col-span-2">
        <Status state={info}>
          {(x) => (
            <div className="grid gap-6 md:grid-cols-3 lg:grid-cols-1">
              {[['Комитету', x.value.committee], ['Покупателям', x.value.citizens], ['Честному бизнесу', x.value.business]].map(([title, items]) => (
                <div key={title}>
                  <h3 className="mb-2 text-[15px] font-semibold">{t(title)}</h3>
                  <ul className="space-y-2 text-sm leading-relaxed text-ink/85">
                    {items.map((i) => <li key={i}>{t(i)}</li>)}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </Status>
      </Section>
      </div>
    </>
  )
}
