import { useState } from 'react'
import { fmt, pct } from '../api.js'
import { PageHead, Section, Select, SourceLine, Status, Table, Td } from '../components/ui.jsx'
import { useData, useName, WeekChart } from '../components/market.jsx'
import { useT } from '../i18n/index.jsx'

/** J12: NarxStat weeks. Never on one chart with the monthly SIAT series. */
export default function Weekly() {
  const { t } = useT()
  const st = useData('weekly')
  const name = useName(st.data?.names)
  const [pid, setPid] = useState('siat-017')
  return (
    <>
      <PageHead title={t('Недельные цены')}>
        {st.data && (
          <Select label={t('Товар')} value={pid} onChange={setPid}
            options={st.data.items.map((r) => ({ value: r.canonical_id, label: name(r.canonical_id) }))} />
        )}
      </PageHead>
      <Status state={st} empty={(d) => !d.items.length}>
        {(d) => (
          <>
            <Section title={name(pid)} note={t('еженедельно, NarxStat')}>
              <WeekChart d={d} pid={pid} />
              <p className="mt-2 text-sm text-muted">{t('Линия: средняя по республике. Полоса: от самого дешёвого региона до самого дорогого.')}</p>
              <SourceLine source="NarxStat" period={d.week} frequency="еженедельно" />
            </Section>

            <Section title={t('Сигналы: рост сильнее, чем в других регионах')} note={t('26 недель, новые сверху')} className="mt-6">
              <Table head={[t('Товар'), t('Регион'), t('Неделя'), t('Цена'), t('Ожидаемая'), t('Превышение'), t('Почему')]}>
                {d.signals.map((s) => (
                  <tr key={`${s.canonical_id}${s.region}${s.last_week}`} className="border-b border-line">
                    <Td left>{name(s.canonical_id)}{s.group === 'volatile' && <span className="block text-xs text-muted">{t('сезонный товар: сигнал слабее')}</span>}</Td>
                    <Td>{t(s.region)}<span className="block text-xs text-muted">{t(s.scope_label)}</span></Td><Td>{s.last_week}</Td><Td>{fmt(s.price)}</Td><Td>{fmt(s.expected)}</Td><Td>{pct(s.excess_pct)}</Td>
                    <td className="px-2 py-2 text-left">{t(s.reason_1)}</td>
                  </tr>
                ))}
              </Table>
              <p className="mt-3 max-w-[75ch] text-sm text-muted">
                {t('Сигнал требует проверки и не означает нарушения. Ожидаемая цена: медиана других регионов и обычная разница за полгода.')}{' '}
                {t('«Весь рынок»: за тот же период медиана других регионов выросла хотя бы наполовину так же.')}{' '}
                {t('Проверка на искусственном росте +10% за 4 недели: найдено {a}% (простой рост за неделю: {b}%). Если цена выросла сразу везде, ложных сигналов {c}% (простой рост: {d}%). Это не точность в реальной жизни.', {
                  a: d.test.slow_boost, b: d.test.slow_simple, c: fmt(d.test.common_boost, 1), d: fmt(d.test.common_simple, 1),
                })}
              </p>
              <p className="mt-1 text-sm text-muted">{t('Проверки данных: {a} из {b} пройдено.', { a: d.checks.passed, b: d.checks.total })}</p>
            </Section>

            <Section title={t('Все товары, последняя неделя')} note={d.week} className="mt-6">
              <Table head={[t('Товар'), t('Цена'), t('За неделю'), t('За 4 недели'), t('За год'), t('Дешевле всего'), t('Дороже всего')]}>
                {d.items.map((r) => (
                  <tr key={r.canonical_id} className="border-b border-line">
                    <Td left>
                      <button className="text-left text-cobalt underline underline-offset-4" onClick={() => { setPid(r.canonical_id); window.scrollTo({ top: 0 }) }}>{name(r.canonical_id)}</button>
                    </Td>
                    <Td>{fmt(r.price)}</Td><Td>{pct(r.week_pct)}</Td><Td>{pct(r.month_pct)}</Td><Td>{pct(r.year_pct)}</Td>
                    <Td>{t(r.min_region)}: {fmt(r.min_price)}</Td><Td>{t(r.max_region)}: {fmt(r.max_price)}</Td>
                  </tr>
                ))}
              </Table>
              <SourceLine source="NarxStat" period={d.week} frequency="еженедельно" />
            </Section>
          </>
        )}
      </Status>
    </>
  )
}
