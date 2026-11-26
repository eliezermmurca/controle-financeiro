"""HTTP routes for the entries page: list with filters, edit, delete and export."""

from collections.abc import Callable
from datetime import date, datetime

from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for

from financas.repositories import entries as repo
from financas.services import bulk, entry_edit
from financas.services import entries as svc

PAGE_SIZE = 200


def register(app: Flask, db: Callable) -> None:
    @app.get("/lancamentos")
    def entries():
        conn = db()
        f, errors = svc.parse_filter(request.args, date.today())
        for error in errors:
            flash(error, "error")
        page = max(request.args.get("pagina", 1, type=int), 1)
        summary = repo.summary(conn, f)
        rows = repo.search(conn, f, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        return render_template(
            "entries.html",
            active="entries",
            f=f,
            args=svc.filter_args(f),
            rows=rows,
            summary=summary,
            page=page,
            pages=max((summary["count"] + PAGE_SIZE - 1) // PAGE_SIZE, 1),
            lookups=repo.lookups(conn),
            kind_labels=svc.KIND_LABELS,
            none_value=svc.EntryFilter.NONE,
        )

    @app.get("/lancamentos/exportar.<fmt>")
    def entries_export(fmt: str):
        if fmt not in ("xlsx", "csv"):
            abort(404)
        conn = db()
        f, _ = svc.parse_filter(request.args, date.today())
        rows = repo.search(conn, f)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        if fmt == "xlsx":
            data = svc.build_xlsx(rows, repo.summary(conn, f))
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            data, mime = svc.build_csv(rows), "text/csv; charset=utf-8"
        headers = {"Content-Disposition": f'attachment; filename="lancamentos_{stamp}.{fmt}"'}
        return Response(data, mimetype=mime, headers=headers)

    @app.route("/lancamentos/<int:entry_id>", methods=["GET", "POST"])
    def entry_edit_page(entry_id: int):
        conn = db()
        entry = repo.get(conn, entry_id)
        if entry is None:
            abort(404)
        back = request.values.get("voltar") or url_for("entries")
        if not back.startswith("/lancamentos"):
            back = url_for("entries")
        errors: list[str] = []
        form = svc.form_values(entry)
        if request.method == "POST":
            form = {k: request.form.get(k, "") for k in form}
            errors = entry_edit.save_edit(conn, entry_id, form, datetime.now())
            if not errors:
                flash("Lançamento salvo.", "ok")
                return redirect(back)
        return render_template(
            "entry_edit.html",
            active="entries",
            entry=entry,
            form=form,
            errors=errors,
            back=back,
            lookups=repo.lookups(conn),
            kind_labels=svc.KIND_LABELS,
        )

    @app.post("/lancamentos/massa")
    def entries_bulk():
        conn = db()
        back = request.form.get("voltar") or url_for("entries")
        if not back.startswith("/lancamentos"):
            back = url_for("entries")
        if request.form.get("escopo") == "filtro":
            filter_args = {k[2:]: v for k, v in request.form.items() if k.startswith("f_")}
            f, _ = svc.parse_filter(filter_args, date.today())
            ids = [r["id"] for r in repo.search(conn, f)]
        else:
            ids = [int(i) for i in request.form.getlist("ids") if i.isdigit()]
        field = request.form.get("campo", "")
        try:
            if field == "excluir":
                count = bulk.bulk_delete(conn, ids, datetime.now())
                flash(f"🗑️ {count} lançamento(s) excluído(s).", "ok")
            else:
                value = (
                    request.form.get("valor_situacao")
                    if field == "status"
                    else request.form.get("valor")
                )
                count = bulk.bulk_update(conn, ids, field, value, datetime.now())
                flash(f"✅ {count} lançamento(s) alterado(s).", "ok")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(back)

    @app.route("/lancamentos/novo", methods=["GET", "POST"])
    def entry_new():
        conn = db()
        back = request.values.get("voltar") or url_for("entries")
        if not back.startswith("/lancamentos"):
            back = url_for("entries")
        form = {
            "date": date.today().isoformat(), "amount_milli": "", "kind": "expense",
            "status": "confirmed", "installment_number": "", "installment_total": "",
            "item": "", "category": "", "description": "", "motive": "", "payment_method": "",
        }  # fmt: skip
        errors: list[str] = []
        if request.method == "POST":
            form = {k: request.form.get(k, "") for k in form}
            amount = form["amount_milli"].strip()
            if form["kind"] == "expense" and amount and not amount.startswith("-"):
                form["amount_milli"] = "-" + amount  # spending is typed as a positive number
            entry_id, errors = entry_edit.create_manual(conn, form, datetime.now())
            if not errors:
                flash("✅ Lançamento adicionado.", "ok")
                return redirect(back)
        return render_template(
            "entry_edit.html", active="entries", entry=None, form=form, errors=errors,
            back=back, lookups=repo.lookups(conn), kind_labels=svc.KIND_LABELS,
        )  # fmt: skip

    @app.post("/lancamentos/<int:entry_id>/excluir")
    def entry_delete(entry_id: int):
        back = request.form.get("voltar") or url_for("entries")
        if not back.startswith("/lancamentos"):
            back = url_for("entries")
        if entry_edit.delete(db(), entry_id, datetime.now()):
            flash("Lançamento excluído (continua guardado na camada bruta).", "ok")
        return redirect(back)
