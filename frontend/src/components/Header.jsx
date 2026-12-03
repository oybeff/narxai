import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { get, fmt } from '../api.js'
import { useT } from '../i18n/index.jsx'
import { useTheme } from '../theme.js'
import Icon from './icons.jsx'
import LangSwitch from './LangSwitch.jsx'
import { useApi } from './ui.jsx'

/**
 * Menu in the order of an inspector's day: what to check (panel, signals), one product in depth,
 * then the price context and the discount checks. Everyday pages are one click; only reference
 * pages sit in the two dropdowns, and each dropdown name says what is inside.
 */
export const NAV = [
  ['Обзор', '/'],
  ['Панель инспектора', '/dashboard'],
  ['Сигналы', '/signals'],
  ['Карточка товара', '/product'],
  ['Цены и рынок', [
    ['/monitoring', 'Цены по регионам', 'ежемесячные цены SIAT: сравнение регионов'],
    ['/weekly', 'Недельные цены', 'NarxStat: последняя неделя по всем товарам'],
    ['/market', 'Рынок', 'производство, вклад в корзину, ИПЦ, мировые цены, соседи'],
  ]],
  ['Скидки и реклама', [
    ['/promo', 'Проверка акций', 'скидка магазина против истории цены'],
    ['/marketplaces', 'Маркетплейсы', 'скидки на маркетплейсах и реклама рассрочки'],
  ]],
  ['Источники', '/sources'],
]

function useOutside(ref, onOut) {
  useEffect(() => {
    const f = (e) => ref.current && !ref.current.contains(e.target) && onOut()
    document.addEventListener('pointerdown', f)
    return () => document.removeEventListener('pointerdown', f)
  }, [ref, onOut])
}

const linkCls = (active) =>
  `flex h-9 items-center gap-1 whitespace-nowrap rounded-md px-2.5 text-[15px] transition-colors duration-150 ${
    active ? 'bg-cobalt-soft font-semibold text-cobalt' : 'text-ink/80 hover:bg-sunken hover:text-ink'}`

function Group({ label, items, open, setOpen }) {
  const { t } = useT()
  const { pathname } = useLocation()
  const active = items.some(([to]) => pathname.startsWith(to))
  const ref = useRef(null)
  const isOpen = open === label
  useOutside(ref, () => isOpen && setOpen(null))
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-expanded={isOpen} aria-haspopup="true" onClick={() => setOpen(isOpen ? null : label)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(null)} className={linkCls(active)}>
        {t(label)}
        <Icon name="chevron" size={15} className={`text-muted transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
      </button>
      {isOpen && (
        <div className="absolute left-0 top-[calc(100%+8px)] z-40 w-[320px] rounded-xl border border-line bg-surface p-1.5 shadow-[0_12px_32px_-12px_rgb(15_25_40/0.28)]"
          onKeyDown={(e) => e.key === 'Escape' && setOpen(null)}>
          {items.map(([to, name, note]) => (
            <NavLink key={to} to={to} onClick={() => setOpen(null)}
              className={({ isActive }) => `block rounded-lg px-3 py-2.5 ${isActive ? 'bg-cobalt-soft' : 'hover:bg-sunken'}`}>
              {({ isActive }) => (
                <>
                  <span className={`block text-[15px] ${isActive ? 'font-semibold text-cobalt' : 'font-medium'}`}>{t(name)}</span>
                  <span className="mt-0.5 block text-[13px] leading-snug text-muted">{t(note)}</span>
                </>
              )}
            </NavLink>
          ))}
        </div>
      )}
    </div>
  )
}

/** Product search: Russian or Uzbek name, arrows + Enter, opens the product card. */
function Search() {
  const { t, pn } = useT()
  const nav = useNavigate()
  const products = useApi(() => get('/products'), [])
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const ref = useRef(null)
  useOutside(ref, () => setOpen(false))
  const hits = useMemo(() => {
    const s = q.trim().toLowerCase()
    if (!s || !products.data) return []
    return products.data
      .filter((p) => `${p.name_ru} ${p.name_uz ?? ''}`.toLowerCase().includes(s))
      .slice(0, 8)
  }, [q, products.data])
  const go = (p) => { nav(`/product?pid=${p.product_id}`); setQ(''); setOpen(false) }
  return (
    <div ref={ref} className="relative w-full max-w-[480px]">
      <label className="flex h-10 items-center gap-2.5 rounded-lg border border-line bg-surface px-3 text-muted focus-within:border-cobalt">
        <Icon name="search" />
        <span className="sr-only">{t('Найти товар')}</span>
        <input value={q} placeholder={t('Найти товар: мука, говядина, лук…')}
          onChange={(e) => { setQ(e.target.value); setOpen(true); setAt(0) }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setAt((i) => Math.min(i + 1, hits.length - 1)) }
            if (e.key === 'ArrowUp') { e.preventDefault(); setAt((i) => Math.max(i - 1, 0)) }
            if (e.key === 'Enter' && hits[at]) go(hits[at])
            if (e.key === 'Escape') setOpen(false)
          }}
          role="combobox" aria-expanded={open && hits.length > 0} aria-controls="search-hits"
          className="h-full w-full min-w-0 bg-transparent text-[15px] text-ink outline-none placeholder:text-muted" />
      </label>
      {open && q.trim() && (
        <ul id="search-hits" role="listbox" className="absolute inset-x-0 top-[calc(100%+6px)] z-40 max-h-80 overflow-auto rounded-xl border border-line bg-surface p-1.5 shadow-[0_12px_32px_-12px_rgb(15_25_40/0.28)]">
          {hits.length === 0 && <li className="px-3 py-2.5 text-sm text-muted">{t('Такого товара нет в корзине SIAT. Попробуйте другое слово.')}</li>}
          {hits.map((p, i) => (
            <li key={p.product_id} role="option" aria-selected={i === at}>
              <button type="button" onMouseEnter={() => setAt(i)} onClick={() => go(p)}
                className={`flex w-full items-baseline justify-between gap-3 rounded-lg px-3 py-2 text-left ${i === at ? 'bg-cobalt-soft' : ''}`}>
                <span className="text-[15px]">{pn(p.name_ru)}</span>
                {p.unit_label && <span className="shrink-0 text-xs text-muted">{t(p.unit_label)}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ThemeToggle() {
  const { t } = useT()
  const [theme, toggle] = useTheme()
  const dark = theme === 'dark'
  return (
    <button type="button" onClick={toggle} aria-pressed={dark} title={dark ? t('Светлая тема') : t('Тёмная тема')}
      className="grid h-9 w-9 place-items-center rounded-md border border-line text-ink/80 hover:bg-sunken hover:text-ink">
      <Icon name={dark ? 'sun' : 'moon'} label={dark ? t('Светлая тема') : t('Тёмная тема')} />
    </button>
  )
}

function Freshness() {
  const { t } = useT()
  const health = useApi(() => get('/health'), [])
  const h = health.data
  if (!h) return <p className="text-[13px] text-muted">{health.error ? t('Сервер API недоступен') : t('Подключение…')}</p>
  const llm = h.llm.reachable
  return (
    <p className="flex items-center gap-x-4 whitespace-nowrap text-[13px] text-muted">
      <span title={t('{n} наблюдений', { n: fmt(h.rows_monthly) })}>{t('Данные SIAT по {d}', { d: h.last_observation })}</span>
      <span className="flex items-center gap-1.5" title={llm ? `${t('Модель объяснений')}: ${h.llm.model}` : t('недоступна, работают шаблоны')}>
        <span className={`inline-block h-2 w-2 rounded-full ${llm ? 'bg-[var(--c-ok)]' : 'bg-[var(--c-neutral)]'}`} />
        {llm ? t('Объяснения: ИИ') : t('Объяснения: шаблоны')}
      </span>
    </p>
  )
}

export default function Header() {
  const { t } = useT()
  const [open, setOpen] = useState(null)
  const [mobile, setMobile] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => { setOpen(null); setMobile(false) }, [pathname])
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur-sm print:hidden">
      <div className="mx-auto flex h-16 max-w-[1280px] items-center gap-5 px-4 md:px-8">
        <Link to="/" className="text-[22px] font-bold tracking-[-0.03em]" aria-label="NarxAI">
          Narx<span className="text-cobalt">AI</span>
        </Link>
        <nav className="hidden items-center gap-0.5 xl:flex" aria-label={t('Разделы')}>
          {NAV.map(([label, v]) =>
            Array.isArray(v)
              ? <Group key={label} label={label} items={v} open={open} setOpen={setOpen} />
              : <NavLink key={label} to={v} end={v === '/'} className={({ isActive }) => linkCls(isActive)}>{t(label)}</NavLink>,
          )}
        </nav>
        {/* on wide screens language and theme sit in the second row, so the sections never overflow */}
        <div className="ml-auto flex items-center gap-2 xl:hidden">
          <LangSwitch />
          <ThemeToggle />
          <button type="button" onClick={() => setMobile((m) => !m)} aria-expanded={mobile}
            className="grid h-9 w-9 place-items-center rounded-md border border-line xl:hidden">
            <Icon name={mobile ? 'close' : 'menu'} label={t('Меню')} />
          </button>
        </div>
      </div>
      {mobile && (
        <nav className="max-h-[70vh] overflow-auto border-t border-line px-4 py-3 xl:hidden" aria-label={t('Разделы')}>
          {NAV.map(([label, v]) => (
            <div key={label} className="py-1">
              {Array.isArray(v) ? (
                <>
                  <p className="px-3 pt-2 pb-1 text-[13px] font-semibold text-muted">{t(label)}</p>
                  {v.map(([to, name]) => (
                    <NavLink key={to} to={to} className={({ isActive }) => `${linkCls(isActive)} h-10`}>{t(name)}</NavLink>
                  ))}
                </>
              ) : (
                <NavLink to={v} end={v === '/'} className={({ isActive }) => `${linkCls(isActive)} h-10`}>{t(label)}</NavLink>
              )}
            </div>
          ))}
        </nav>
      )}
      <div className="border-t border-line bg-paper/60">
        <div className="mx-auto flex max-w-[1280px] flex-col gap-2 px-4 py-2.5 md:flex-row md:items-center md:justify-between md:px-8">
          <Search />
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 md:flex-nowrap">
            <Freshness />
            <div className="hidden items-center gap-2 xl:flex">
              <LangSwitch />
              <ThemeToggle />
            </div>
          </div>
        </div>
      </div>
    </header>
  )
}
