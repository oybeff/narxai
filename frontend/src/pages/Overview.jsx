import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from 'recharts'
import { get, NATIONAL, fmt, pct } from '../api.js'
import { PageHead, Section, Select, SourceLine, Status, useApi } from '../components/ui.jsx'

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

export default function Overview() {
  const narrow = useNarrow()
  const [region, setRegion] = useState(NATIONAL)
  const regions = useApi(() => get('/regions'), [])
  const index = useApi(() => get('/index', { region }), [region])
  const byRegion = useApi(() => get('/index/regions', { months: 12 }), [])
  const signals = useApi(() => get('/anomalies', { months: 3 }), [])
  const info = useApi(() => get('/factors/info'), [])

  return (
    <>
      <PageHead title="Индекс цен продуктовой корзины">
        {regions.data && (
          <Select
            label="Регион"
            value={region}
            onChange={setRegion}
            options={regions.data.map((r) => ({ value: r.region, label: r.region }))}
          />
        )}
      </PageHead>

      <Status state={index} empty={(d) => d.status === 'unavailable'}>
        {(d) => (
          <div className="mb-10 grid gap-8 lg:grid-cols-[1fr_260px]">
            <div>
              <div className="h-72">
                <ResponsiveContainer>
                  <LineChart data={d.series} margin={{ left: 0, right: 8, top: 8 }}>
                    <CartesianGrid stroke="#DCE2E9" vertical={false} />
                    <XAxis dataKey="period" tick={{ fontSize: 12, fill: '#5B6878' }} minTickGap={40} />
                    <YAxis tick={{ fontSize: 12, fill: '#5B6878' }} domain={['auto', 'auto']} width={44} />
                    <Tooltip formatter={(v) => [fmt(v, 1), 'Индекс']} />
                    <Line isAnimationActive={false} dataKey="index" stroke="#1F4E8C" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <SourceLine source="SIAT, средние цены на дехканских рынках" period={d.last.period} />
              <p className="mt-1 max-w-[70ch] text-xs text-muted">{d.note}</p>
            </div>
            <dl className="grid content-start gap-5">
              <div>
                <dt className="text-sm text-muted">Индекс на {d.last.period}</dt>
                <dd className="text-3xl font-semibold md:text-4xl">{fmt(d.last.index, 1)}</dd>
                <dd className="text-sm text-muted">база {d.base_period} = 100</dd>
              </div>
              <div>
                <dt className="text-sm text-muted">За 12 месяцев</dt>
                <dd className="text-2xl font-semibold">{pct(d.yoy_pct)}</dd>
              </div>
              <div>
                <dt className="text-sm text-muted">Покрытие корзины</dt>
                <dd className="text-2xl font-semibold">{fmt(d.last.coverage * 100)}%</dd>
                <dd className="text-sm text-muted">{d.last.n_items} из {d.basket.length} товаров</dd>
              </div>
            </dl>
          </div>
        )}
      </Status>

      <div className="grid gap-10 lg:grid-cols-2">
        <Section title="Где корзина подорожала сильнее" note="изменение за 12 месяцев">
          <Status state={byRegion} empty={(d) => !d.length}>
            {(d) => (
              <div className="h-[420px]">
                <ResponsiveContainer>
                  <BarChart data={d} layout="vertical" margin={{ left: 8, right: 24 }}>
                    <XAxis type="number" tick={{ fontSize: 12, fill: '#5B6878' }} unit="%" />
                    <YAxis type="category" dataKey="region" width={narrow ? 104 : 170} tick={{ fontSize: narrow ? 11 : 12, fill: '#14202E' }} interval={0} />
                    <Tooltip formatter={(v) => [pct(v), 'Рост корзины']} />
                    <Bar isAnimationActive={false} dataKey="change_pct" radius={[0, 3, 3, 0]}>
                      {d.map((r) => (
                        <Cell key={r.region} fill={r.region === NATIONAL ? '#14202E' : '#1F4E8C'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Status>
        </Section>

        <Section title="Сигналы за последние 3 месяца">
          <Status state={signals}>
            {(d) => (
              <>
                <p className="text-5xl font-semibold">{d.count}</p>
                <p className="mt-1 max-w-[52ch] text-muted">
                  эпизодов, где рост цены не объясняется курсом, общей инфляцией и сезоном, или регион ушёл выше своей
                  обычной наценки.
                </p>
                <Link to="/signals" className="mt-4 inline-block font-medium text-cobalt underline underline-offset-4">
                  Открыть сигналы
                </Link>
                <p className="mt-6 text-sm text-muted">{d.disclaimer}</p>
              </>
            )}
          </Status>
        </Section>
      </div>

      <Section title="Зачем это специалисту и людям" className="mt-10">
        <Status state={info}>
          {(d) => (
            <div className="grid gap-6 md:grid-cols-3">
              {[['Комитету', d.value.committee], ['Покупателям', d.value.citizens], ['Честному бизнесу', d.value.business]].map(
                ([t, items]) => (
                  <div key={t}>
                    <h3 className="mb-2 font-semibold">{t}</h3>
                    <ul className="space-y-2 text-sm leading-relaxed text-ink/85">
                      {items.map((x) => (
                        <li key={x}>{x}</li>
                      ))}
                    </ul>
                  </div>
                ),
              )}
            </div>
          )}
        </Status>
      </Section>
    </>
  )
}
