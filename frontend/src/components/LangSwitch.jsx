import { LANGS, useT } from '../i18n/index.jsx'

function Flag({ lang }) {
  const common = { width: 18, height: 12, viewBox: '0 0 24 16', 'aria-hidden': true, className: 'shrink-0 rounded-[2px]' }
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

/** Segmented RU | UZ with flags, in the header. */
export default function LangSwitch() {
  const { lang, setLang } = useT()
  return (
    <div className="flex h-8 items-center rounded-md border border-line bg-surface p-0.5" role="group" aria-label="Язык / Til">
      {LANGS.map((l) => {
        const on = l === lang
        return (
          <button
            key={l}
            type="button"
            aria-pressed={on}
            lang={l}
            onClick={() => setLang(l)}
            className={`flex h-full items-center gap-1.5 rounded-[5px] px-2 text-[13px] font-semibold transition-colors duration-150 ${on ? 'bg-cobalt-soft text-cobalt' : 'text-muted hover:text-ink'}`}
          >
            <Flag lang={l} />
            {l.toUpperCase()}
          </button>
        )
      })}
    </div>
  )
}
