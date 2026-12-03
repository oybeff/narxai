import { useState } from 'react'
import { useQueryState } from '../url.js'
import { Link } from 'react-router-dom'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { Explain, Export, PageHead, Select, Status, useApi } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'

const DIRECTION = { up: 'может толкать цену вверх', down: 'может толкать цену вниз', unclear: 'направление влияния неясно' }

/** Hypotheses from news for an unexplained rise. Never presented as a cause. */
function News({ s }) {
  const { t, pn } = useT()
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
      <h4 className="text-sm font-semibold">{t('Возможные причины')}</h4>
      {d.count === 0 ? (
        <p className="mt-1 text-sm text-muted">
          {t(d.no_news_note || 'Новостей по этому товару рядом с датой роста не найдено.')}
        </p>
      ) : (
        <ul className="mt-2 space-y-2 text-sm">
          {d.items.map((n) => (
            <li key={n.url || n.title}>
              <a className="font-medium text-cobalt underline underline-offset-4" href={n.url} target="_blank" rel="noreferrer">
                {n.title}
              </a>
              <p className="text-muted">
                {n.source}, {n.published_at}. {n.relation === 'макро' ? t('Общая новость экономики') : n.relation === 'обзор цен' ? t('Общий обзор цен') : t('Относится к товару: {n}', { n: pn(s.name) })}
                {n.direction ? `; ${t(DIRECTION[n.direction] || n.direction)}` : ''}
                {n.mechanism ? ` (${t(n.mechanism)})` : ''}.{n.verified ? ` ${t('Событие из списка экономиста.')}` : ''}
              </p>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted">{t('Новости — гипотезы для проверки, а не доказанная причина.')}</p>
    </div>
  )
}

/** Download links. They need a signal id from the backend (task H2); until then nothing is shown. */
const TYPE = {
  unexplained: ['Рост без объясняющих факторов', 'var(--c-warn)'],
  price_jump: ['Резкое изменение против истории', 'var(--c-s1)'],
  regional_outlier: ['Регион дороже своей обычной нормы', 'var(--c-crit)'],
}

function Evidence({ s }) {
  const { t } = useT()
  if (s.type === 'unexplained')
    return (
      <p>
        {t('Цена выросла на')} <b>{pct(s.change_pct)}</b> {t('за месяц. Курс, инфляция, сезон и тренд объясняют')} {pct(s.expected_pct)},{' '}
        {t('необъяснённая часть')} <b>{pct(s.unexplained_pct)}</b>.
      </p>
    )
  if (s.type === 'price_jump')
    return (
      <p>
        {fmt(s.prev_price)} → <b>{fmt(s.price)} {t('сум')}</b> ({pct(s.change_pct)}), {t('а в этот месяц обычно')} {pct(s.seasonal_norm_pct)}.{' '}
        {t('Сравнение с {n} месяцами истории.', { n: s.hist_months })}
      </p>
    )
  return (
    <p>
      {fmt(s.price)} {t('сум при медиане регионов')} {fmt(s.regions_median)}: {t('наценка')} {pct(s.premium_pct)}, {t('обычно')} {pct(s.usual_premium_pct)}.{' '}
      {t('Превышение нормы')} <b>{pct(s.excess_premium_pct)}</b>.
    </p>
  )
}

export default function Signals() {
  const { t, pn } = useT()
  const [region, setRegion] = useQueryState('region', NATIONAL)
  const [months, setMonths] = useQueryState('months', '12')
  const [type, setType] = useQueryState('type', '')
  const regions = useApi(() => get('/regions'), [])
  const st = useApi(() => get('/anomalies', { region, months }), [region, months])

  return (
    <>
      <PageHead title={t('Сигналы для проверки')} lead={t('Каждый сигнал — числа, источник и дата. Это повод для проверки специалистом, а не вывод о нарушении.')}>
        {regions.data && (
          <Select label={t('Регион')} value={region} onChange={setRegion}
            options={regions.data.map((r) => ({ value: r.region, label: t(r.region) }))} />
        )}
        <Select label={t('Период')} value={months} onChange={setMonths}
          options={[['3', '3 месяца'], ['6', '6 месяцев'], ['12', '12 месяцев'], ['24', '24 месяца']].map(([value, label]) => ({ value, label: t(label) }))} />
        <Select label={t('Тип')} value={type} onChange={setType}
          options={[{ value: '', label: t('Все типы') }, ...Object.entries(TYPE).map(([value, [label]]) => ({ value, label: t(label) }))]} />
      </PageHead>
      <Status state={st}>
        {(d) => {
          const list = d.signals.filter((s) => !type || s.type === type)
          return (
            <>
              <p className="mb-5 max-w-[80ch] text-sm text-muted">
                {t(d.disclaimer)}{' '}
                {t('Пороги: робастный z ≥ {a} для скачков и регионов, ≥ {b} для необъяснённого роста. Регионы сравниваются только на уровне «вся страна».', { a: d.thresholds.mad_z, b: d.thresholds.unexplained_z })}
              </p>
              {!list.length && <p className="py-8 text-muted">{t('За выбранный период сигналов нет. Расширьте период или смените регион.')}</p>}
              <ol className="space-y-4">
                {list.map((s) => {
                  const [label, color] = TYPE[s.type]
                  return (
                    <li key={`${s.type}-${s.product_id}-${s.region}`} className="rounded-xl border border-line bg-surface p-4 md:p-6">
                      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                        <span className="inline-flex items-center gap-2 rounded-full bg-sunken px-2.5 py-1 text-[13px] font-medium">
                          <span className="inline-block h-2 w-2 rounded-full" style={{ background: color }} />{t(label)}
                        </span>
                        <span className="text-[13px] tabular-nums text-muted">
                          {s.period}
                          {s.months_flagged > 1 ? `, ${t('держится с {d}', { d: s.first_flagged })}` : ''} · z = {fmt(s.z, 1)}
                        </span>
                      </div>
                      <h3 className="mt-3 min-w-0 break-words font-serif text-[19px] font-bold leading-snug">
                        {pn(s.name)}, {t(s.region)}
                      </h3>
                      <div className="mt-2 max-w-[75ch] text-[15px] leading-relaxed"><Evidence s={s} /></div>
                      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3 text-[13px] text-muted">
                        <span>{t('Источник')}: {s.source}</span>
                        <Link className="text-cobalt underline underline-offset-4"
                          to={`/product?pid=${s.product_id}&region=${encodeURIComponent(s.region)}`}>
                          {t('Разбор факторов и история')}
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
