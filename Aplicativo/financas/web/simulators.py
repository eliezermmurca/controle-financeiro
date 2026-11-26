"""HTTP routes for the Simuladores page (read-only: nothing is saved)."""

from collections.abc import Callable
from datetime import date

from flask import Flask, render_template, request

from financas.services import financing, simulator_page


def register(app: Flask, db: Callable) -> None:
    @app.get("/simuladores")
    def simulators_page():
        page = simulator_page.build(db(), request.args, date.today())
        chart = None
        if page.result:
            step = max(len(page.result.rows) // 120, 1)
            rows = page.result.rows[::step]
            chart = {
                "months": [r.month for r in rows],
                "installment": [round(r.total / 1000, 2) for r in rows],
                "interest": [round(r.interest / 1000, 2) for r in rows],
                "balance": [round(r.balance / 1000, 2) for r in rows],
            }
        return render_template(
            "simulators.html",
            active="simulators",
            p=page,
            products=financing.PRODUCTS,
            chart=chart,
            args=request.args,
        )
