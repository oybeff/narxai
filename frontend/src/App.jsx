import { lazy, Suspense } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { get } from './api.js'
import { useApi } from './components/ui.jsx'
import LangSwitch from './components/LangSwitch.jsx'
import { useT } from './i18n/index.jsx'
const Overview = lazy(() => import('./pages/Overview.jsx'))
const Monitoring = lazy(() => import('./pages/Monitoring.jsx'))
const Product = lazy(() => import('./pages/Product.jsx'))
const Signals = lazy(() => import('./pages/Signals.jsx'))
const Promo = lazy(() => import('./pages/Promo.jsx'))
const Sources = lazy(() => import('./pages/Sources.jsx'))
const Marketplaces = lazy(() => import('./pages/Marketplaces.jsx'))
const Market = lazy(() => import('./pages/Market.jsx'))
const Weekly = lazy(() => import('./pages/Weekly.jsx'))
const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))

const NAV = [
  ['/', 'Обзор'],
  ['/dashboard', 'Панель инспектора'],
  ['/monitoring', 'Мониторинг'],
  ['/product', 'Карточка товара'],
  ['/market', 'Рынок'],
  ['/weekly', 'Неделя'],
  ['/signals', 'Сигналы'],
  ['/promo', 'Проверка акций'],
  ['/marketplaces', 'Маркетплейсы'],
  ['/sources', 'Источники'],
]

export default function App() {
  const { t } = useT()
  const health = useApi(() => get('/health'), [])
  const h = health.data
  return (
    <div className="min-h-screen md:grid md:grid-cols-[232px_1fr]">
      <aside className="sticky top-0 z-20 flex flex-col gap-2 bg-cobalt px-4 py-3 text-white md:h-screen md:gap-6 md:px-5 md:py-6">
        <div className="flex items-start justify-between gap-3 md:block">
          <div>
            <p className="text-xl font-bold tracking-[-0.02em] md:text-2xl">NarxAI</p>
            <p className="mt-1 hidden text-sm text-white/70 md:block">{t('Мониторинг цен для Комитета по конкуренции')}</p>
          </div>
          <div className="md:mt-4"><LangSwitch /></div>
        </div>
        <nav className="-mx-4 flex flex-row gap-1 overflow-x-auto px-4 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden md:mx-0 md:flex-col md:overflow-visible md:px-0 md:pb-0">
          {NAV.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `shrink-0 whitespace-nowrap rounded-md px-3 py-2 text-[15px] ${isActive ? 'bg-white text-cobalt font-semibold' : 'text-white/85 hover:bg-white/10'}`
              }
            >
              {t(label)}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden text-xs leading-relaxed text-white/70 md:block">
          {h ? (
            <>
              <p>{t('Данные SIAT по {d}', { d: h.last_observation })}</p>
              <p>{t('{n} наблюдений', { n: h.rows_monthly.toLocaleString('ru-RU') })}</p>
              <p className="mt-2">
                {t('Модель объяснений')}: {h.llm.reachable ? h.llm.model : t('недоступна, работают шаблоны')}
              </p>
            </>
          ) : (
            <p>{health.error ? t('Сервер API недоступен') : t('Подключение…')}</p>
          )}
        </div>
      </aside>
      <main className="mx-auto w-full max-w-[1180px] px-4 py-6 md:px-10 md:py-8">
        <Suspense fallback={<p className="py-10 text-muted">{t('Загружаем страницу…')}</p>}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/monitoring" element={<Monitoring />} />
          <Route path="/product" element={<Product />} />
          <Route path="/market" element={<Market />} />
          <Route path="/weekly" element={<Weekly />} />
          <Route path="/signals" element={<Signals />} />
          <Route path="/marketplaces" element={<Marketplaces />} />
          <Route path="/promo" element={<Promo />} />
          <Route path="/sources" element={<Sources />} />
        </Routes>
        </Suspense>
      </main>
    </div>
  )
}
