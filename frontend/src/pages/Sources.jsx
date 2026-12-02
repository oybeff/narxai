import { get, fmt } from '../api.js'
import { DemoBadge, PageHead, Section, Status, useApi } from '../components/ui.jsx'

const FREQ = {
  monthly: 'ежемесячно',
  daily: 'ежедневно',
  'daily→monthly': 'ежедневно, сводится к месяцу',
}

function when(ts) {
  if (!ts) return 'не выполнялся'
  const d = new Date(ts.replace(' ', 'T'))
  return Number.isNaN(d.getTime())
    ? ts
    : d.toLocaleString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function StatusMark({ status }) {
  const ok = status === 'ok'
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm font-medium ${ok ? 'text-teal' : 'text-pomegranate'}`}>
      <span aria-hidden="true">{ok ? '✓' : '✕'}</span>
      {ok ? 'Импорт прошёл' : 'Ошибка импорта'}
    </span>
  )
}

function SourceRow({ id, meta, imports }) {
  const demo = meta.kind === 'demo'
  const last = imports.reduce((a, b) => ((a?.last_import || '') > (b.last_import || '') ? a : b), null)
  const failed = imports.filter((i) => i.status !== 'ok')
  const rows = imports.reduce((s, i) => s + (i.rows || 0), 0)
  return (
    <li className="border-b border-line py-5 first:pt-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h3 className="min-w-0 break-words text-[17px] font-semibold">{meta.title}</h3>
        {demo ? <DemoBadge /> : <span className="rounded-full border border-teal px-2.5 py-0.5 text-xs font-medium text-teal">Реальные данные</span>}
      </div>
      <dl className="mt-3 grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-muted">Периодичность</dt>
          <dd className="font-medium">{FREQ[meta.frequency] || meta.frequency}</dd>
        </div>
        <div>
          <dt className="text-muted">Последний импорт</dt>
          <dd className="font-medium">{when(last?.last_import)}</dd>
        </div>
        <div>
          <dt className="text-muted">Строк загружено</dt>
          <dd className="font-medium">{imports.length ? fmt(rows) : '—'}</dd>
        </div>
        <div>
          <dt className="text-muted">Статус</dt>
          <dd>{last ? <StatusMark status={failed.length ? 'error' : last.status} /> : <span className="text-muted">нет записей в журнале</span>}</dd>
        </div>
      </dl>
      <p className="mt-3 text-sm text-muted">
        {meta.url ? (
          <>Ссылка: <a className="text-cobalt underline underline-offset-4" href={meta.url} target="_blank" rel="noreferrer">{meta.url.replace('https://', '')}</a>. </>
        ) : (
          <>Внешней ссылки нет: данные сгенерированы в проекте. </>
        )}
        {meta.license && <>Лицензия: {meta.license}.</>}
      </p>
      {demo && (
        <p className="mt-1 text-sm text-muted">
          Эти цены нельзя читать как реальный рынок: они нужны, чтобы показать работу детектора акций.
        </p>
      )}
      {failed.length > 0 && (
        <ul className="mt-3 space-y-1 rounded-md border border-pomegranate/30 bg-pomegranate/5 p-3 text-sm">
          {failed.map((f) => (
            <li key={f.source_id}>
              <b className="text-pomegranate">{f.source_id}:</b> {f.message || 'причина не указана'}.{' '}
              <span className="text-muted">Запустите импорт повторно: <code>python -m backend.app.ingest</code></span>
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

export default function Sources() {
  const src = useApi(() => get('/sources'), [])
  const health = useApi(() => get('/health'), [])
  const h = health.data

  return (
    <>
      <PageHead title="Источники данных" />
      <p className="mb-6 max-w-[70ch] text-muted">
        Откуда взяты цифры, как свежи они и всё ли загрузилось. Ряды разной периодичности не смешиваются:
        месячные цены SIAT и ежедневные цены магазинов показываются раздельно.
      </p>

      <Section title="Состояние системы">
        <Status state={health}>
          {() => (
            <dl className="grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-muted">Последнее наблюдение</dt>
                <dd className="text-lg font-semibold">{h.last_observation || 'нет данных'}</dd>
                <dd className="text-muted">SIAT, ежемесячно, {h.currency === 'UZS' ? 'сум (UZS)' : h.currency}</dd>
              </div>
              <div>
                <dt className="text-muted">Наблюдений SIAT</dt>
                <dd className="text-lg font-semibold">{fmt(h.rows_monthly)}</dd>
                <dd className="text-muted">месячные цены</dd>
              </div>
              <div>
                <dt className="text-muted">Ошибки последнего импорта</dt>
                <dd className={`text-lg font-semibold ${h.import_errors_last_run ? 'text-pomegranate' : 'text-teal'}`}>
                  {h.import_errors_last_run ? fmt(h.import_errors_last_run) : 'Нет'}
                </dd>
                <dd className="text-muted">{h.import_errors_last_run ? 'см. источники ниже' : 'все источники загрузились'}</dd>
              </div>
              <div>
                <dt className="text-muted">Модель объяснений</dt>
                <dd className={`text-lg font-semibold ${h.llm.reachable ? 'text-teal' : 'text-[#8a6100]'}`}>
                  {h.llm.reachable ? 'Доступна' : 'Недоступна'}
                </dd>
                <dd className="text-muted">
                  {h.llm.reachable ? h.llm.model : 'показываются шаблоны по тем же цифрам; сайт работает без неё'}
                </dd>
              </div>
            </dl>
          )}
        </Status>
      </Section>

      <Section title="Источники" className="mt-10" note={h?.status === 'no_data' ? 'База пуста' : undefined}>
        <Status state={src} empty={(d) => !Object.keys(d.sources).length}>
          {(d) => (
            <ul>
              {Object.entries(d.sources).map(([id, meta]) => (
                <SourceRow key={id} id={id} meta={meta} imports={d.imports.filter((i) => i.family === id)} />
              ))}
            </ul>
          )}
        </Status>
      </Section>
    </>
  )
}
