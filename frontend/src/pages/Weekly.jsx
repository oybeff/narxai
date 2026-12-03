import { useQueryState } from '../url.js'
import { SmartTable } from '../components/table.jsx'
import { fmt, pct } from '../api.js'
import { PageHead, Section, Select, SourceLine, Status } from '../components/ui.jsx'
import { useData, useName, WeekChart } from '../components/market.jsx'
import { useT } from '../i18n/index.jsx'

/** J12: NarxStat weeks. Never on one chart with the monthly SIAT series. */
export default function Weekly() {
  const { t } = useT()
  const st = useData('weekly')
  const name = useName(st.data?.names)
  const [pid, setPid] = useQueryState('pid', 'siat-017')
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
              <SmartTable name="weekly-signals" minW={820} max="max-h-[480px]" rows={d.signals}
                rowKey={(s) => `${s.canonical_id}${s.region}${s.last_week}`}
                columns={[
                  { key: 'canonical_id', label: t('Товар'), value: (s) => name(s.canonical_id), fmt: (v, s) => <>{name(v)}{s.group === 'volatile' && <span className="block text-xs text-muted">{t('сезонный товар: сигнал слабее')}</span>}</> },
                  { key: 'region', label: t('Регион'), left: true, fmt: (v, s) => <>{t(v)}<span className="block text-xs text-muted">{t(s.scope_label)}</span></> },
                  { key: 'last_week', label: t('Неделя') },
                  { key: 'price', label: t('Цена'), fmt: (v) => fmt(v) },
                  { key: 'expected', label: t('Ожидаемая'), fmt: (v) => fmt(v) },
                  { key: 'excess_pct', label: t('Превышение'), fmt: (v) => pct(v) },
                  { key: 'reason_1', label: t('Почему'), left: true, wrap: true, sort: false, fmt: (v) => t(v) },
                ]} />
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
              <SmartTable name="weekly-all" minW={820} rows={d.items} rowKey={(r) => r.canonical_id}
                isActive={(r) => r.canonical_id === pid}
                columns={[
                  { key: 'canonical_id', label: t('Товар'), value: (r) => name(r.canonical_id), fmt: (v) => (
                    <button className="text-left text-cobalt underline underline-offset-4" onClick={() => { setPid(v); window.scrollTo({ top: 0 }) }}>{name(v)}</button>
                  ) },
                  { key: 'price', label: t('Цена'), fmt: (v) => fmt(v) },
                  { key: 'week_pct', label: t('За неделю'), fmt: (v) => pct(v) },
                  { key: 'month_pct', label: t('За 4 недели'), fmt: (v) => pct(v) },
                  { key: 'year_pct', label: t('За год'), fmt: (v) => pct(v) },
                  { key: 'min_price', label: t('Дешевле всего'), fmt: (v, r) => `${t(r.min_region)}: ${fmt(v)}`, csv: (v, r) => `${t(r.min_region)}: ${v}` },
                  { key: 'max_price', label: t('Дороже всего'), fmt: (v, r) => `${t(r.max_region)}: ${fmt(v)}`, csv: (v, r) => `${t(r.max_region)}: ${v}` },
                ]} />
              <SourceLine source="NarxStat" period={d.week} frequency="еженедельно" />
            </Section>
          </>
        )}
      </Status>
    </>
  )
}
