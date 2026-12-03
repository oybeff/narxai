---
name: NarxAI
description: Market console for price inspectors, built like a statistics publication.
colors:
  accent-ultramarine: "#1F56C9"
  accent-ink: "#FFFFFF"
  accent-soft: "#E8EFFC"
  paper-cool: "#F3F5F8"
  surface-white: "#FFFFFF"
  sunken: "#EEF1F5"
  ink: "#111C2B"
  muted-slate: "#566375"
  hairline: "#DFE4EB"
  grid: "#E9EDF2"
  series-1-ultramarine: "#1F56C9"
  series-2-burnt-orange: "#C2620F"
  series-3-teal: "#00897A"
  status-warn-saffron: "#B98208"
  status-warn-ink: "#7A5605"
  status-crit-pomegranate: "#B3303D"
  status-ok-green: "#1E7F4F"
  status-neutral: "#8A97A8"
  seq-q1: "#DCE9FC"
  seq-q2: "#B6D5F8"
  seq-q3: "#84B9F3"
  seq-q4: "#519CED"
  seq-q5: "#2370CD"
  seq-q6: "#1757AC"
  seq-q7: "#0E3D7E"
typography:
  headline:
    fontFamily: "Onest, system-ui, sans-serif"
    fontSize: "32px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.025em"
  title:
    fontFamily: "PT Serif, Georgia, serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.375
    letterSpacing: "-0.01em"
  figure:
    fontFamily: "Onest, system-ui, sans-serif"
    fontSize: "32px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.02em"
    fontFeature: "\"tnum\" 1"
  body:
    fontFamily: "Onest, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.625
    fontFeature: "\"tnum\" 1"
  label:
    fontFamily: "Onest, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.4
  caption:
    fontFamily: "Onest, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.4
rounded:
  sm: "6px"
  md: "8px"
  lg: "12px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
components:
  exhibit-panel:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "24px"
  view-tab:
    textColor: "{colors.muted-slate}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    height: "32px"
    padding: "0 12px"
  view-tab-selected:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-ultramarine}"
  nav-link:
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "36px"
    padding: "0 12px"
  nav-link-active:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-ultramarine}"
  button-outline:
    textColor: "{colors.accent-ultramarine}"
    rounded: "{rounded.md}"
    height: "36px"
    padding: "0 14px"
  button-outline-hover:
    backgroundColor: "{colors.accent-soft}"
  input-search:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "0 12px"
  select:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "0 12px"
  demo-badge:
    textColor: "{colors.status-warn-ink}"
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    padding: "2px 10px"
---

# Design System: NarxAI

## Overview

**Creative North Star: "The Statistical Bulletin"**

NarxAI is an inspector's market console that reads like a statistics publication. Every chart is a self-contained exhibit with a serif title, view tabs that switch it in place, and a source line underneath; it is never a decorated dashboard tile. The ground is cool paper, panels are white with hairline borders, and one ultramarine accent carries every action and selection. Density is moderate: a desktop office tool demoed live, so figures are large and calm and the inspector's next step is obvious within seconds.

The system refuses the left-sidebar admin template and the row of four floating KPI cards. Navigation is a sticky top bar with grouped menus; key figures sit in one joined strip. Colour is restrained: neutrals do the work, the accent marks what you can act on, and status colours appear only on signals, always next to a word.

Light is the default theme. Dark is a separately selected palette (lifted accent, deeper ground, inverted sequential ramp), not an automatic inversion.

**Key Characteristics:**
- Cool paper ground, white exhibit panels, 1px hairlines, 12px panel radius.
- One accent (ultramarine) for action and selection only.
- PT Serif bold for panel and exhibit titles; Onest for everything else, tabular figures on.
- Charts as exhibits: title, subtitle, view tabs, source footer.
- Signals are evidence plus "требует проверки", never a verdict.

## Colors

A Restrained strategy: cool neutrals, one ultramarine accent, a validated three-series chart palette, a one-hue sequential ramp, and status colours reserved for signal state.

### Primary
- **Ultramarine** (accent-ultramarine): links, active nav item, selected view tab, focus ring, caret, search focus border, outline buttons. On dark it lifts to #6F9DF2 with dark ink on top.
- **Ultramarine Wash** (accent-soft): fill behind the selected tab, active nav item, highlighted search hit, and the LLM explanation panel.

### Neutral
- **Cool Paper** (paper-cool): page ground, and the search/freshness row under the top bar.
- **Exhibit White** (surface-white): every panel, stat strip, menu, input and tooltip.
- **Sunken Slate** (sunken): table headers, hover fill on menu items, loading skeletons.
- **Ink** (ink): body text and figures. **Muted Slate** (muted-slate): subtitles, labels, axis ticks, source lines.
- **Hairline** (hairline): every border and divider. **Grid** (grid): horizontal chart gridlines only.

### Chart series and magnitude
- **Series 1-3** (ultramarine, burnt orange, teal): categorical lines, validated with the dataviz palette validator for both themes. Use in this order; a fourth series means rethinking the chart.
- **Sequential blue q1-q7**: map fills and any magnitude encoding. One hue, light to dark; the dark theme runs dark to light.

### Status
- **Saffron** (status-warn-saffron, with status-warn-ink for text), **Pomegranate** (status-crit-pomegranate), **Green** (status-ok-green), **Neutral grey** (status-neutral): signal level ("Наблюдать", "Проверить первым"), unexplained residuals, LLM availability, demo badge.

### Named Rules
**The One Voice Rule.** Ultramarine means "you can act here" or "this is selected". It is never decoration, never a heading colour, never a chart fill outside series 1.

**The Dot-and-Word Rule.** A status colour never stands alone: it is a dot (8-10px circle) or a soft badge followed by its label. Status colours are not series colours.

## Typography

**Display/Title Font:** PT Serif 700 (with Georgia)
**Body Font:** Onest 400/500/600/700 (with system-ui)

**Character:** A sober grotesque for the console and a bookish serif only where a publication would set an exhibit title. Both are bundled locally, so the demo works offline.

### Hierarchy
- **Headline** (Onest 700, 26px mobile / 32px desktop, -0.025em): page title in PageHead only.
- **Title** (PT Serif 700, 20px, -0.01em): panel and exhibit titles. Nothing else uses the serif.
- **Figure** (Onest 600, 28-32px, -0.02em, tabular): values in the stat strip.
- **Body** (Onest 400, 15px, relaxed leading): leads (max 68ch), subtitles (max 70ch, 14px), nav and search.
- **Label** (Onest 500, 13px): view tabs, select labels, stat labels, menu notes.
- **Caption** (Onest 400, 12px, muted): source lines, chart ticks, badges.

### Named Rules
**The Serif-Is-For-Exhibits Rule.** PT Serif bold sets panel and exhibit titles and nothing else: not page titles, not figures, not buttons.

**The No-Kicker Rule.** No small uppercase eyebrow above titles. A title stands on its own; context goes in the subtitle beneath it.

## Layout

Single column inside a centred 1280px container (16px side padding, 32px from md). A sticky top bar (64px) holds wordmark, grouped menus (from lg), RU/UZ switch and theme toggle; a second row on cool paper holds product search (max 520px) and data freshness. Below lg the menus collapse into a toggle that lists groups with plain-text group names.

Pages follow one order: PageHead (title + lead left, filters right, wrapping under on narrow screens), one stat strip, then exhibits, mostly full-width, sometimes two-up on wide screens. Panels pad 16px on mobile, 24px from md; vertical rhythm between blocks is 24px. The map hides its labels below 480px of rendered width, and labels keep a fixed on-screen size at any width.

## Elevation & Depth

Flat. Depth comes from tonal layering (paper ground, white panel, sunken header) and hairlines, not shadows. The only shadow is the overlay shadow on things that float above the page: menu dropdowns, the search listbox and chart tooltips. The sticky bar uses 95% opaque surface with a light backdrop blur.

### Shadow Vocabulary
- **Overlay** (`box-shadow: 0 12px 32px -12px rgb(15 25 40 / 0.28)`): dropdown menus and search results.
- **Tooltip** (`box-shadow: 0 6px 20px -8px rgb(15 25 40 / 0.25)`): chart tooltips.

### Named Rules
**The Flat Panel Rule.** Panels never carry a shadow. If something needs to stand out at rest, it gets a hairline and white, not a lift.

## Shapes

Gently rounded, consistent by scale: 12px for panels, stat strip and floating menus; 8px for inputs, selects, buttons, tables and tooltips; 6px for nav items and view tabs inside their 8px tab bar; full pills only for badges, status dots and toggle chips. Every container border is a single 1px hairline. Icons come from one set: 24px grid, 1.75 stroke, round caps and joins.

## Components

### Exhibit (ChartFrame)
The signature component. White panel, 12px radius, hairline. Serif title with muted subtitle; optional controls top right. A segmented tab bar (Линия / Карта / Столбцы / Таблица, each with an icon) switches the view in place; the selected tab takes the accent wash and accent text. A hairline separates the footer, which always carries the source line: source, observation period, frequency, currency.

### Panel (Section)
The same shell without tabs: serif title, optional note, optional aside. Every page is built from these.

### Stat strip
Four figures in one bordered strip, divided by internal hairlines (2x2 on mobile, 4 across from md). Muted label, large tabular figure, muted note. A figure may link to its page; hover turns it ultramarine.

### Charts
Recessive axes: muted 12px ticks, no tick marks, Y axis line hidden, X axis line in hairline, horizontal grid only. Lines 2px, no dots, no animation. Bands and residuals use a 12-14% saffron wash. Legends are short line swatches with labels above the plot. One Y axis per chart.

### Navigation
Nav links 36px high, 15px; active state = accent wash, semibold accent text; hover = sunken fill. Groups open a 320px dropdown listing each page with a one-line muted description. Escape and outside click close it.

### Inputs / Fields
40px high, 8px radius, hairline border on white. Search shows a stroke icon and turns its border ultramarine on focus; results support arrow keys and Enter. Selects carry a small muted label above. Global focus ring: 2px ultramarine outline, 2px offset.

### Buttons
Outline in ultramarine (40% border), 36px, 8px radius, accent-wash fill on hover. Icon buttons are 36px squares with hairline borders. Links are ultramarine, underlined with 1px offset 4px.

### Demo badge and data tables
Synthetic data carries a saffron-tinted pill, "Синтетические данные", wherever demo rows appear. Tables: sunken sticky header, hairline row dividers, numeric columns right-aligned and tabular.

## Do's and Don'ts

### Do:
- **Do** put a source line (source, period, frequency, UZS) under every exhibit.
- **Do** pair every status colour with its word: dot + label, or a soft badge.
- **Do** phrase every signal as evidence (number, source, date) plus "требует проверки".
- **Do** label synthetic data with the demo badge wherever it is shown.
- **Do** use the sequential blue ramp (one hue) for maps and magnitude.
- **Do** build dark as its own palette; check contrast in both themes.

### Don't:
- **Don't** present a signal, a chart or a badge as a verdict of violation.
- **Don't** use coloured side stripes on panels, rows or alerts.
- **Don't** lay out key figures as floating KPI cards; use one joined stat strip.
- **Don't** add kicker or eyebrow labels above titles.
- **Don't** use PT Serif outside panel and exhibit titles.
- **Don't** use dual Y axes, or mix series of different frequency or price type in one chart.
- **Don't** use a second accent hue, or status colours as series colours.
- **Don't** build a left sidebar for navigation.
