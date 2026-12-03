import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Header from './components/Header.jsx'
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

export default function App() {
  const { t } = useT()
  return (
    <div className="min-h-screen">
      <Header />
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
      <footer className="mx-auto max-w-[1280px] px-4 pb-10 text-[13px] text-muted md:px-8">
        {t('Сигнал требует проверки специалистом и не является выводом о нарушении закона.')}
      </footer>
    </div>
  )
}
