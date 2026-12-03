import { useEffect, useRef, useState } from 'react'
import Icon from './icons.jsx'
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
  .map((g) => {
    const pts = g.arcs.flat(2).flatMap((i) => BORDERS.arcs[i].map(([lon, lat]) => [x(lon), y(lat)]))
    const xs = pts.map((p) => p[0])
    const ys = pts.map((p) => p[1])
    return {
      region: g.id,
      d: g.arcs.flat(2).map((i) => `M${BORDERS.arcs[i].map(([lon, lat]) => `${x(lon).toFixed(1)},${y(lat).toFixed(1)}`).join('L')}Z`).join(''),
      box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)],
    }
  })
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

const FULL = [0, 0, W, H]
const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** The view box that frames one region with some air around it, in the map's own proportions. */
function fit(region, aside = false) {
  const s = SHAPES.find((r) => r.region === region)
  if (!s) return FULL
  const [x0, y0, x1, y1] = s.box
  let bw = Math.max((x1 - x0) * 1.5, W * 0.24)
  let bh = Math.max((y1 - y0) * 1.5, H * 0.24)
  if (bw / bh > W / H) bh = (bw * H) / W
  else bw = (bh * W) / H
  // with the card on the left, the region sits right of centre so the card does not cover it
  const shift = aside ? bw * 0.22 : 0
  return [(x0 + x1) / 2 - bw / 2 - shift, (y0 + y1) / 2 - bh / 2, bw, bh]
}

/** Glide the view box to a target (ease in-out, ~0.7 s); instant when the user asked for less motion. */
function useViewBox(target) {
  const [vb, setVb] = useState(target)
  const cur = useRef(target)
  const key = target.join(',')
  useEffect(() => {
    const from = cur.current
    if (reduced()) { cur.current = target; setVb(target); return undefined }
    const t0 = performance.now()
    let raf
    const step = (now) => {
      const k = Math.min(1, (now - t0) / 700)
      const e = k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2
      const v = from.map((f, i) => f + (target[i] - f) * e)
      cur.current = v
      setVb(v)
      if (k < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return vb
}

/**
 * points: [{ region, ... }]; fill(point) -> colour; label(point) -> number text; tip(point) -> hover text.
 * Regions without a point are drawn as "no data", never coloured.
 * zoom: a region name -> the map glides to it, the others step back, `detail` opens beside it.
 * Colours change with a short transition, so playing frames reads as motion, not flicker.
 */
export default function UzMap({ points, fill, label, tip, onPick, picked, t, ariaLabel, zoom, detail, onReset }) {
  const byName = Object.fromEntries(points.map((p) => [p.region, p]))
  const short = (region) => t(region).replace(' область', '').replace('Республика ', '').replace(' viloyati', '').replace(' Respublikasi', '')
  const ref = useRef(null)
  const [w, setW] = useState(W)
  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width || W))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const zoomed = Boolean(zoom && SHAPES.some((s) => s.region === zoom))
  const aside = Boolean(detail) && w >= 520
  const vb = useViewBox(zoomed ? fit(zoom, aside) : FULL)
  // labels keep their size on screen (~13.5 / 10.5 px) at any width and zoom; below 480 px they would
  // collide, so only the zoomed region keeps its label and the Таблица view carries the numbers
  const k = vb[2] / w
  const big = 13.5 * k
  const small = 10.5 * k
  const labelled = points.filter((p) => LABEL_AT[p.region] && (zoomed ? p.region === zoom : w >= 480))
  return (
    <div className="relative">
      <svg ref={ref} viewBox={vb.map((v) => v.toFixed(2)).join(' ')} className="w-full" role="img" aria-label={ariaLabel}>
        {SHAPES.map(({ region, d, box }) => {
          const p = byName[region]
          const interactive = Boolean(onPick)
          const away = zoomed && region !== zoom
          return (
            <g key={region} tabIndex={interactive ? 0 : undefined} role={interactive ? 'button' : undefined}
              aria-label={interactive ? (p ? tip(p) : t(region)) : undefined}
              className={`map-region ${interactive ? 'cursor-pointer' : ''}`}
              style={{ animationDelay: `${Math.round((box[0] / W) * 520)}ms` }}
              onClick={interactive ? () => onPick(region) : undefined}
              onKeyDown={interactive ? (e) => e.key === 'Enter' && onPick(region) : undefined}>
              <title>{p ? tip(p) : `${t(region)}: ${t('нет данных')}`}</title>
              <path d={d} stroke="var(--c-surface)" strokeWidth="1.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke"
                style={{ fill: p ? fill(p) : 'var(--c-grid)', opacity: away ? 0.28 : 1, transition: 'fill 450ms ease, opacity 500ms ease' }} />
            </g>
          )
        })}
        {/* outline of the chosen region and the labels go on top and let clicks through */}
        <g pointerEvents="none">
          {SHAPES.filter((s) => s.region === (zoomed ? zoom : picked)).map((s) => (
            <path key={s.region} d={s.d} fill="none" stroke="var(--c-ink)" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          ))}
          {labelled.map((p) => {
            const [lon, lat] = zoomed && LEADER_TO[p.region] ? LEADER_TO[p.region] : LABEL_AT[p.region]
            const to = !zoomed && LEADER_TO[p.region]
            const from = to && y(lat) + (to[1] < lat ? small * 1.5 : -big)
            return (
              <g key={p.region} textAnchor="middle" fill="var(--c-ink)" stroke="var(--c-surface)" strokeWidth={3 * k} strokeLinejoin="round" style={{ paintOrder: 'stroke' }}>
                {to && <line x1={x(lon)} y1={from} x2={x(to[0])} y2={y(to[1])} stroke="var(--c-muted)" strokeWidth="1" vectorEffect="non-scaling-stroke" />}
                <text x={x(lon)} y={y(lat)} fontSize={big} fontWeight="700">{label(p)}</text>
                <text x={x(lon)} y={y(lat) + small * 1.2} fontSize={small}>{short(p.region)}</text>
              </g>
            )
          })}
        </g>
      </svg>
      {zoomed && (detail || onReset) && (
        <div className={`map-detail rounded-xl ${aside ? 'absolute left-0 top-0 w-[min(280px,100%)]' : 'mt-3'} border border-line bg-surface/95 p-4 shadow-[0_12px_32px_-14px_rgb(15_25_40/0.35)] backdrop-blur-sm`}>
          {detail}
          {onReset && (
            <button type="button" onClick={onReset}
              className="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-line px-2.5 text-[13px] font-medium hover:bg-sunken">
              <Icon name="arrow" size={14} className="rotate-180" />{t('Вся страна')}
            </button>
          )}
        </div>
      )}
      {!zoomed && w < 480 && <p className="mt-1 text-xs text-muted">{t('Цифры по регионам — во вкладке «Таблица».')}</p>}
    </div>
  )
}

/**
 * Play the map through time: ▶ / ❚❚, a slider over the frames, the frame shown in words.
 * Starts on the last frame (today), so the default view is the static map everyone knows.
 */
export function MapPlayer({ frames, at, setAt, t, speed = 750 }) {
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return undefined
    const id = setInterval(() => setAt((i) => {
      if (i >= frames.length - 1) { setPlaying(false); return i }
      return i + 1
    }), speed)
    return () => clearInterval(id)
  }, [playing, frames.length, setAt, speed])
  const toggle = () => {
    if (!playing && at >= frames.length - 1) setAt(0)
    setPlaying((p) => !p)
  }
  return (
    <div className="mt-3 flex items-center gap-3">
      <button type="button" onClick={toggle} aria-pressed={playing}
        className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-cobalt text-accent-ink hover:opacity-90">
        <Icon name={playing ? 'pause' : 'play'} size={16} label={playing ? t('Пауза') : t('Проиграть по времени')} />
      </button>
      <div className="min-w-0 flex-1">
        <input type="range" min="0" max={frames.length - 1} value={at} aria-label={t('Период на карте')}
          aria-valuetext={frames[at]}
          onChange={(e) => { setPlaying(false); setAt(Number(e.target.value)) }}
          className="w-full accent-[var(--c-accent)]" />
        <div className="flex justify-between text-[12px] tabular-nums text-muted">
          <span>{frames[0]}</span>
          <span className="font-semibold text-ink">{frames[at]}</span>
          <span>{frames.at(-1)}</span>
        </div>
      </div>
    </div>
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
