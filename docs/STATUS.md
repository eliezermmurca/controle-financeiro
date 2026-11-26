# Status

**Version:** 1.1.0 (2026-11-26) — all 6 phases delivered, plus the post-phase requests below.
**Next step:** feedback from test users; only requested changes.
Personal working notes (real balances, open data questions) live in the gitignored
`Aplicativo/data/notas_privadas_STATUS.md`, never in the repository.

## Delivered
- Phase 1: history migration from the spreadsheet (raw → treated), monthly reconciliation with zero difference, data-quality report, Windows launcher.
- Phase 2: statement import (Nubank card and account) with review, dedup, history matching, learned rules and undo.
- Phase 3: entries page with filters, editing, Excel/CSV export (export totals = screen totals).
- Phase 4: net worth, monthly balances, transfer ↔ asset links, yield per period, passive income.
- Phase 5: dashboard (KPIs, charts, alerts), budget, goals, retirement and purchase simulators, light/dark theme.
- Phase 6: BCB market data (CDI 12, IPCA 433, Selic 11) with cache and offline mode, comparison with CDI/IPCA, README.
- After the phases (user requests): emojis and animations; KPI trends and sparklines; quality page resolves alerts in place; manual entries; bulk edit; categories page (create/rename/merge); financing simulators (SAC, Price, IOF, CET, consórcio) and everyday calculators; user goals; physical goods with FIPE market value; privacy mode (👁️) for screenshots; fewer false alerts (description + stable value).
- 1.1.0: a fresh install (no spreadsheet, no seed file) starts with fictitious example data and a banner; "⚙️ Dados" page to load the example into an empty DB or erase everything (typed `APAGAR`, full backup first, schema rebuilt because raw tables are immutable); fictitious Nubank statements in `exemplos/`.

## Validation (v1.1.0)
- `ruff check` clean; full `pytest` suite green.
- Clean install from the release zip with a new venv, no data and no internet: all pages load; market/FIPE refresh fail gracefully and keep the cache.

## Decisions
- Stack: Flask + Waitress, sqlite3, openpyxl; ECharts and Inter vendored; minimal vanilla JS.
- App in `Aplicativo/`; venv in `%LOCALAPPDATA%\ControleFinanceiro\.venv` (outside OneDrive).
- Money as integer milli-reais, displayed with 2 decimals; asset balances recorded gross of tax.
- Raw layers are immutable (`raw_sheet_row`, `raw_statement_row`, `raw_manual_row`); every entry traces to exactly one.
- Spreadsheet changed after migration → `migrate-history` refuses; `--replace` only while no statement import exists and no history entry was edited.
- Statement lines already in the history are recorded as matches, not new entries. Undo removes entries and matches; learned rules stay.
- Self names (`self_alias`), settings and goals live only in the local DB.
- External calls: BCB SGS (market data) and the public FIPE mirror (vehicle codes only). Nothing else leaves the machine.
- Per-phase decisions: `docs/PHASES.md`.

## Open questions
- Which cases need a −1 day card date shift? (default: never shift)
- Split one statement line into several entries (not built).

## Suggestions (not requested)
- Configurable statement formats for other banks (today: Nubank only).
- Encrypted backup export.
