import { useQueryState } from '../url.js'
import { SmartTable, StatusChip } from '../components/table.jsx'
import { get } from '../api.js'
import { Link } from 'react-router-dom'
import { fmt, pct } from '../api.js'
import { PageHead, Section, Select, SourceLine, Status, TwoLines, useApi } from '../components/ui.jsx'
import { useApiText, useData, useName } from '../components/market.jsx'
import { useT } from '../i18n/index.jsx'

/** J8: where production fell while the price outran other goods. */
function SupplyOverview() {
  const { t } = useT()
  const st = useData('supply')
  const name = useName(st.data?.names)
  return (
    <Section title={t('Производство и цена: последний полный год')}>
      <Status state={st} empty={(d) => !d.latest.length}>
        {(d) => (
          <>
            <SmartTable name="supply" minW={720} rows={d.latest} rowKey={(r) => r.canonical_id}
              columns={[
                { key: 'canonical_id', label: t('Товар'), value: (r) => name(r.canonical_id), fmt: (v) => <Link className="text-cobalt underline underline-offset-4" to={`/product?pid=${v}`}>{name(v)}</Link> },
                { key: 'year', label: t('Год') },
                { key: 'output_chg', label: t('Производство'), fmt: (v) => pct(v) },
                { key: 'price_chg', label: t('Цена'), fmt: (v) => pct(v) },
                { key: 'relative_price_chg', label: t('Цена к медиане товаров, п.п.'), fmt: (v) => fmt(v, 1) },
                { key: 'tight_years', label: t('Лет подряд'), value: (r) => r.tight_years ?? 0,
                  fmt: (v) => (v > 0 ? <StatusChip tone="warn">{t('{n} г. подряд', { n: v })}</StatusChip> : 0) },
              ]} />
            <p className="mt-3 max-w-[75ch] text-sm text-muted">
              {t('Отмечено: производство снизилось, а цена росла быстрее медианы товаров за тот же год. Импорт, экспорт и запасы не учтены; это повод проверить, а не вывод о причине.')}
            </p>
            <SourceLine source="SIAT" period={Math.max(...d.latest.map((r) => r.year))} frequency="ежегодно" />
          </>
        )}
      </Status>
    </Section>
  )
}

/** J9: what moved the basket, and the basket against the official food CPI. */
function Inflation() {
  const { t } = useT()
  const st = useData('inflation')
  const name = useName(st.data?.names)
  return (
    <Section title={t('Что изменило стоимость корзины за месяц')} className="mt-6">
      <Status state={st}>
        {(d) => {
          const top = d.contribution.slice(0, 10)
          const max = Math.max(...top.map((r) => Math.abs(r.contribution_pp)))
          return (
            <>
              <p className="mb-4 max-w-[75ch]">
                {t('За {p} корзина из {n} товаров изменилась на {c}. Индекс: {i} ({b} = 100).', {
                  p: d.period, n: d.items, c: pct(d.basket_change_pct, 2), i: fmt(d.index, 1), b: d.base,
                })}
              </p>
              <ul className="space-y-2">
                {top.map((r) => (
                  <li key={r.canonical_id} className="grid grid-cols-[minmax(110px,200px)_1fr_76px] items-center gap-3 text-sm">
                    <span className="truncate">{name(r.canonical_id)}</span>
                    <span className="relative h-5 bg-sunken">
                      <span className="absolute inset-y-0 left-1/2 w-px bg-muted/50" />
                      <span className="absolute inset-y-0.5 rounded-sm"
                        style={{
                          left: r.contribution_pp >= 0 ? '50%' : `${50 - (Math.abs(r.contribution_pp) / max) * 50}%`,
                          width: `${(Math.abs(r.contribution_pp) / max) * 50}%`, background: r.contribution_pp >= 0 ? 'var(--c-s2)' : 'var(--c-s3)',
                        }} />
                    </span>
                    <span className="text-right font-semibold">{r.contribution_pp > 0 ? '+' : ''}{fmt(r.contribution_pp, 2)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-sm text-muted">{t('Вклад товара, процентные пункты. Десять самых больших.')}</p>
              <h3 className="mt-6 mb-2 text-[15px] font-semibold">{t('Наша корзина и официальный ИПЦ на продукты, % за месяц')}</h3>
              <TwoLines rows={d.cpi.map((r) => ({ x: r.date.slice(0, 7), basket: r.basket, cpi: r.food_cpi }))} a="basket" b="cpi"
                labelA={t('Наша корзина')} labelB={t('ИПЦ на продукты')} unit="%" />
              <p className="mt-2 max-w-[75ch] text-sm text-muted">
                {t('Совпадение за {n} месяцев: корреляция {c}, среднее расхождение {m} п.п. Наш индекс не является официальным ИПЦ.', { n: d.months_compared, c: fmt(d.corr, 2), m: fmt(d.mae, 2) })}
              </p>
              <SourceLine source="SIAT, NarxStat" period={d.period} />
            </>
          )
        }}
      </Status>
    </Section>
  )
}

/** J9: world price against ours. */
function World() {
  const { t } = useT()
  const st = useData('world')
  const name = useName(st.data?.names)
  const [pid, setPid] = useQueryState('world', 'siat-017')
  return (
    <Section title={t('Мировая цена и наша')} className="mt-6">
      <Status state={st} empty={(d) => !d.latest.length}>
        {(d) => {
          const on = d.series[pid] ? pid : d.latest[0].canonical_id
          return (
            <>
              <div className="mb-3"><Select label={t('Товар')} value={on} onChange={setPid} options={d.latest.map((r) => ({ value: r.canonical_id, label: name(r.canonical_id) }))} /></div>
              <TwoLines rows={d.series[on].map(([x, dom, world]) => ({ x, dom, world }))} a="dom" b="world" labelA={t('Цена в Узбекистане')} labelB={t('Мировая цена в сумах')} />
              <p className="mt-1 text-sm text-muted">{t('Первый общий месяц = 100: {m}', { m: d.series[on][0][0] })}</p>
              <div className="mt-6">
                <SmartTable name="world-prices" minW={640} rows={d.latest} rowKey={(r) => r.canonical_id}
                  isActive={(r) => r.canonical_id === on} onRow={(r) => setPid(r.canonical_id)}
                  columns={[
                    { key: 'canonical_id', label: t('Товар'), value: (r) => name(r.canonical_id), fmt: (v) => name(v) },
                    { key: 'period', label: t('Месяц') },
                    { key: 'domestic_yoy_pct', label: t('У нас за год'), fmt: (v) => pct(v) },
                    { key: 'world_yoy_pct', label: t('В мире за год, в сумах'), fmt: (v) => pct(v) },
                    { key: 'gap_pp', label: t('Разница, п.п.'), fmt: (v) => fmt(v, 1) },
                  ]} />
              </div>
              <p className="mt-3 max-w-[75ch] text-sm text-muted">{t('Мировая цена биржевая, не импортная. Разница сама по себе не доказывает причину и не означает нарушения.')}</p>
              <SourceLine source="World Bank, ЦБ РУз, SIAT" period={d.latest.map((r) => r.period).sort().at(-1)} />
            </>
          )
        }}
      </Status>
    </Section>
  )
}

/** J9: neighbours (FAO FPMA, prices of the countries' statistics offices), in dollars to remove devaluation. */
function Neighbours() {
  const { t, pn } = useT()
  const tx = useApiText()
  const st = useApi(() => get('/market/neighbours/overview'), [])
  return (
    <Section title={t('Цены у соседей')} className="mt-6">
      <Status state={st} empty={(d) => !d.products?.length}>
        {(d) => (
          <>
            <SmartTable name="neighbours" minW={820} rows={d.products.map((r) => ({
              ...r, oldest: r.countries.filter((c) => c.country !== 'UZB' && c.yoy_usd_pct != null).map((c) => c.period).sort()[0] ?? null,
            }))} rowKey={(r) => r.product_id}
              columns={[
                { key: 'name', label: t('Товар'), fmt: (v) => pn(v), csv: (v) => pn(v) },
                { key: 'uz_yoy_usd_pct', label: t('Узбекистан за год, в $'), fmt: (v) => pct(v) },
                { key: 'neighbours_median_yoy_usd_pct', label: t('Соседи за год, медиана'), fmt: (v) => pct(v) },
                { key: 'gap_pp', label: t('Разница, п.п.'), fmt: (v) => fmt(v, 1) },
                { key: 'oldest', label: t('Данные соседей до'), fmt: (v) => v ?? '—' },
                { key: 'text', label: t('Вывод'), left: true, wrap: true, sort: false, fmt: (v) => tx(v), csv: (v) => tx(v) },
              ]} />
            <p className="mt-3 max-w-[75ch] text-sm text-muted">
              {t('Источник: FAO GIEWS FPMA, данные статистических служб Казахстана, Кыргызстана, Таджикистана и России. Это дополнительный источник, его нет в хранилище; часть рядов соседей старше наших.')}
            </p>
          </>
        )}
      </Status>
    </Section>
  )
}

export default function Market() {
  const { t } = useT()
  return (
    <>
      <PageHead title={t('Рынок')} lead={t('Производство, вклад товаров в корзину, официальный ИПЦ, мировые цены и цены у соседей.')} />
      <SupplyOverview />
      <Inflation />
      <World />
      <Neighbours />
    </>
  )
}
