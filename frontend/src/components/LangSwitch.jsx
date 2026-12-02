import { LANGS, useT } from '../i18n/index.jsx'

function Flag({ lang }) {
  const common = { width: 22, height: 15, viewBox: '0 0 24 16', 'aria-hidden': true, className: 'shrink-0 rounded-[2px]' }
  if (lang === 'ru')
    return (
      <svg {...common}>
        <rect width="24" height="5.34" fill="#fff" />
        <rect y="5.33" width="24" height="5.34" fill="#0039A6" />
        <rect y="10.66" width="24" height="5.34" fill="#D52B1E" />
      </svg>
    )
  return (
    <svg {...common}>
      <rect width="24" height="5.3" fill="#0099B5" />
      <rect y="5.3" width="24" height="0.6" fill="#CE1126" />
      <rect y="5.9" width="24" height="4.2" fill="#fff" />
      <rect y="10.1" width="24" height="0.6" fill="#CE1126" />
      <rect y="10.7" width="24" height="5.3" fill="#1EB53A" />
      <circle cx="4.2" cy="2.7" r="1.9" fill="#fff" />
      <circle cx="4.9" cy="2.7" r="1.6" fill="#0099B5" />
      {[[8, 1.3], [10.2, 1.3], [12.4, 1.3], [9.1, 3.1], [11.3, 3.1], [10.2, 4.5]].map(([x, y]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r="0.5" fill="#fff" />
      ))}
    </svg>
  )
}

const NAME = { ru: 'Русский', uz: "O'zbekcha" }

/** Two buttons, flag first. Short code on phones, full name in the sidebar. */
export default function LangSwitch() {
  const { lang, setLang } = useT()
  return (
    <div className="flex gap-1 md:flex-col" role="group" aria-label="Язык / Til">
      {LANGS.map((l) => {
        const on = l === lang
        return (
          <button
            key={l}
            type="button"
            aria-pressed={on}
            lang={l}
            onClick={() => setLang(l)}
            className={`flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm ${on ? 'bg-white font-semibold text-cobalt' : 'text-white/85 hover:bg-white/10'}`}
          >
            <Flag lang={l} />
            <span className="md:hidden">{l.toUpperCase()}</span>
            <span className="hidden md:inline">{NAME[l]}</span>
          </button>
        )
      })}
    </div>
  )
}
