# Phases and acceptance criteria

Business details live in a private request file (gitignored). Decisions from Phase 0 (2026-11-25) are inlined per phase.

## Phase 1 — Foundation and migration
SQLite schema, full history migration of `DADOS - GeG` (every row, flagged ones included), category rules stored as data, "Qualidade dos dados" report, one-click Windows start script (`Abrir Financas.bat`).
- Done when: income and expense of every calendar month match the sheet with zero difference (automated reconciliation printing month, sheet, app, difference); migration is idempotent; spreadsheet hash unchanged.
- Decisions:
  - Money in integer milli-reais (some sheet rows have 3 decimals); display rounds to 2.
  - Reconciliation by calendar month of `Data`, all rows (duplicates and future rows included). `Avaliação` salary-cycle results are an informative cross-check only.
  - Kind comes from the sign of `Valor`; the cached `Tipo` is checked against it (mismatch → alert).
  - Exact duplicates (date+item+description+value+forma) become alerts; nothing is deleted. Exclusion only after user confirmation.
  - Future-dated rows are migrated but excluded from realized views.
  - Name variants mapped via editable `value_mapping` (Pix→PIX, Tranferência→Transferência, Vestuario→Vestuário, Higiênie→Higiene).
  - Budget seeded from `Avaliação` (editable later). `Tabela Investimento` tab ignored.
  - Rules seeded from `sistema/regras_categorizacao.csv`; existing rules are never overwritten by re-seeding.
  - Lookup names (category, motive, payment method) are editable/renamable (FK `ON UPDATE CASCADE`).
  - Same spreadsheet hash → migration is a no-op; a different hash is refused with an explicit message.

## Phase 2 — Import through the web page
Drag and drop CSVs, preview, edit, confirm; undo a whole import batch (warn if rows were edited afterwards). Dedup: bank transaction ID when present; otherwise fingerprint of account, date, amount, normalized description and occurrence index. Also match against migrated history (date window) and show "possible duplicate" for decision.
- Done when: reimporting every statement adds zero rows; overlapping files add only new rows; undo restores previous totals.
- Implementation: upload stores raw rows and a `pending` batch with `staged_row`s; confirm writes entries (`dedup_key` UNIQUE: `nubank:<Identificador>`, `id:account|FITID-or-id|date|amount` for OFX/generic CSV since 1.2.0, or `fp:account|date|amount|text|occurrence`), `statement_match` for lines already in the sheet, and learned rules; undo deletes the batch's entries/matches (backup first, warns if edited). Transfers: `Aplicação*/Resgate*` and Pix to a `self_alias`.
- Decisions: port `sistema/importar.py` logic (IOF merge, refunds, ignore invoice payments, windows card [−4,+1], account [−2,+1], ±0.015, 3% / ±10 days possible duplicate, fuzzy ≥ 0.82). Implement Estorno / Compra no débito / Crédito em conta with synthetic tests even though absent from current files. New patterns seen: "Transferência Recebida", "Aplicação - Tesouro…", "Pix por aproximação". Pix received from the user's own name = income (salary, pre-filled); Pix sent to self = transfer, ask asset and learn rule. No card date shift.

## Phase 3 — Entries
Search, filters, editing, export of the filtered result to Excel (new file).
- Done when: exported totals equal on-screen totals; edits never change the raw layer.

## Phase 4 — Net worth
Assets seeded once from a local, gitignored file; monthly balance screen (~5 min), maturities, links between transfers and assets.
- Yield: `gain = end − start − deposits + withdrawals`; rate = gain / (start + 0.5 × net flow). Missing month: gain over the whole gap, flagged "no monthly rate". Zero/negative base: rate n/a. Values gross of tax (LCA exempt).
- Passive income = sum of monthly gains of investment assets (excludes checking account); may be negative.
- Done when: the seeded date's investment movements are linked to the right assets; yield tests cover deposit, withdrawal and missing month.

## Phase 5 — Dashboard, budget and goals
Charts, budget vs. actual, subscriptions, retirement and purchase simulators. Calendar month or salary cycle (start = detected "Salário Completo" date, fallback day 6). Dark theme with light toggle.
- Done when: every dashboard number traces to a report query; simulator assumptions visible and editable; transfers excluded from income and expense.

## Phase 6 — Market data and finishing
CDI (12), IPCA (433), Selic (11; verify, also check 432) from BCB SGS with date filters (daily series ≤ 10-year windows), local cache, timeouts, offline mode. Compare yield with CDI and IPCA. README (pt-BR) with setup, architecture diagram, layers, decisions, synthetic screenshots.
- Done when: app starts and works without internet; clean setup following the README succeeds.
