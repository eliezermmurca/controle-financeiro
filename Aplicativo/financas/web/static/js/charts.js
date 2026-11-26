/* ECharts helpers themed from the CSS variables. Values arrive in reais (display only). */
(function () {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  const hidden = () => document.documentElement.dataset.privacy === "on";
  const money = (v) => (v === null || v === undefined ? "—" : hidden() ? "R$ •••" : brl.format(v));
  const instances = {};

  function theme() {
    return {
      text: css("--text"), muted: css("--muted"), border: css("--border"),
      income: css("--income"), expense: css("--expense"), accent: css("--accent"),
      palette: [css("--accent"), css("--income"), css("--warn"), css("--expense"),
        "#38BDF8", "#F472B6", "#A3E635", "#FB923C", "#94A3B8", "#2DD4BF"],
    };
  }

  function base(t) {
    return {
      color: t.palette,
      animationDuration: 900,
      animationEasing: "cubicOut",
      textStyle: { color: t.text, fontFamily: css("--font") },
      grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
      tooltip: { trigger: "axis", valueFormatter: money, backgroundColor: css("--surface-2"),
        borderColor: t.border, textStyle: { color: t.text } },
      legend: { textStyle: { color: t.muted }, top: 0 },
    };
  }

  function axis(t, type, data) {
    return { type, data, axisLine: { lineStyle: { color: t.border } },
      axisLabel: { color: t.muted, formatter: type === "value" ? (v) => v.toLocaleString("pt-BR") : undefined }, splitLine: { lineStyle: { color: t.border } } };
  }

  function draw(id, option) {
    const el = document.getElementById(id);
    if (!el) return;
    if (instances[id]) instances[id].dispose();
    instances[id] = echarts.init(el, null, { renderer: "svg" });
    instances[id].setOption(option);
  }

  function empty(id, items) {
    const el = document.getElementById(id);
    if (el && (!items || !items.length)) {
      el.innerHTML = '<p class="muted empty-chart">Sem dados neste período.</p>';
      return true;
    }
    return false;
  }

  window.addEventListener("resize", () => Object.values(instances).forEach((i) => i.resize()));

  window.Charts = {
    monthly(id, rows) {
      if (empty(id, rows)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        xAxis: axis(t, "category", rows.map((r) => r.label)),
        yAxis: axis(t, "value"),
        series: [
          { name: "Receitas", type: "bar", data: rows.map((r) => r.income), itemStyle: { color: t.income, borderRadius: 4 } },
          { name: "Gastos", type: "bar", data: rows.map((r) => r.expense), itemStyle: { color: t.expense, borderRadius: 4 } },
          { name: "Resultado", type: "line", data: rows.map((r) => r.result), itemStyle: { color: t.accent }, smooth: true },
        ],
      }));
    },
    donut(id, items) {
      if (empty(id, items)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        tooltip: { trigger: "item", valueFormatter: money },
        legend: { show: false },
        series: [{ type: "pie", radius: ["45%", "72%"], data: items,
          label: { color: t.muted, formatter: "{b}\n{d}%" }, itemStyle: { borderColor: css("--surface"), borderWidth: 2 } }],
      }));
    },
    hbars(id, items) {
      if (empty(id, items)) return;
      const t = theme();
      const rows = items.slice().reverse();
      draw(id, Object.assign(base(t), {
        legend: { show: false },
        xAxis: axis(t, "value"),
        yAxis: axis(t, "category", rows.map((r) => r.name)),
        series: [{ type: "bar", data: rows.map((r) => r.value), itemStyle: { color: t.accent, borderRadius: 4 } }],
      }));
    },
    bars(id, items) {
      if (empty(id, items)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        legend: { show: false },
        xAxis: axis(t, "category", items.map((r) => r.name)),
        yAxis: axis(t, "value"),
        series: [{ type: "bar", data: items.map((r) => r.value), itemStyle: { color: t.accent, borderRadius: 4 } }],
      }));
    },
    pace(id, p) {
      if (empty(id, p.days)) return;
      const t = theme();
      const series = [{ name: "Gasto acumulado", type: "line", data: p.spent, itemStyle: { color: t.expense }, areaStyle: { opacity: 0.08 } }];
      if (p.budget.some((v) => v !== null)) {
        series.push({ name: "Ritmo do orçamento", type: "line", data: p.budget, lineStyle: { type: "dashed" }, itemStyle: { color: t.muted }, symbol: "none" });
      }
      draw(id, Object.assign(base(t), { xAxis: axis(t, "category", p.days), yAxis: axis(t, "value"), series }));
    },
    signedBars(id, items) {
      if (empty(id, items)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        legend: { show: false },
        xAxis: axis(t, "category", items.map((r) => r.name)),
        yAxis: axis(t, "value"),
        series: [{ type: "bar", data: items.map((r) => ({ value: r.value,
          itemStyle: { color: r.value < 0 ? t.expense : t.income, borderRadius: 4 } })) }],
      }));
    },
    calendar(id, c) {
      if (empty(id, c.data)) return;
      const t = theme();
      const max = Math.max(...c.data.map((d) => d[1]), 1);
      draw(id, {
        tooltip: { formatter: (p) => `${p.value[0].split("-").reverse().join("/")}: ${money(p.value[1])}` },
        visualMap: { min: 0, max, show: false, inRange: { color: [css("--surface-2"), t.accent] } },
        calendar: { range: [c.start, c.end], cellSize: ["auto", 16], left: 40, right: 10, top: 24,
          itemStyle: { color: css("--surface"), borderColor: t.border },
          splitLine: { lineStyle: { color: t.border } },
          dayLabel: { firstDay: 0, nameMap: ["D", "S", "T", "Q", "Q", "S", "S"], color: t.muted },
          monthLabel: { nameMap: ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"], color: t.muted },
          yearLabel: { show: false } },
        series: [{ type: "heatmap", coordinateSystem: "calendar", data: c.data }],
      });
    },
    budget(id, rows) {
      if (empty(id, rows)) return;
      const t = theme();
      const sorted = rows.slice().sort((a, b) => a.actual / (a.limit || 1) - b.actual / (b.limit || 1));
      draw(id, Object.assign(base(t), {
        xAxis: axis(t, "value"),
        yAxis: axis(t, "category", sorted.map((r) => r.name)),
        series: [
          { name: "Limite", type: "bar", data: sorted.map((r) => r.limit), itemStyle: { color: css("--surface-2"), borderRadius: 4 }, barGap: "-100%" },
          { name: "Gasto", type: "bar", data: sorted.map((r) => ({ value: r.actual,
            itemStyle: { borderRadius: 4, color: r.actual > r.limit ? t.expense : r.actual > 0.8 * r.limit ? css("--warn") : t.income } })) },
        ],
      }));
    },
    goal(id, g) {
      if (empty(id, g.labels)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        xAxis: axis(t, "category", g.labels),
        yAxis: axis(t, "value"),
        series: [
          { name: "Resultado", type: "bar", data: g.values.map((v) => ({ value: v,
            itemStyle: { color: v >= g.goal ? t.income : v >= 0 ? css("--warn") : t.expense, borderRadius: 4 } })) },
          { name: "Meta", type: "line", data: g.labels.map(() => g.goal), symbol: "none", lineStyle: { type: "dashed" }, itemStyle: { color: t.accent } },
        ],
      }));
    },
    stacked(id, w) {
      if (empty(id, w.months)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        xAxis: axis(t, "category", w.months),
        yAxis: axis(t, "value"),
        series: w.classes.map((c) => ({ name: c, type: "line", stack: "total", areaStyle: { opacity: 0.35 },
          data: w.values.map((v) => v[c] || 0), symbol: "none" })),
      }));
    },
    financing(id, f) {
      if (empty(id, f.months)) return;
      const t = theme();
      draw(id, Object.assign(base(t), {
        xAxis: axis(t, "category", f.months.map((m) => `${m}º`)),
        yAxis: [axis(t, "value"), Object.assign(axis(t, "value"), { splitLine: { show: false } })],
        series: [
          { name: "Parcela", type: "line", data: f.installment, itemStyle: { color: t.expense }, symbol: "none" },
          { name: "Juros na parcela", type: "line", data: f.interest, itemStyle: { color: css("--warn") }, symbol: "none" },
          { name: "Saldo devedor", type: "line", yAxisIndex: 1, data: f.balance, itemStyle: { color: t.accent },
            areaStyle: { opacity: 0.12 }, symbol: "none" },
        ],
      }));
    },
    projection(id, p) {
      if (empty(id, p.ages)) return;
      const t = theme();
      const maxContribution = Math.max(...(p.contributions || [0]).filter((v) => v !== null), 1);
      draw(id, Object.assign(base(t), {
        grid: { left: 8, right: 16, top: 48, bottom: 8, containLabel: true },
        xAxis: axis(t, "category", p.ages),
        yAxis: [axis(t, "value"), Object.assign(axis(t, "value"), { splitLine: { show: false }, max: Math.ceil(maxContribution * 3) })],
        series: [
          { name: "Patrimônio projetado", type: "line", data: p.values, itemStyle: { color: t.accent }, areaStyle: { opacity: 0.1 }, symbol: "none" },
          { name: "Capital necessário", type: "line", data: p.ages.map(() => p.required), lineStyle: { type: "dashed" }, itemStyle: { color: t.income }, symbol: "none" },
          ...(p.contributions ? [{ name: "Aporte mensal (eixo direito)", type: "line", step: "end", yAxisIndex: 1,
            data: p.contributions, symbol: "none", itemStyle: { color: css("--warn") }, areaStyle: { opacity: 0.12 } }] : []),
        ],
      }));
    },
  };
})();
