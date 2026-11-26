"""HTTP routes to manage categories, motives and payment methods."""

from collections.abc import Callable
from datetime import datetime

from flask import Flask, abort, flash, redirect, render_template, request, url_for

from financas.services import bulk


def register(app: Flask, db: Callable) -> None:
    @app.get("/listas")
    def lists_page():
        kind = request.args.get("tipo", "category")
        if kind not in bulk.LISTS:
            abort(404)
        return render_template(
            "lists.html", active="lists", kind=kind, lists=bulk.LISTS,
            rows=bulk.list_usage(db(), kind),
        )  # fmt: skip

    @app.post("/listas/<kind>")
    def lists_change(kind: str):
        if kind not in bulk.LISTS:
            abort(404)
        conn = db()
        action = request.form.get("acao")
        try:
            if action == "criar":
                bulk.create(conn, kind, request.form.get("nome"))
                flash("✅ Criado.", "ok")
            elif action == "renomear":
                message = bulk.rename_or_merge(
                    conn,
                    kind,
                    request.form.get("atual", ""),
                    request.form.get("nome"),
                    datetime.now(),
                )
                flash(f"✅ {message}", "ok")
            elif action == "excluir":
                bulk.remove(conn, kind, request.form.get("atual", ""))
                flash("🗑️ Excluído.", "ok")
            else:
                abort(400)
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("lists_page", tipo=kind))
