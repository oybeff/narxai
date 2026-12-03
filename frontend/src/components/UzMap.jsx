import { useEffect, useRef, useState } from 'react'
import BORDERS from '../data/uz_regions.topo.json'

/* Shared map of the 14 regions (Islom, I-map): the inspector panel and the overview exhibit use it. */

// where each label sits (lon, lat): inside its region, kept apart from the neighbours
const LABEL_AT = {
  'Республика Каракалпакстан': [58.4, 43.6], 'Хорезмская область': [60.6, 41.45], 'Навоийская область': [64.2, 41.7],
  'Бухарская область': [63.4, 40.1], 'Самаркандская область': [66.5, 39.85], 'Кашкадарьинская область': [66.1, 38.8],
  'Сурхандарьинская область': [67.5, 38.0], 'Джизакская область': [67.6, 40.35], 'Сырдарьинская область': [69.3, 39.7],
  'г. Ташкент': [68.2, 42.0], 'Ташкентская область': [69.9, 42.55], 'Наманганская область': [71.7, 42.05],
  'Андижанская область': [72.9, 41.45], 'Ферганская область': [71.6, 39.6],
}
// small regions in the east: the label stands outside, a line leads to this point
const LEADER_TO = {
  'г. Ташкент': [69.25, 41.3], 'Ташкентская область': [69.9, 41.3], 'Наманганская область': [71.3, 41.05],
  'Андижанская область': [72.35, 40.75], 'Ферганская область': [71.35, 40.45], 'Сырдарьинская область': [68.75, 40.45],
}
/* Region borders: geoBoundaries / OpenStreetMap (ODbL), the same file the Power BI page uses. */
const W = 900
const H = 590
// degrees of longitude are shorter than degrees of latitude at 41°N
const x = (lon) => (lon - 55.9) * 0.755 * 66 + 6
const y = (lat) => (45.65 - lat) * 66 + 6
const SHAPES = BORDERS.objects.regions.geometries
  .map((g) => ({
    region: g.id,
    d: g.arcs.flat(2).map((i) => `M${BORDERS.arcs[i].map(([lon, lat]) => `${x(lon).toFixed(1)},${y(lat).toFixed(1)}`).join('L')}Z`).join(''),
  }))
  // the city lies inside Tashkent region: draw it last so it is not covered
  .sort((a, b) => (a.region === 'г. Ташкент') - (b.region === 'г. Ташкент'))

/**
 * points: [{ region, ... }]; fill(point) -> colour; label(point) -> number text; tip(point) -> hover text.
 * Regions without a point are drawn as "no data", never coloured.
 */
/** The country as a quiet silhouette (hero background): regions only, no data, no labels. */
export function UzSilhouette({ className = '' }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={className} aria-hidden="true" focusable="false">
      {SHAPES.map(({ region, d }) => (
        <path key={region} d={d} fill="#fff" fillOpacity="0.05" stroke="#fff" strokeOpacity="0.16" strokeWidth="1.2" strokeLinejoin="round" />
      ))}
    </svg>
  )
}

export default function UzMap({ points, fill, label, tip, onPick, picked, t, ariaLabel }) {
  const byName = Object.fromEntries(points.map((p) => [p.region, p]))
  const short = (region) => t(region).replace(' область', '').replace('Республика ', '').replace(' viloyati', '').replace(' Respublikasi', '')
  // labels keep their size on screen (~13 / 10.5 px) whatever the map width; below 480 px they would
  // collide, so they are hidden and the Таблица view carries the numbers
  const ref = useRef(null)
  const [w, setW] = useState(W)
  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width || W))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const k = W / w
  const big = Math.max(16, 13.5 * k)
  const small = Math.max(12, 10.5 * k)
  const showLabels = w >= 480
  return (
    <>
    <svg ref={ref} viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={ariaLabel}>
      {SHAPES.map(({ region, d }) => {
        const p = byName[region]
        const interactive = Boolean(onPick)
        return (
          <g key={region} tabIndex={interactive ? 0 : undefined} role={interactive ? 'button' : undefined}
            className={interactive ? 'cursor-pointer transition-opacity duration-150 hover:opacity-80' : ''}
            onClick={interactive ? () => onPick(region) : undefined}
            onKeyDown={interactive ? (e) => e.key === 'Enter' && onPick(region) : undefined}>
            <title>{p ? tip(p) : `${t(region)}: ${t('нет данных')}`}</title>
            <path d={d} fill={p ? fill(p) : 'var(--c-grid)'} stroke="var(--c-surface)" strokeWidth="1.5" strokeLinejoin="round" />
          </g>
        )
      })}
      {/* outline of the chosen region and all labels go on top, and let clicks through to the shapes */}
      <g pointerEvents="none">
        {SHAPES.filter((s) => s.region === picked).map((s) => (
          <path key={s.region} d={s.d} fill="none" stroke="var(--c-ink)" strokeWidth="2.5" strokeLinejoin="round" />
        ))}
        {showLabels && points.filter((p) => LABEL_AT[p.region]).map((p) => {
          const [lon, lat] = LABEL_AT[p.region]
          const to = LEADER_TO[p.region]
          // the line stops under or above the two-line label, whichever side the region is on
          const from = to && y(lat) + (to[1] < lat ? small * 1.5 : -big)
          return (
            <g key={p.region} textAnchor="middle" fill="var(--c-ink)" stroke="var(--c-surface)" strokeWidth={3 * Math.min(k, 1.6)} strokeLinejoin="round" style={{ paintOrder: 'stroke' }}>
              {to && <line x1={x(lon)} y1={from} x2={x(to[0])} y2={y(to[1])} stroke="var(--c-muted)" strokeWidth="1" />}
              <text x={x(lon)} y={y(lat)} fontSize={big} fontWeight="700">{label(p)}</text>
              <text x={x(lon)} y={y(lat) + small * 1.2} fontSize={small}>{short(p.region)}</text>
            </g>
          )
        })}
      </g>
    </svg>
    {!showLabels && <p className="mt-1 text-xs text-muted">{t('Цифры по регионам — во вкладке «Таблица».')}</p>}
    </>
  )
}

/** Sequential legend for a choropleth: one hue, light -> dark (dataviz: sequential = one hue). */
export const SEQ = ['var(--q1)', 'var(--q2)', 'var(--q3)', 'var(--q4)', 'var(--q5)', 'var(--q6)', 'var(--q7)']
export function seqColor(v, lo, hi) {
  if (v == null || !Number.isFinite(v)) return 'var(--c-grid)'
  const k = hi === lo ? 0.5 : (v - lo) / (hi - lo)
  return SEQ[Math.max(0, Math.min(SEQ.length - 1, Math.floor(k * SEQ.length)))]
}
export function SeqLegend({ lo, hi, format, t }) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted">
      <div>
        <div className="flex">{SEQ.map((c) => <span key={c} className="h-2.5 w-8 first:rounded-l-[3px] last:rounded-r-[3px]" style={{ background: c }} />)}</div>
        <div className="mt-1 flex justify-between tabular-nums"><span>{format(lo)}</span><span>{format((lo + hi) / 2)}</span><span>{format(hi)}</span></div>
      </div>
      <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-5 rounded-[3px] border border-muted/60 bg-[var(--c-grid)]" />{t('нет данных')}</span>
    </div>
  )
}
