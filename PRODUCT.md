# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Specialists of the Competition Committee of Uzbekistan (inspectors, analysts) who watch food prices across 14 regions and decide which price moves deserve a check. Secondary: hackathon jury and mentors evaluating the system; citizens and honest businesses are named audiences of the findings.

## Product Purpose
NarxAI monitors prices of essential goods from open sources (SIAT monthly market prices, NarxStat weekly prices, CBU exchange rates, store snapshots), explains price changes factor by factor, forecasts them and raises signals that need a specialist's check. Success: an inspector finds what to check first and has the evidence (numbers, source, date) to start that check.

## Positioning
Every signal is evidence plus "требует проверки", never a verdict of a violation. Price changes are decomposed into exchange rate, general inflation, season and trend, so only the unexplained part is flagged.

## Operating Context
Desktop browser in an office, Russian or Uzbek (Latin) interface, demoed live to a jury. Served by the FastAPI backend from `frontend/dist`; auto-deployed on every push to `main`.

## Capabilities and Constraints
- React 19 + Vite + Tailwind 4 + Recharts, pages in `frontend/src/pages`.
- Never mix series of different frequency or price type (SIAT monthly vs store daily vs NarxStat weekly).
- Synthetic data is always labelled in the UI.
- The local LLM only phrases computed facts; the UI must work without it.
- Prices in UZS (сум). UI text in Russian, Uzbek translation via `src/i18n/uz.js`.
- Out of scope: auth, payments.

## Evidence on Hand
Real data: SIAT, NarxStat, CBU, World Bank, FAO FPMA, korzinka.uz snapshot. Synthetic: store daily prices, marketplace offers and ads (flagged `is_demo`). Metrics come only from `data/processed/*.json` / `GET /api/metrics`; none may be invented.

## Product Principles
1. Evidence before conclusion: number, source, date on every claim.
2. Honest about uncertainty: intervals, model limits and demo data are always visible.
3. The inspector's next action is obvious within seconds.
4. Works fully without the LLM.

## Accessibility & Inclusion
Two interface languages (ru, uz). Status never carried by colour alone.
