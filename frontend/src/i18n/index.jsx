import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { get } from '../api.js'
import UZ from './uz.js'

/**
 * Two interface languages. The Russian text in the code is the key: `t('Русский текст')` returns it as is in ru
 * and the Uzbek (Latin) translation from uz.js in uz. A string with no translation stays Russian, never blank.
 * Placeholders look like {name}.
 */
const KEY = 'narxai.lang'
export const LANGS = ['ru', 'uz']

const Ctx = createContext({ lang: 'ru', setLang: () => {}, t: (s) => s, pn: (s) => s })

function initial() {
  // ?lang=uz opens the site in that language (handy for sharing a link) and is remembered
  const asked = new URLSearchParams(window.location.search).get('lang')
  if (LANGS.includes(asked)) return asked
  try {
    const saved = localStorage.getItem(KEY)
    if (LANGS.includes(saved)) return saved
  } catch { /* storage blocked: fall back to Russian */ }
  return 'ru'
}

export function LangProvider({ children }) {
  const [lang, setLangState] = useState(initial)
  const [names, setNames] = useState({}) // product name in Russian -> name in Uzbek (the API carries both)

  useEffect(() => {
    document.documentElement.lang = lang
    document.title = lang === 'uz' ? 'NarxAI — narxlar monitoringi' : 'NarxAI — мониторинг цен'
  }, [lang])

  useEffect(() => {
    let alive = true
    get('/products')
      .then((ps) => alive && setNames(Object.fromEntries(ps.filter((p) => p.name_uz).map((p) => [p.name_ru, p.name_uz]))))
      .catch(() => {})
    return () => { alive = false }
  }, [])

  const setLang = useCallback((l) => {
    setLangState(l)
    try { localStorage.setItem(KEY, l) } catch { /* ignore */ }
  }, [])

  const value = useMemo(() => {
    const t = (s, vars) => {
      let out = lang === 'uz' ? UZ[s] ?? s : s
      if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (vars[k] === undefined || vars[k] === null ? m : vars[k]))
      return out
    }
    // product names come from the data, not from the dictionary
    const pn = (ru) => (lang === 'uz' ? names[ru] ?? ru : ru)
    return { lang, setLang, t, pn }
  }, [lang, names, setLang])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useT = () => useContext(Ctx)

const MONTHS_UZ = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']
const MONTHS_RU = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']

/** "2 декабря 2026 г., 11:23" / "2026-yil 2-dekabr, 11:23" without depending on the browser's locale data. */
export function formatWhen(d, lang) {
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  return lang === 'uz'
    ? `${d.getFullYear()}-yil ${d.getDate()}-${MONTHS_UZ[d.getMonth()]}, ${hm}`
    : `${d.getDate()} ${MONTHS_RU[d.getMonth()]} ${d.getFullYear()} г., ${hm}`
}
