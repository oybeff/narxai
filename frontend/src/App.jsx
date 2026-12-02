import { NavLink, Route, Routes } from 'react-router-dom'
import { get } from './api.js'
import { useApi } from './components/ui.jsx'
import Overview from './pages/Overview.jsx'
import Monitoring from './pages/Monitoring.jsx'
import Product from './pages/Product.jsx'
import Signals from './pages/Signals.jsx'
import Promo from './pages/Promo.jsx'

const NAV = [
  ['/', 'Обзор'],
  ['/monitoring', 'Мониторинг'],
  ['/product', 'Карточка товара'],
  ['/signals', 'Сигналы'],
  ['/promo', 'Проверка акций'],
]

export default function App() {
  const health = useApi(() => get('/health'), [])
  const h = health.data
  return (
    <div className="min-h-screen md:grid md:grid-cols-[232px_1fr]">
      <aside className="flex flex-col gap-6 bg-cobalt px-5 py-6 text-white md:sticky md:top-0 md:h-screen">
        <div>
          <p className="text-2xl font-bold tracking-[-0.02em]">NarxAI</p>
          <p className="mt-1 text-sm text-white/70">Мониторинг цен для Комитета по конкуренции</p>
        </div>
        <nav className="flex flex-row flex-wrap gap-1 md:flex-col">
          {NAV.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-[15px] ${isActive ? 'bg-white text-cobalt font-semibold' : 'text-white/85 hover:bg-white/10'}`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden text-xs leading-relaxed text-white/70 md:block">
          {h ? (
            <>
              <p>Данные SIAT по {h.last_observation}</p>
              <p>{h.rows_monthly.toLocaleString('ru-RU')} наблюдений</p>
              <p className="mt-2">
                Модель объяснений: {h.llm.reachable ? h.llm.model : 'недоступна, работают шаблоны'}
              </p>
            </>
          ) : (
            <p>{health.error ? 'Сервер API недоступен' : 'Подключение…'}</p>
          )}
        </div>
      </aside>
      <main className="mx-auto w-full max-w-[1180px] px-5 py-8 md:px-10">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/monitoring" element={<Monitoring />} />
          <Route path="/product" element={<Product />} />
          <Route path="/signals" element={<Signals />} />
          <Route path="/promo" element={<Promo />} />
        </Routes>
      </main>
    </div>
  )
}
