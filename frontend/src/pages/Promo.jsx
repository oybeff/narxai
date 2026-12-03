import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, fmt, pct } from '../api.js'
import { DemoBadge, Explain, Export, Legend2, PageHead, Section, Status, Verdict, useApi } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'

const RULE = {
  omnibus_gap: 'Скидка посчитана не от минимальной цены за 30 дней',
  pre_promo_hike: 'Перед акцией обычную цену подняли',
  inflated_reference: 'Зачёркнутую цену в магазине не применяли',
}

function PriceTrail({ cid, store, c }) {
  const { t } = useT()
  const sku = useApi(() => get('/sku', { canonical_id: cid }), [cid])
  return (
    <Status state={sku}>
      {(d) => {
        const rows = (d.stores[store] || []).map((r, i) => ({
          i,
          day: r.observed_at.slice(5),
          paid: r.price_uzs,
          crossed: r.regular_price_uzs,
        }))
        const idx = (date) => rows.findIndex((r) => r.day === date.slice(5))
        const label = (i) => rows[Math.round(i)]?.day ?? ''
        return (
          <div className="mt-3">
          <Legend2 items={[[t('Цена на полке'), 'var(--c-s1)'], [t('Зачёркнутая цена'), 'var(--c-s2)']]} />
          <div className="h-56">
            <ResponsiveContainer>
              <LineChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                <XAxis dataKey="i" type="number" domain={[0, rows.length - 1]} tickFormatter={label}
                  tick={{ fontSize: 11, fill: 'var(--c-muted)' }} minTickGap={30} />
                <YAxis tick={{ fontSize: 11, fill: 'var(--c-muted)' }} width={60} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
                <Tooltip labelFormatter={label} formatter={(v, n) => [`${fmt(v)} ${t('сум')}`, n === 'paid' ? t('Цена на полке') : t('Зачёркнутая цена')]} />
                <ReferenceArea x1={idx(c.promo_start)} x2={idx(c.promo_end)} fill="var(--c-neutral)" fillOpacity={0.14} />
                <Line isAnimationActive={false} dataKey="paid" stroke="var(--c-s1)" strokeWidth={2} dot={false} type="stepAfter" />
                <Line isAnimationActive={false} dataKey="crossed" stroke="var(--c-s2)" strokeWidth={2} strokeDasharray="4 3" dot={false} type="stepAfter" />
              </LineChart>
            </ResponsiveContainer>
          </div>
          </div>
        )
      }}
    </Status>
  )
}

function PromoCard({ c }) {
  const { t } = useT()
  const [open, setOpen] = useState(c.verdict !== 'ok')
  return (
    <li className="rounded-xl border border-line bg-surface p-4 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="min-w-0 break-words font-serif text-[19px] font-bold leading-snug">
          {c.name_raw} <span className="font-normal text-muted">{t('в магазине «{s}»', { s: c.store.replace('Магазин ', '') })}</span>
        </h3>
        <Verdict v={c.verdict} />
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
        <div><dt className="text-muted">{t('Обещанная скидка')}</dt><dd className="text-xl font-semibold">{fmt(c.claimed_discount_pct, 1)}%</dd></div>
        <div><dt className="text-muted">{t('Скидка от минимума за 30 дней')}</dt>
          <dd className="text-xl font-semibold">
            {fmt(c.real_discount_30_pct, 1)}%</dd></div>
        <div><dt className="text-muted">{t('Цена по акции')}</dt><dd className="text-xl font-semibold">{fmt(c.promo_price)} {t('сум')}</dd></div>
        <div><dt className="text-muted">{t('Подъём цены до акции')}</dt><dd className="text-xl font-semibold">{pct(c.pre_promo_hike_pct)}</dd></div>
      </dl>
      {c.rules.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {c.rules.map((r) => (
            <li key={r} className="flex items-baseline gap-2">
              <span aria-hidden="true" className="inline-block h-2 w-2 shrink-0 translate-y-[-1px] rounded-full bg-[var(--c-crit)]" />{t(RULE[r])}
            </li>
          ))}
        </ul>
      )}
      <button className="mt-3 text-sm text-cobalt underline underline-offset-4 print:hidden" onClick={() => setOpen(!open)}>
        {open ? t('Скрыть историю цены') : t('Показать историю цены')}
      </button>
      {open && (
        <>
          <PriceTrail cid={c.canonical_id} store={c.store} c={c} />
          <p className="text-xs text-muted">
            {t('Акция {a} – {b} (серая зона). Сплошная линия — цена на полке, пунктир — зачёркнутая «старая» цена.', { a: c.promo_start, b: c.promo_end })}
          </p>
        </>
      )}
      <Export s={c} />
      <Explain kind="promo_check" facts={c} />
    </li>
  )
}

export default function Promo() {
  const { t, pn } = useT()
  const st = useApi(() => get('/promo'), [])
  return (
    <>
      <PageHead title={t('Проверка акций и скидок')}>
        {st.data?.is_demo && <DemoBadge />}
      </PageHead>
      <Status state={st} empty={(d) => d.status !== 'ok'}>
        {(d) => (
          <>
            <p className="mb-6 max-w-[78ch] leading-relaxed">
              {t('Магазин может поднять цену за несколько недель до акции, а потом «снизить» её обратно и назвать это скидкой.')}{' '}
              {t('Правило проверки')}: {t(d.rule)}.{' '}
              {t('Цены магазинов в этой демонстрации сгенерированы. Реальные снимки цен подключаются через тот же контракт данных.')}
            </p>
            <ul className="space-y-4">
              {d.promo_checks.map((c) => <PromoCard key={`${c.store}-${c.canonical_id}-${c.promo_start}`} c={c} />)}
            </ul>

            <Section title={t('Скачки цены в одном магазине')} className="mt-6"
              note={t('рост больше 15% за неделю, когда у других магазинов цена стоит')}>
              <ul className="space-y-3">
                {d.store_spikes.map((s) => (
                  <li key={`${s.store}-${s.canonical_id}`} className="border-t border-line pt-3 text-[15px] first:border-t-0 first:pt-0">
                    <b>{pn(s.name)}</b>, {t(s.store)}, {s.date}: {fmt(s.price_before)} → <b>{fmt(s.price_after)} {t('сум')}</b> ({t('{p} за {n} дней', { p: pct(s.change_pct), n: s.window_days })}).{' '}
                    {t('У других магазинов')} {pct(s.peers_median_change_pct)}, {t('медиана')} {fmt(s.peers_price_median)} {t('сум')}.
                    <div className="mt-2"><Export s={s} /></div>
                    <Explain kind="store_spike" facts={s} />
                  </li>
                ))}
              </ul>
            </Section>

            {d.detection_metrics && (
              <p className="mt-8 text-sm text-muted">
                {t('Проверка детектора на размеченной демо-выборке: фиктивные акции найдены {a} из {b}, честные акции не задеты ({c} из {d}), скачки найдены {e} из {f}. Это проверка логики, а не точность на реальном рынке.', {
                  a: d.detection_metrics.fake_promo.detected, b: d.detection_metrics.fake_promo.true,
                  c: d.detection_metrics.fake_promo.honest_promos_cleared, d: d.detection_metrics.fake_promo.honest_total,
                  e: d.detection_metrics.store_spike.detected, f: d.detection_metrics.store_spike.true,
                })}
              </p>
            )}
          </>
        )}
      </Status>
    </>
  )
}
