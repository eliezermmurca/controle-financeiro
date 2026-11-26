"""HTTP routes for net worth: overview, monthly balances, transfer links and asset editing."""

from collections.abc import Callable
from datetime import date, datetime, timedelta

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for

from financas.money import format_brl
from financas.repositories import assets as repo
from financas.services import fipe, market
from financas.services import patrimony as svc
from financas.services.entries import month_bounds


def register(app: Flask, db: Callable) -> None:
    @app.get("/patrimonio")
    def patrimony():
        conn = db()
        overview = svc.build_overview(conn, date.today())
        return render_template(
            "patrimony.html",
            active="patrimony",
            o=overview,
            charts=svc.charts(conn, overview, date.today()),
            fipe_links=fipe.links(conn),
            market=market.status(conn),
            cdi_12m=market.cdi_return(conn, date.today() - timedelta(days=365), date.today()),
            ipca_12m=market.ipca_return(conn, date.today() - timedelta(days=366), date.today()),
            assets=repo.list_assets(conn, active_only=True),
            kinds=svc.KINDS,
        )

    @app.post("/mercado/atualizar")
    def market_refresh():
        results = market.refresh(db(), date.today())
        errors = [r.error for r in results if r.error]
        added = sum(r.added for r in results)
        if errors:
            message = "Sem conexão com o Banco Central; usando os dados guardados. "
            flash(message + "; ".join(errors), "error")
        else:
            flash(f"Dados de mercado atualizados ({added} novos valores).", "ok")
        return redirect(url_for("patrimony"))

    @app.route("/patrimonio/saldos", methods=["GET", "POST"])
    def balances():
        conn = db()
        assets = repo.list_assets(conn, active_only=True)
        when = request.values.get("data") or month_bounds(date.today())[1]
        values = {a["id"]: request.form.get(f"saldo-{a['id']}", "") for a in assets}
        errors: list[str] = []
        if request.method == "POST":
            errors = svc.save_snapshots(conn, when, values, datetime.now())
            if not errors:
                flash("Saldos salvos.", "ok")
                return redirect(url_for("patrimony"))
        overview = svc.build_overview(conn, date.today())
        last = {v.row["id"]: v for v in overview.assets}
        return render_template(
            "balances.html",
            active="patrimony",
            assets=assets,
            last=last,
            values=values,
            when=when,
            errors=errors,
        )

    @app.post("/patrimonio/vincular")
    def link_transfer():
        asset = request.form.get("asset_id", type=int)
        try:
            svc.link(
                db(),
                request.form.get("entry_id", type=int) or 0,
                asset,
                remember=request.form.get("remember") == "1",
            )
            flash("Transferência ligada ao ativo.", "ok")
        except ValueError as exc:
            flash(str(exc), "error")
        back = request.form.get("voltar") or ""
        if back.startswith("/patrimonio/ativos/"):
            return redirect(back)
        return redirect(url_for("patrimony") + "#transferencias")

    @app.route("/patrimonio/ativos/novo", methods=["GET", "POST"], defaults={"asset_id": None})
    @app.route("/patrimonio/ativos/<int:asset_id>", methods=["GET", "POST"])
    def asset_form(asset_id: int | None):
        conn = db()
        asset = repo.get_asset(conn, asset_id) if asset_id else None
        if asset_id and asset is None:
            abort(404)
        preset = request.args.get("tipo")
        form = dict(asset) if asset else {"daily_liquidity": 1, "active": 1}
        if not asset and preset in svc.GOODS:
            form.update(kind=preset, asset_class="Bens", daily_liquidity=0)
        errors: list[str] = []
        if request.method == "POST":
            form = request.form.to_dict()
            errors = svc.save_asset(conn, asset_id, form)
            if not errors:
                flash("✅ Salvo.", "ok")
                saved = next(
                    (
                        a
                        for a in repo.list_assets(conn)
                        if a["name"] == form.get("name", "").strip()
                    ),
                    None,
                )
                if saved is not None and saved["kind"] == "vehicle" and asset_id is None:
                    flash("🚗 Agora busque o valor na tabela FIPE.", "ok")
                    return redirect(url_for("asset_form", asset_id=saved["id"]) + "#fipe")
                return redirect(url_for("patrimony"))
        return render_template(
            "asset_form.html",
            active="patrimony",
            asset=asset,
            form=form,
            errors=errors,
            kinds=svc.KINDS,
            classes=svc.CLASSES,
            transfers=repo.linked_transfers(conn, asset_id) if asset_id else [],
            assets=repo.list_assets(conn, active_only=True),
            goods=svc.GOODS,
            fipe_link=fipe.links(conn).get(asset_id) if asset_id else None,
            vehicle_types=fipe.VEHICLE_TYPES,
        )

    @app.get("/fipe/<what>")
    def fipe_lookup(what: str):
        conn, args = db(), request.args
        try:
            if what == "marcas":
                data = fipe.brands(conn, args.get("tipo", ""))
            elif what == "modelos":
                data = fipe.models(conn, args.get("tipo", ""), args.get("marca", ""))
            elif what == "anos":
                data = fipe.years(
                    conn, args.get("tipo", ""), args.get("marca", ""), args.get("modelo", "")
                )
            else:
                abort(404)
        except fipe.FipeError as exc:
            return jsonify({"erro": str(exc)}), 502
        return jsonify([{"codigo": str(d["codigo"]), "nome": d["nome"]} for d in data])

    @app.post("/patrimonio/ativos/<int:asset_id>/fipe")
    def asset_fipe(asset_id: int):
        form = request.form
        try:
            found = fipe.link_and_update(
                db(), asset_id, form.get("tipo", ""), form.get("marca", ""),
                form.get("modelo", ""), form.get("ano", ""), date.today(),
            )  # fmt: skip
            flash(
                f"✅ FIPE ({found.reference}): {found.label} = {format_brl(found.value_milli)}",
                "ok",
            )
        except fipe.FipeError as exc:
            flash(str(exc), "error")
        return redirect(url_for("asset_form", asset_id=asset_id) + "#fipe")

    @app.post("/patrimonio/fipe/atualizar")
    def fipe_refresh():
        errors = fipe.refresh_all(db(), date.today(), max_age_days=0)
        for e in errors:
            flash(e, "error")
        if not errors:
            flash("🚗 Valores FIPE atualizados.", "ok")
        return redirect(url_for("patrimony") + "#bens")
