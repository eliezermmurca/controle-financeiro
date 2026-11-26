"""Flask app factory. Routes only handle HTTP; logic lives in services."""

import os
import secrets
import threading
from datetime import date, datetime

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from markupsafe import Markup

from financas.config import Paths
from financas.db import connect
from financas.money import format_brl, format_input
from financas.repositories import entries as entries_repo
from financas.repositories.dashboard import pending_counts
from financas.services import example_data, quality_actions
from financas.services.quality import build_report
from financas.web import (
    dashboard,
    data_admin,
    emoji,
    entries,
    imports,
    lists,
    patrimony,
    simulators,
)


def _br_date(iso: str | None) -> str:
    if not iso:
        return ""
    year, month, day = iso[:10].split("-")
    return f"{day}/{month}/{year}"


def _money(milli) -> Markup:
    """R$ value wrapped so the privacy mode (👁️) can hide it on screen."""
    return Markup('<span class="money">{}</span>').format(format_brl(milli))


def _pct(fraction) -> str:
    return f"{float(fraction) * 100:.2f}".replace(".", ",") + "%"


def create_app(paths: Paths) -> Flask:
    app = Flask(__name__)
    app.config.update(
        DEBUG=False,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        SECRET_KEY=secrets.token_hex(32),
        SESSION_COOKIE_SAMESITE="Strict",
    )
    app.jinja_env.filters["brl"] = _money
    app.jinja_env.filters["money_input"] = format_input
    app.jinja_env.filters["br_date"] = _br_date
    app.jinja_env.filters["pct"] = _pct
    emoji.register(app)

    def db():
        if "db" not in g:
            g.db = connect(paths.db)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.before_request
    def check_csrf():
        """Every POST must carry the per-session token (blocks cross-site form posts)."""
        if request.method == "POST":
            token = session.get("csrf")
            if not token or not secrets.compare_digest(token, request.form.get("csrf", "")):
                abort(400, "Formulário expirado. Recarregue a página e tente de novo.")

    @app.context_processor
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"csrf_token": session["csrf"]}

    @app.context_processor
    def nav_badges():
        """Pending counts shown next to the menu items."""
        try:
            conn = db()
            return {"badges": pending_counts(conn), "example_data": example_data.is_loaded(conn)}
        except Exception:  # the menu must render even if the DB is not migrated yet
            return {"badges": {}, "example_data": False}

    @app.get("/saude")
    def health():
        """Lets the launcher tell this app apart from another program on the port."""
        return "financas", 200, {"Content-Type": "text/plain"}

    @app.post("/encerrar")
    def shutdown():
        """Stop the background server (the launcher runs it without a console window)."""
        threading.Timer(0.5, os._exit, args=(0,)).start()
        return render_template("shutdown.html")

    @app.get("/")
    def home():
        return redirect(url_for("dashboard_page"))

    @app.get("/qualidade")
    def quality():
        conn = db()
        report = build_report(conn, date.today().isoformat())
        return render_template(
            "quality.html", report=report, active="quality", lookups=entries_repo.lookups(conn)
        )

    @app.post("/qualidade/<int:alert_id>")
    def quality_resolve(alert_id: int):
        try:
            message = quality_actions.resolve(
                db(), alert_id, request.form.get("acao", ""), request.form.get("valor"),
                datetime.now(),
            )  # fmt: skip
            flash(message, "ok")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("quality") + "#" + request.form.get("ancora", ""))

    @app.post("/qualidade/parcelas")
    def quality_swap_all():
        count = quality_actions.bulk_swap_installments(db(), datetime.now())
        flash(f"{count} parcela(s) ajustada(s).", "ok")
        return redirect(url_for("quality") + "#invalid_installment")

    imports.register(app, db, paths)
    entries.register(app, db)
    patrimony.register(app, db)
    dashboard.register(app, db)
    simulators.register(app, db)
    lists.register(app, db)
    data_admin.register(app, db, paths)
    return app
