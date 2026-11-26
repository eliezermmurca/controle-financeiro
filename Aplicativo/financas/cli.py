"""Command line entry point: python -m financas.cli <command>."""

import argparse
import socket
import sys
import threading
import webbrowser
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from financas.config import Paths, default_paths
from financas.db import connect, migrate
from financas.money import format_brl, milli_to_decimal
from financas.parsers import master_sheet
from financas.repositories import reports
from financas.services import data_admin, fipe, market, patrimony
from financas.services.migration import (
    SpreadsheetChangedError,
    migrate_history,
    replace_history,
    seed_rules,
)
from financas.services.reconciliation import compare, sheet_totals

HOST, PORT = "127.0.0.1", 8000


def _exact(milli: int) -> str:
    return f"{milli_to_decimal(milli):+.3f}" if milli else "0"


def cmd_migrate_history(paths: Paths, replace: bool = False) -> int:
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    try:
        run = replace_history if replace else migrate_history
        result = run(conn, paths.master_sheet, paths.backups, datetime.now())
    except PermissionError:
        print("A planilha está aberta em outro programa (Excel?). Feche-a e tente de novo.")
        return 1
    except SpreadsheetChangedError as exc:
        print(exc)
        return 1
    if result.status == "unchanged":
        print(f"Histórico já migrado (hash {result.sha256[:12]}). Nada a fazer.")
    else:
        verb = "Substituído o histórico:" if result.status == "replaced" else "Migrados"
        print(f"{verb} {result.entries} lançamentos; rejeitados {result.rejected}.")
        for s in result.skipped:
            print(f"  Linha {s.row_number} ignorada: {s.reason}")
        for kind, n in sorted(result.alerts.items()):
            print(f"  Alerta {kind}: {n}")
        print(f"  Orçamento: {result.budget_rows} categorias. Backup: {result.backup.name}")
    rules = seed_rules(conn, paths.rules_csv, datetime.now())
    print(f"Regras: {rules.inserted} novas, {rules.already_present} já existentes.")
    return 0


def cmd_reconcile(paths: Paths) -> int:
    conn = connect(paths.db)
    batch = reports.history_batch_id(conn)
    if batch is None:
        print("Histórico ainda não migrado.")
        return 1
    totals, problems = sheet_totals(reports.raw_history_rows(conn, batch))
    diffs = compare(totals, reports.entry_monthly_totals(conn, batch))
    print(f"{'Mês':8} {'Ganho planilha':>16} {'Ganho app':>16} {'Dif':>8} "
          f"{'Gasto planilha':>16} {'Gasto app':>16} {'Dif':>8}")  # fmt: skip
    for d in diffs:
        print(
            f"{d.month:8} {format_brl(d.sheet_income):>16} {format_brl(d.app_income):>16} "
            f"{_exact(d.income_diff):>8} {format_brl(d.sheet_expense):>16} "
            f"{format_brl(d.app_expense):>16} {_exact(d.expense_diff):>8}"
        )
    for p in problems:
        print("Problema:", p)
    bad = [d for d in diffs if not d.ok]
    print(f"Meses: {len(diffs)}; com diferença: {len(bad)}; linhas com problema: {len(problems)}")
    _check_sheet(conn, paths)
    return 1 if bad or problems else 0


def _check_sheet(conn, paths: Paths) -> None:
    """Hash check and informative salary-cycle cross-check against the live workbook."""
    try:
        loaded = master_sheet.load(paths.master_sheet)
    except PermissionError:
        print("Planilha aberta em outro programa: hash e ciclos não conferidos.")
        return
    same = loaded.sha256 == reports.history_sha256(conn)
    print(f"Hash da planilha igual ao migrado: {'sim' if same else 'NÃO'}")
    print("Conferência informativa por ciclo de salário (aba Avaliação):")
    for c in master_sheet.read_cycle_results(loaded.workbook):
        inc, exp = reports.entry_totals_between(conn, c.start.isoformat(), c.end.isoformat())
        s_inc, s_exp = _formula_milli(c.income), _formula_milli(c.expense)
        print(
            f"  {c.start:%d/%m/%Y}-{c.end:%d/%m/%Y}  ganho {format_brl(s_inc)} x "
            f"{format_brl(inc)} (dif {format_brl(inc - s_inc)})  gasto {format_brl(s_exp)} x "
            f"{format_brl(exp)} (dif {format_brl(exp - s_exp)})"
        )


def _formula_milli(value) -> int:
    """Formula results carry float noise (e.g. -4303.7199999); round to milli for display only."""
    if not isinstance(value, int | float):
        return 0
    return int((Decimal(repr(value)) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def port_in_use(host: str, port: int) -> bool:
    """True when something already listens on host:port (e.g. an old copy of the app)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((host, port)) == 0


def cmd_serve(paths: Paths, open_browser: bool = False) -> int:
    from waitress import serve

    from financas.web import create_app

    if port_in_use(HOST, PORT):
        print(
            f"A porta {PORT} já está em uso: outra cópia do Finanças (ou outro programa) "
            "está aberta. Feche a outra janela do Finanças e abra de novo."
        )
        return 1
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    conn.close()
    url = f"http://{HOST}:{PORT}"
    print(f"Finanças rodando em {url} (feche esta janela para parar).")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    serve(create_app(paths), host=HOST, port=PORT, threads=4)
    return 0


def cmd_seed_assets(paths: Paths) -> int:
    conn = connect(paths.db)
    migrate(conn, paths.backups)
    if paths.seed_assets is None or not paths.seed_assets.exists():
        print("Arquivo de carga inicial de ativos não encontrado.")
        return 1
    try:
        count = patrimony.seed_assets(conn, paths.seed_assets, paths.backups, datetime.now())
    except ValueError as exc:
        print(exc)
        return 1
    print(f"Ativos carregados: {count}" if count else "Ativos já cadastrados. Nada a fazer.")
    return 0


def cmd_start(paths: Paths) -> int:
    first_run = not paths.db.exists()
    if paths.master_sheet.exists():
        cmd_migrate_history(paths)
    if paths.seed_assets is not None and paths.seed_assets.exists():
        cmd_seed_assets(paths)
    if first_run and not paths.master_sheet.exists():
        _load_example(paths)
    threading.Thread(target=_refresh_market, args=(paths,), daemon=True).start()
    return cmd_serve(paths, open_browser=True)


def _load_example(paths: Paths) -> None:
    """Fresh install without a spreadsheet: start with fictitious data to explore."""
    conn = connect(paths.db)
    try:
        migrate(conn, paths.backups)
        if data_admin.is_empty(conn):
            data_admin.load_example(conn, paths.backups, date.today())
            print("Primeira abertura: carregados dados fictícios de exemplo.")
            print("Para usar os seus, abra Dados > Apagar tudo.")
    finally:
        conn.close()


def _refresh_market(paths: Paths) -> None:
    """Weekly background refresh on startup; offline just keeps the cache."""
    conn = connect(paths.db)
    try:
        if market.needs_refresh(conn, date.today()):
            for r in market.refresh(conn, date.today()):
                print(f"Mercado {r.name}: +{r.added}" + (f" (erro: {r.error})" if r.error else ""))
        for error in fipe.refresh_all(conn, date.today()):  # monthly vehicle values
            print(f"FIPE: {error}")
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="financas")
    parser.add_argument(
        "command", choices=["migrate-history", "reconcile", "seed-assets", "serve", "start"]
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="migrate-history: replace the history with the current spreadsheet version",
    )
    args = parser.parse_args(argv)
    paths = default_paths()
    commands = {
        "migrate-history": lambda p: cmd_migrate_history(p, args.replace),
        "reconcile": cmd_reconcile,
        "seed-assets": cmd_seed_assets,
        "serve": cmd_serve,
        "start": cmd_start,
    }
    return commands[args.command](paths)


if __name__ == "__main__":
    sys.exit(main())
