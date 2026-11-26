# Controle Financeiro — permanent rules

Local single-user personal finance web app (replaces manual Excel entry). Portfolio-grade.
Talk to the user in pt-BR. UI text and README in pt-BR. Code, identifiers, comments, commits in English.
Resume work from `docs/STATUS.md` and the current phase in `docs/PHASES.md`.

## Data rules (non-negotiable)
- `PlanilhaMestre.xlsx` is read-only: never save, rename or move it. Open read-only; verify its SHA-256 is unchanged after migration.
- Money is stored as integer **milli-reais** (`*_milli`, 1 real = 1000) because the sheet has 3-decimal values; convert only via `Decimal`, never float arithmetic. Display rounds half-up to 2 decimals.
- Dates in ISO 8601.
- Layers: raw (`raw_*`, exactly as read, with file, row, batch; immutable via triggers) → treated (`entry`, normalized, editable, traceable to raw) → reports (SQL views/queries).
- Sheet problems become review alerts, never silent fixes. Keep originals in raw; normalize only in treated (`value_mapping`).
- Investments, redemptions and Pix to myself are transfers (`kind='transfer'`): never income or expense.
- Installments: one entry per statement, only what appears in it. Never project future installments.
- Keep card statement dates as read (no date shift; dedup tolerates a window).
- Nothing from a statement enters the treated layer before on-screen review and confirmation.

## Code quality
- Stack: Python 3.12+ (machine has 3.15), Flask + Waitress, Jinja2, stdlib `sqlite3`, `openpyxl`, HTMX/ECharts vendored locally, `pytest`, `ruff`. No Node. Pinned in `Aplicativo/requirements*.txt`.
- Layers: `web` (HTTP only) → `services` (rules, pure where possible) → `repositories` (SQL) → `db`. One parser module per source format (Nubank CSVs, OFX, generic CSV by column names).
- Type hints, small functions, no speculative abstractions or dead code.
- Numbered SQL migrations in `financas/db/migrations/`. FKs and CHECKs enforced. Multi-row writes atomic.
- Automatic DB backup before schema migration, history migration, import and undo (keep last 30).
- Parameterized SQL, autoescaped templates, validated uploads, bind 127.0.0.1, debug off.
- Errors explicit: report file and row of anything rejected. Never skip rows silently.
- Tests first for money logic. Synthetic fixtures only (built in tests or in `tests/fixtures/`).
- Privacy: no real personal data in code, tests, docs or logs. External calls only to BCB SGS and the public FIPE mirror (vehicle codes only).

## Token economy
- Never load whole spreadsheets/CSVs/DBs into context: inspect with short scripts (headers, types, counts, anomalies, ≤5 samples).
- Search before reading; targeted edits; do not reread unchanged files.
- `pytest -q -x` while iterating; full suite once at phase end.
- No subagents/extra MCP servers unless approved. Same problem after 2 fix attempts → stop and report.
- Build only what was asked; ideas go to "Suggestions" in `docs/STATUS.md`.

## End of phase
1. `ruff check` + full tests. Never weaken a test or reconciliation.
2. Review diff for bugs and leaked personal data.
3. Update `docs/STATUS.md` (no personal data: real figures go to the gitignored `Aplicativo/data/notas_privadas_STATUS.md`); commit locally. Push only when the user asks: the GitHub repo is public.
4. Reply in pt-BR, <15 lines: delivered, acceptance output, numbered test steps, risks. Stop.

## Publishing
- GitHub `origin` (public) holds a squashed history without personal data; local `main` keeps the full private history. Publish with a new commit on top of `origin/main`: `git commit-tree HEAD^{tree} -p origin/main -m "..."`, then push that sha to `refs/heads/main`. Release zip: `git archive --format=zip --prefix=controle-financeiro/ -o controle-financeiro-vX.Y.Z.zip HEAD`.

## Commands (PowerShell, from `Aplicativo/`)
- Venv: `%LOCALAPPDATA%\ControleFinanceiro\.venv` (outside OneDrive). `$py="$env:LOCALAPPDATA\ControleFinanceiro\.venv\Scripts\python.exe"`
- Tests: `& $py -m pytest -q -x` · Lint: `& $py -m ruff check .`
- Migrate history: `& $py -m financas.cli migrate-history` (`--replace` after the sheet changed)
- Reconcile: `& $py -m financas.cli reconcile`
- Seed assets (once, from gitignored `data/seed_ativos.csv`): `& $py -m financas.cli seed-assets`
- Serve: `& $py -m financas.cli serve` (or `Abrir Financas.bat` in the root)
- Demo with fictitious data (port 8001, for screenshots): `& $py -m financas.demo`

## Structure
- `Aplicativo/financas/{services,repositories,parsers,db/migrations}`, `financas/web/{templates,static}`, `financas/cli.py`
- `Aplicativo/tests/` · `Aplicativo/data/` (DB + backups, gitignored)
- Root: `PlanilhaMestre.xlsx` (input), `extratos/` (CSVs), `sistema/` (legacy importer + rules CSV), `docs/`
