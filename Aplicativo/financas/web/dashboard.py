"""HTTP routes for Painel, Orçamento and Metas."""

from collections.abc import Callable
from datetime import date, datetime

from flask import Flask, abort, flash, redirect, render_template, request, url_for

from financas.repositories import assets as asset_repo
from financas.services import dashboard as svc
from financas.services import goals, settings, simulator_page


def register(app: Flask, db: Callable) -> None:
    @app.get("/painel")
    def dashboard_page():
        d = svc.build_dashboard(db(), request.args, date.today())
        return render_template(
            "dashboard.html", active="dashboard", d=d, sel=d.selection, ranges=svc.RANGE_LABELS
        )

    @app.route("/orcamento", methods=["GET", "POST"])
    def budget_page():
        conn = db()
        if request.method == "POST":
            errors = svc.save_budget(
                conn, request.form.to_dict(), datetime.now().isoformat(timespec="seconds")
            )
            for e in errors:
                flash(e, "error")
            if not errors:
                flash("Orçamento salvo.", "ok")
            return redirect(url_for("budget_page", **request.args))
        b = svc.build_budget(conn, request.args, date.today())
        return render_template(
            "budget.html", active="budget", b=b, sel=b["selection"], ranges=svc.RANGE_LABELS
        )

    @app.route("/metas", methods=["GET", "POST"])
    def goals_page():
        conn = db()
        if request.method == "POST":
            errors = settings.save(conn, request.form.to_dict(), datetime.now())
            for e in errors:
                flash(e, "error")
            if not errors:
                flash("Premissas salvas.", "ok")
            return redirect(url_for("goals_page") + (request.form.get("ancora") or ""))
        g = svc.build_goals(conn, date.today())
        shown = {f.key: settings.display_value(f, g.raw[f.key]) for f in settings.FIELDS}
        rate = simulator_page.finance_context(conn, date.today()).invest_rate
        return render_template(
            "goals.html", active="goals", g=g, fields=settings.BY_KEY, shown=shown,
            objectives=goals.list_goals(conn, date.today(), rate),
            assets=asset_repo.list_assets(conn, active_only=True),
        )  # fmt: skip

    @app.post("/metas/objetivos", defaults={"goal_id": None})
    @app.post("/metas/objetivos/<int:goal_id>")
    def goal_save(goal_id: int | None):
        conn = db()
        action = request.form.get("acao", "salvar")
        if goal_id is not None and goals.get(conn, goal_id) is None:
            abort(404)
        if goal_id is None and action != "salvar":
            abort(400)
        if action == "excluir":
            goals.delete(conn, goal_id)
            flash("Meta excluída.", "ok")
        elif action in ("concluir", "reabrir"):
            goals.set_done(conn, goal_id, action == "concluir", datetime.now())
            flash("🎉 Meta concluída!" if action == "concluir" else "Meta reaberta.", "ok")
        else:
            errors = goals.save(conn, goal_id, request.form.to_dict(), datetime.now())
            for e in errors:
                flash(e, "error")
            if not errors:
                flash("Meta salva.", "ok")
        return redirect(url_for("goals_page") + "#objetivos")
