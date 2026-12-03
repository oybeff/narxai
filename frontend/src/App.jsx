import { lazy, Suspense } from 'react'
import { Route, Routes, useLocation } from 'react-router-dom'
import Header from './components/Header.jsx'
import { useT } from './i18n/index.jsx'
const Overview = lazy(() => import('./pages/Overview.jsx'))
const OverviewHero = lazy(() => import('./pages/Overview.jsx').then((m) => ({ default: m.OverviewHero })))
const Monitoring = lazy(() => import('./pages/Monitoring.jsx'))
const Product = lazy(() => import('./pages/Product.jsx'))
const Signals = lazy(() => import('./pages/Signals.jsx'))
const Promo = lazy(() => import('./pages/Promo.jsx'))
const Sources = lazy(() => import('./pages/Sources.jsx'))
const Marketplaces = lazy(() => import('./pages/Marketplaces.jsx'))
const Market = lazy(() => import('./pages/Market.jsx'))
const Weekly = lazy(() => import('./pages/Weekly.jsx'))
const Dashboard = lazy(() => import('./pages/Dashboard.jsx'))

/** Only on paper: what was printed, from which address (filters included) and when. */
function PrintStamp() {
  const { t } = useT()
  useLocation() // re-render when the filters in the address change
  return (
    <div className="mx-auto hidden max-w-[1280px] border-b border-line px-4 pb-3 text-[12px] text-muted print:block">
      <p className="text-[16px] font-bold text-ink">Narx<span className="text-cobalt">AI</span> · {t('система мониторинга цен')}</p>
      <p>{t('Распечатано {d}', { d: new Date().toLocaleString('ru-RU') })} · {window.location.href}</p>
    </div>
  )
}

export default function App() {
  const { t } = useT()
  const home = useLocation().pathname === '/'
  return (
    // the overview sits on white under its hero; working pages keep the cool paper ground
    <div className={`min-h-screen ${home ? 'bg-surface' : ''}`}>
      <Header />
      <PrintStamp />
      {/* the overview hero runs edge to edge, outside the page column */}
      <Suspense fallback={null}>
        <Routes><Route path="/" element={<OverviewHero />} /><Route path="*" element={null} /></Routes>
      </Suspense>
      <main className="mx-auto w-full max-w-[1280px] px-4 py-6 md:px-8 md:py-8">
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
      <footer className="mx-auto max-w-[1280px] px-4 pb-10 text-[13px] text-muted md:px-8 print:pb-0 print:font-medium print:text-ink">
        {t('Сигнал требует проверки специалистом и не является выводом о нарушении закона.')}
      </footer>
    </div>
  )
}
