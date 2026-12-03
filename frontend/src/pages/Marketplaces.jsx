import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, post, fmt } from '../api.js'
import { AXIS, DemoBadge, Legend2, PageHead, Section, Status, Table, Td, useApi, Verdict } from '../components/ui.jsx'
import { useT } from '../i18n/index.jsx'
import { useApiText } from '../components/market.jsx'

// J10. The data are synthetic; real company names would read as an accusation, so every name is replaced by a letter.
const letters = (names) => Object.fromEntries([...new Set(names)].map((n, i) => [n, String.fromCharCode(65 + i)]))

const AD_VERDICT = {
  violation_risk: ['Риск нарушения: требует проверки', 'bg-pomegranate text-white'],
  incomplete: ['Раскрыто не полностью', 'bg-saffron text-ink'],
  ok: ['Требования выполнены', 'bg-teal text-white'],
  not_applicable: ['Не реклама кредита', 'bg-line'],
}
function AdVerdict({ v }) {
  const { t } = useT()
  const [label, cls] = AD_VERDICT[v] || [v, 'bg-line']
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${cls}`}>{t(label)}</span>
}

function History({ id }) {
  const { t } = useT()
  const st = useApi(() => get(`/marketplaces/offers/${id}`), [id])
  return (
    <Status state={st} empty={(d) => !d.history?.length}>
      {(d) => {
        const rows = d.history.map((h) => ({ date: h.observed_at, price: h.price_uzs, crossed: h.regular_price_uzs ?? null }))
        return (
          <>
            <Legend2 items={[[t('Цена продажи'), 'var(--c-s1)'], [t('Зачёркнутая цена'), 'var(--c-s2)']]} />
            <div className="h-64">
              <ResponsiveContainer>
                <LineChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
                  <CartesianGrid stroke="var(--c-grid)" vertical={false} />
                  <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} minTickGap={40} />
                  <YAxis tick={AXIS} tickLine={false} axisLine={false} width={72} tickFormatter={(v) => fmt(v)} domain={['auto', 'auto']} />
                  <Tooltip formatter={(v, n) => [fmt(v), n === 'price' ? t('Цена продажи') : t('Зачёркнутая цена')]} />
                  <Line isAnimationActive={false} type="stepAfter" dataKey="price" stroke="var(--c-s1)" strokeWidth={2} dot={false} />
                  <Line isAnimationActive={false} type="stepAfter" dataKey="crossed" stroke="var(--c-s2)" strokeWidth={2} strokeDasharray="4 3" dot={false} connectNulls={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </>
        )
      }}
    </Status>
  )
}

function Offers() {
  const { t } = useT()
  const st = useApi(() => get('/marketplaces/offers'), [])
  const [open, setOpen] = useState(null)
  return (
    <Section title={t('Скидки на маркетплейсах')} note={<DemoBadge />}>
      <Status state={st} empty={(d) => !d.offers?.length}>
        {(d) => {
          const mp = letters(d.offers.map((o) => o.marketplace))
          const on = open ?? d.offers[0].id
          const sel = d.offers.find((o) => o.id === on)
          return (
            <>
              <Table head={[t('Площадка'), t('Товар'), t('Цена'), t('Заявленная скидка'), t('Скидка к минимуму за 30 дней'), t('Вывод')]}>
                {d.offers.map((o) => (
                  <tr key={o.id} className={`cursor-pointer border-b border-line ${o.id === on ? 'bg-cobalt-soft' : 'hover:bg-sunken'}`}
                    onClick={() => setOpen(o.id)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setOpen(o.id)}>
                    <Td left>{t('Маркетплейс {x}', { x: mp[o.marketplace] })}</Td><Td left>{t(o.item)}</Td><Td>{fmt(o.current_price)}</Td>
                    <Td>{o.claimed_discount_pct == null ? '—' : `${fmt(o.claimed_discount_pct, 1)}%`}</Td>
                    <Td>{o.real_discount_30_pct == null ? '—' : `${fmt(o.real_discount_30_pct, 1)}%`}</Td>
                    <Td><Verdict v={o.verdict} /></Td>
                  </tr>
                ))}
              </Table>
              <h3 className="mt-6 mb-1 font-semibold">{t('Маркетплейс {x}', { x: mp[sel.marketplace] })}: {t(sel.item)}</h3>
              <p className="mb-3 text-sm text-muted">{t(sel.scenario)}</p>
              <History id={on} />
              <p className="mt-3 max-w-[75ch] text-sm text-muted">
                {t('Правило: настоящая скидка считается от самой низкой цены за 30 дней до акции (как в директиве ЕС Omnibus). Данные синтетические: названия площадок заменены буквами, выводы не относятся к реальным компаниям.')}
              </p>
            </>
          )
        }}
      </Status>
    </Section>
  )
}

function Ads() {
  const { t } = useT()
  const tx = useApiText()
  const st = useApi(() => get('/marketplaces/ads'), [])
  const [text, setText] = useState('')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  async function check() {
    setBusy(true)
    try { setRes(await post('/marketplaces/ads/check', { text })) } catch (e) { setRes({ error: e.message }) } finally { setBusy(false) }
  }
  return (
    <Section title={t('Реклама кредитов и рассрочки')} note={<DemoBadge />} className="mt-6">
      <Status state={st} empty={(d) => !d.ads?.length}>
        {(d) => {
          const adv = letters(d.ads.map((a) => a.advertiser))
          return (
            <>
              <p className="mb-3 max-w-[75ch] text-sm text-muted">{t('Проверка по закону: {l}. Предупреждение о рисках должно занимать не менее {p}% площади.', { l: d.law, p: fmt(d.min_warning_share_pct) })}</p>
              <ul className="space-y-4">
                {d.ads.map((a) => (
                  <li key={a.id} className="border-b border-line pb-4">
                    <div className="flex flex-wrap items-center gap-3"><span className="font-medium">{t('Рекламодатель {x}', { x: adv[a.advertiser] })}</span><AdVerdict v={a.verdict} /></div>
                    <p className="mt-1 max-w-[75ch] text-sm">«{a.text}»</p>
                    <ul className="mt-1 text-sm text-muted">{(a.findings || []).map((f) => <li key={f.rule}>{f.ok ? '✓' : '✗'} {tx(f.text)}</li>)}{a.note && <li>{t(a.note)}</li>}</ul>
                  </li>
                ))}
              </ul>
              <h3 className="mt-6 mb-2 font-semibold">{t('Проверить свой текст рекламы')}</h3>
              <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3}
                className="w-full max-w-[75ch] rounded-md border border-line bg-surface p-3 text-sm" placeholder={t('Вставьте текст рекламы кредита или рассрочки')} />
              <div className="mt-2">
                <button onClick={check} disabled={busy || !text.trim()}
                  className="rounded-md border border-cobalt px-3 py-1.5 text-sm font-medium text-cobalt hover:bg-cobalt-soft disabled:opacity-50">
                  {busy ? t('Проверяем…') : t('Проверить')}
                </button>
              </div>
              {res && (res.error
                ? <p className="mt-3 text-sm text-pomegranate">{t('API не отвечает')}: {res.error}</p>
                : (
                  <div className="mt-3 text-sm">
                    <AdVerdict v={res.verdict} />
                    <ul className="mt-2 text-muted">{(res.findings || []).map((f) => <li key={f.rule}>{f.ok ? '✓' : '✗'} {tx(f.text)}</li>)}</ul>
                  </div>
                ))}
              <p className="mt-4 text-xs text-muted">{t(d.disclaimer)}</p>
            </>
          )
        }}
      </Status>
    </Section>
  )
}

export default function Marketplaces() {
  const { t } = useT()
  return (
    <>
      <PageHead title={t('Маркетплейсы и реклама')} />
      <Offers />
      <Ads />
    </>
  )
}
