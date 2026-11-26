"""HTTP routes for statement import: upload, review, confirm, discard, history and undo."""

import json
import re
from collections.abc import Callable
from datetime import date, datetime

from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for

from financas.config import Paths
from financas.db import transaction
from financas.parsers import generic_csv
from financas.parsers.statement import AccountChoice
from financas.repositories import statements as repo
from financas.services import importer

GROUPS = [
    ("new", "Novos", "Revise e ajuste antes de confirmar."),
    ("transfer", "Investimentos e transferências internas", "Não contam como ganho nem gasto."),
    ("existing", "Já lançados na planilha", "Reconhecidos no histórico; não serão repetidos."),
    ("ignored", "Ignorados", "Pagamentos de fatura, IOF somado, linhas já importadas."),
]
_FIELD_RE = re.compile(r"^r-(\d+)-(\w+)$")


def _forms_from_request() -> dict[int, dict[str, str]]:
    forms: dict[int, dict[str, str]] = {}
    for key, value in request.form.items():
        match = _FIELD_RE.match(key)
        if match:
            forms.setdefault(int(match.group(1)), {})[match.group(2)] = value
    return forms


def _lookups(conn) -> dict[str, list[str]]:
    one = lambda sql: [r[0] for r in conn.execute(sql)]  # noqa: E731
    return {
        "categories": one("SELECT name FROM category ORDER BY name"),
        "motives": one("SELECT name FROM motive ORDER BY name"),
        "methods": one("SELECT name FROM payment_method ORDER BY name"),
        "items": one("SELECT item FROM v_entry_active UNION SELECT name FROM asset ORDER BY 1"),
    }


def register(app: Flask, db: Callable, paths: Paths) -> None:
    @app.get("/importar")
    def import_page():
        conn = db()
        pending = [b for b in repo.statement_batches(conn) if b["status"] == "pending"]
        return render_template(
            "import_upload.html",
            active="import",
            aliases=repo.self_aliases(conn),
            pending=pending,
            accounts=repo.accounts(conn),
        )

    @app.get("/importar/modelo.csv")
    def import_template():
        body = generic_csv.template_csv(date.today()).encode("utf-8-sig")
        return Response(
            body,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=modelo_importacao.csv"},
        )

    @app.post("/importar")
    def import_upload():
        uploads = [(f.filename or "", f.read()) for f in request.files.getlist("files") if f]
        choice = AccountChoice(
            name=(request.form.get("conta") or "").strip()[:60] or "Outra conta",
            kind="card" if request.form.get("tipo_conta") == "card" else "checking",
            invert_sign=request.form.get("inverter") == "1",
        )
        result = importer.stage_upload(db(), uploads, datetime.now(), choice)
        for error in result.errors:
            flash(error, "error")
        if result.batch_id is None:
            return redirect(url_for("import_page"))
        return redirect(url_for("import_review", batch_id=result.batch_id))

    @app.post("/importar/meus-nomes")
    def import_aliases():
        conn = db()
        with transaction(conn):
            if request.form.get("remove"):
                repo.remove_self_alias(conn, request.form["remove"])
            elif request.form.get("name", "").strip():
                repo.add_self_alias(conn, request.form["name"])
        return redirect(url_for("import_page"))

    @app.get("/importar/<int:batch_id>")
    def import_review(batch_id: int, errors: dict[int, list[str]] | None = None):
        conn = db()
        batch = repo.batch(conn, batch_id)
        if batch is None or batch["kind"] != "statement":
            abort(404)
        rows = repo.staged_rows(conn, batch_id)
        grouped = {key: [r for r in rows if r["grp"] == key] for key, _, _ in GROUPS}
        return render_template(
            "import_review.html",
            active="import",
            batch=batch,
            groups=GROUPS,
            grouped=grouped,
            notes={r["id"]: json.loads(r["notes_json"]) for r in rows},
            errors=errors or {},
            lookups=_lookups(conn),
            to_import=sum(1 for r in rows if r["action"] == "import"),
        )

    @app.post("/importar/<int:batch_id>")
    def import_confirm(batch_id: int):
        conn = db()
        try:
            if request.form.get("op") == "discard":
                importer.discard(conn, batch_id, datetime.now())
                flash("Importação descartada. Nada foi gravado nos lançamentos.", "ok")
                return redirect(url_for("import_page"))
            forms = _forms_from_request()
            if request.form.get("op") == "save":
                errors = importer.save_review(conn, batch_id, forms)
            else:
                errors = importer.confirm(conn, batch_id, forms, paths.backups, datetime.now())
                if not errors:
                    flash("Importação confirmada. Backup do banco feito antes de gravar.", "ok")
                    return redirect(url_for("import_history"))
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("import_history"))
        if errors:
            flash(f"{len(errors)} linha(s) com problema. Corrija e confirme de novo.", "error")
        else:
            flash("Rascunho salvo.", "ok")
        return import_review(batch_id, errors)

    @app.get("/importacoes")
    def import_history():
        return render_template(
            "import_history.html", active="history", batches=repo.statement_batches(db())
        )

    @app.post("/importacoes/<int:batch_id>/desfazer")
    def import_undo(batch_id: int):
        conn = db()
        force = request.form.get("force") == "1"
        try:
            result = importer.undo(conn, batch_id, paths.backups, datetime.now(), force)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("import_history"))
        if not result.done:
            return render_template(
                "import_undo_confirm.html",
                active="history",
                batch_id=batch_id,
                edited=result.edited,
            )
        flash(f"Lote {batch_id} desfeito: {result.removed} lançamento(s) removido(s).", "ok")
        return redirect(url_for("import_history"))
