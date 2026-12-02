import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { Explain, PageHead, Select, Status, useApi } from '../components/ui.jsx'

const DIRECTION = { up: 'может толкать цену вверх', down: 'может толкать цену вниз', unclear: 'направление влияния неясно' }

/** Hypotheses from news for an unexplained rise. Never presented as a cause. */
function News({ s }) {
  const st = useApi(
    () => get('/news/for-signal', {
      product_id: s.product_id, region: s.region === NATIONAL ? '' : s.region, period: s.period,
      direction: s.direction || ((s.unexplained_pct ?? 0) < 0 ? 'down' : 'up'),
    }),
    [s.product_id, s.region, s.period],
  )
  if (st.loading) return null
  // old server without the news module: say nothing rather than break the card
  if (st.error || st.data?.status === 'unavailable') return null
  const d = st.data
  return (
    <div className="mt-3 border-t border-line pt-3">
      <h4 className="text-sm font-semibold">Возможные причины</h4>
      {d.count === 0 ? (
        <p className="mt-1 text-sm text-muted">
          {d.no_news_note || 'Новостей по этому товару рядом с датой роста не найдено.'}
        </p>
      ) : (
        <ul className="mt-2 space-y-2 text-sm">
          {d.items.map((n) => (
            <li key={n.url || n.title}>
              <a className="font-medium text-cobalt underline underline-offset-4" href={n.url} target="_blank" rel="noreferrer">
                {n.title}
              </a>
              <p className="text-muted">
                {n.source}, {n.published_at}. {n.relation === 'макро' ? 'Общая новость экономики' : n.relation === 'обзор цен' ? 'Общий обзор цен' : `Относится к товару: ${s.name}`}
                {n.direction ? `; ${DIRECTION[n.direction] || n.direction}` : ''}
                {n.mechanism ? ` (${n.mechanism})` : ''}.{n.verified ? ' Событие из списка экономиста.' : ''}
              </p>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted">Новости — гипотезы для проверки, а не доказанная причина.</p>
    </div>
  )
}

/** Download links. They need a signal id from the backend (task H2); until then nothing is shown. */
function Export({ s }) {
  if (!s.id) return null
  const base = `/api/signals/${encodeURIComponent(s.id)}/export`
  return (
    <span className="flex items-center gap-3">
      <a className="text-cobalt underline underline-offset-4" href={`${base}?format=html`} target="_blank" rel="noreferrer">
        Скачать карточку (печать в PDF)
      </a>
      <a className="text-cobalt underline underline-offset-4" href={`${base}?format=csv`}>CSV</a>
    </span>
  )
}

const TYPE = {
  unexplained: ['Рост без объясняющих факторов', '#D9A21B'],
  price_jump: ['Резкое изменение против истории', '#1F4E8C'],
  regional_outlier: ['Регион дороже своей обычной нормы', '#A8323E'],
}

function Evidence({ s }) {
  if (s.type === 'unexplained')
    return (
      <p>
        Цена выросла на <b>{pct(s.change_pct)}</b> за месяц. Курс, инфляция, сезон и тренд объясняют {pct(s.expected_pct)},
        необъяснённая часть <b>{pct(s.unexplained_pct)}</b>.
      </p>
    )
  if (s.type === 'price_jump')
    return (
      <p>
        {fmt(s.prev_price)} → <b>{fmt(s.price)} сум</b> ({pct(s.change_pct)}), а в этот месяц обычно {pct(s.seasonal_norm_pct)}.
        Сравнение с {s.hist_months} месяцами истории.
      </p>
    )
  return (
    <p>
      {fmt(s.price)} сум при медиане регионов {fmt(s.regions_median)}: наценка {pct(s.premium_pct)}, обычно {pct(s.usual_premium_pct)}.
      Превышение нормы <b>{pct(s.excess_premium_pct)}</b>.
    </p>
  )
}

export default function Signals() {
  const [region, setRegion] = useState(NATIONAL)
  const [months, setMonths] = useState('12')
  const [type, setType] = useState('')
  const regions = useApi(() => get('/regions'), [])
  const st = useApi(() => get('/anomalies', { region, months }), [region, months])

  return (
    <>
      <PageHead title="Сигналы для проверки">
        {regions.data && (
          <Select label="Регион" value={region} onChange={setRegion}
            options={regions.data.map((r) => ({ value: r.region, label: r.region }))} />
        )}
        <Select label="Период" value={months} onChange={setMonths}
          options={[['3', '3 месяца'], ['6', '6 месяцев'], ['12', '12 месяцев'], ['24', '24 месяца']].map(([value, label]) => ({ value, label }))} />
        <Select label="Тип" value={type} onChange={setType}
          options={[{ value: '', label: 'Все типы' }, ...Object.entries(TYPE).map(([value, [label]]) => ({ value, label }))]} />
      </PageHead>
      <Status state={st}>
        {(d) => {
          const list = d.signals.filter((s) => !type || s.type === type)
          return (
            <>
              <p className="mb-5 max-w-[80ch] text-sm text-muted">
                {d.disclaimer} Пороги: робастный z ≥ {d.thresholds.mad_z} для скачков и регионов, ≥ {d.thresholds.unexplained_z} для
                необъяснённого роста. Регионы сравниваются только на уровне «вся страна».
              </p>
              {!list.length && <p className="py-8 text-muted">За выбранный период сигналов нет. Расширьте период или смените регион.</p>}
              <ol className="space-y-4">
                {list.map((s) => {
                  const [label, color] = TYPE[s.type]
                  return (
                    <li key={`${s.type}-${s.product_id}-${s.region}`} className="border-l-4 bg-white py-4 pr-4 pl-5" style={{ borderColor: color }}>
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <h3 className="min-w-0 break-words text-[17px] font-semibold">
                          {s.name}, {s.region}
                        </h3>
                        <span className="text-sm text-muted">
                          {s.period}
                          {s.months_flagged > 1 ? `, держится с ${s.first_flagged}` : ''} · z = {fmt(s.z, 1)}
                        </span>
                      </div>
                      <p className="text-sm font-medium" style={{ color }}>{label}</p>
                      <div className="mt-2 text-[15px] leading-relaxed"><Evidence s={s} /></div>
                      <div className="mt-1 flex flex-wrap items-center gap-4 text-xs text-muted">
                        <span>Источник: {s.source}</span>
                        <Link className="text-cobalt underline underline-offset-4"
                          to={`/product?pid=${s.product_id}&region=${encodeURIComponent(s.region)}`}>
                          Разбор факторов и история
                        </Link>
                        <Export s={s} />
                      </div>
                      {s.type === 'unexplained' && <News s={s} />}
                      <Explain kind={s.type} facts={s} />
                    </li>
                  )
                })}
              </ol>
            </>
          )
        }}
      </Status>
    </>
  )
}
