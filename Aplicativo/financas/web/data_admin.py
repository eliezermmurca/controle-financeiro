"""HTTP routes of the "Dados" page: load the example data or erase everything."""

from collections.abc import Callable
from datetime import date

from flask import Flask, flash, redirect, render_template, request, url_for

from financas.config import Paths
from financas.services import data_admin, example_data


def register(app: Flask, db: Callable, paths: Paths) -> None:
    @app.get("/dados")
    def data_page():
        conn = db()
        return render_template(
            "data.html", active="data", counts=data_admin.counts(conn),
            empty=data_admin.is_empty(conn), example=example_data.is_loaded(conn),
            confirm_word=data_admin.CONFIRM_WORD,
        )  # fmt: skip

    @app.post("/dados/apagar")
    def data_erase():
        try:
            saved = data_admin.erase_all(db(), paths.backups, request.form.get("confirmar", ""))
        except ValueError as exc:
            flash(f"⚠️ {exc}", "error")
            return redirect(url_for("data_page"))
        flash(f"🧹 Tudo apagado. Uma cópia de segurança ficou em backups ({saved.name}).", "ok")
        return redirect(url_for("data_page"))

    @app.post("/dados/exemplo")
    def data_example():
        try:
            data_admin.load_example(db(), paths.backups, date.today())
        except ValueError as exc:
            flash(f"⚠️ {exc}", "error")
            return redirect(url_for("data_page"))
        flash("✅ Dados de exemplo carregados. Explore à vontade.", "ok")
        return redirect(url_for("dashboard_page"))
