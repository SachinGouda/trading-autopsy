/* Trading Autopsy — Interactive Dashboard & Wrapped Story Controller */

const state = {
  report: null,
  personas: [],
  activePersona: "revenge_trader",
  ledgerFilter: "all",
  slideIdx: 0,
  charts: {},
  isStaticDemo: Boolean(window.__STATIC_DEMO_DATA__),
};

const $ = (id) => document.getElementById(id);

function fmtINR(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val < 0 ? "-" : "";
  const abs = Math.abs(val);
  if (abs >= 100000) return `${sign}₹${(abs / 100000).toFixed(2)}L`;
  return `${sign}₹${Math.round(abs).toLocaleString("en-IN")}`;
}

function fmtSignedINR(val) {
  if (val > 0) return `+${fmtINR(val)}`;
  return fmtINR(val);
}

function fmtDuration(mins) {
  if (mins === null || mins === undefined) return "—";
  if (mins < 60) return `${Math.round(mins)}m`;
  if (mins < 60 * 24) return `${(mins / 60).toFixed(1)}h`;
  return `${(mins / (60 * 24)).toFixed(1)}d`;
}

function fmtShortTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function showAlert(msg, kind = "error") {
  const el = $("alert-banner");
  el.textContent = msg;
  el.className = `alert-banner ${kind === "info" ? "info" : ""}`;
  el.classList.remove("hidden");
}

function hideAlert() {
  $("alert-banner").classList.add("hidden");
}

function setLoading(on) {
  $("loading-state").classList.toggle("hidden", !on);
  if (on) {
    $("dashboard").classList.add("hidden");
    $("empty-state").classList.add("hidden");
  }
}

async function init() {
  setupTabs();
  setupCsvUpload();
  setupWrappedModal();
  setupLedgerFilters();

  $("run-kite-live-btn").addEventListener("click", runLiveKiteAutopsy);
  $("load-sample-csv-btn").addEventListener("click", runSampleCsvAutopsy);
  $("empty-try-demo-btn").addEventListener("click", () => {
    switchTab("demo");
    loadDemoPersona(state.activePersona);
  });
  $("empty-try-csv-btn").addEventListener("click", runSampleCsvAutopsy);
  $("copy-summary-btn").addEventListener("click", copyShareableSummary);

  await checkKiteStatus();
  await loadPersonaCatalog();
  await loadDemoPersona("revenge_trader");
}

function setupTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-content").forEach((c) => {
    c.classList.toggle("active", c.id === `tab-${tabName}`);
  });
}

async function checkKiteStatus() {
  const pill = $("kite-status-pill");
  const txt = $("kite-status-text");
  if (state.isStaticDemo) {
    pill.className = "status-pill status-warn";
    txt.textContent = "Static Demo Mode";
    return;
  }
  try {
    const res = await fetch("/api/kite/status");
    const data = await res.json();
    if (data.connected) {
      pill.className = "status-pill status-ok";
      txt.textContent = `Kite CLI v${data.version || ""} Connected`;
    } else {
      pill.className = "status-pill status-warn";
      txt.textContent = data.installed ? "Kite CLI (Session Offline)" : "Kite CLI Not Found";
    }
  } catch {
    pill.className = "status-pill status-warn";
    txt.textContent = "Kite CLI Unavailable";
  }
}

async function loadPersonaCatalog() {
  if (state.isStaticDemo) {
    state.personas = window.__STATIC_DEMO_DATA__.personas;
  } else {
    const res = await fetch("/api/personas");
    const data = await res.json();
    state.personas = data.personas || [];
  }

  const grid = $("persona-grid");
  grid.innerHTML = "";
  state.personas.forEach((p) => {
    const btn = document.createElement("button");
    btn.className = `persona-card ${p.id === state.activePersona ? "active" : ""}`;
    btn.dataset.id = p.id;
    btn.innerHTML = `
      <span class="persona-badge">${p.badge}</span>
      <div class="persona-name">${p.name}</div>
      <div class="persona-tagline">${p.tagline}</div>
    `;
    btn.addEventListener("click", () => loadDemoPersona(p.id));
    grid.appendChild(btn);
  });
}

async function loadDemoPersona(personaId) {
  state.activePersona = personaId;
  document.querySelectorAll(".persona-card").forEach((c) => {
    c.classList.toggle("active", c.dataset.id === personaId);
  });
  hideAlert();
  setLoading(true);
  try {
    let report;
    if (state.isStaticDemo) {
      report = window.__STATIC_DEMO_DATA__.reports[personaId];
    } else {
      const res = await fetch(`/api/autopsy/demo/${encodeURIComponent(personaId)}`);
      if (!res.ok) throw new Error((await res.json()).detail || "Failed to load demo persona.");
      report = await res.json();
    }
    renderReport(report);
  } catch (err) {
    showAlert(err.message);
  } finally {
    setLoading(false);
  }
}

function setupCsvUpload() {
  const dropzone = $("csv-dropzone");
  const input = $("csv-file-input");

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    const file = e.dataTransfer.files?.[0];
    if (file) uploadCsvFile(file);
  });
  input.addEventListener("change", () => {
    if (input.files?.[0]) {
      uploadCsvFile(input.files[0]);
      input.value = "";
    }
  });
}

async function uploadCsvFile(file) {
  if (state.isStaticDemo) {
    showAlert("Run Trading Autopsy locally with FastAPI to analyze your private Console CSV.", "info");
    return;
  }
  hideAlert();
  setLoading(true);
  try {
    const form = new FormData();
    form.append("file", file);
    form.append("enrich_with_kite", $("csv-enrich-toggle").checked ? "true" : "false");
    const res = await fetch("/api/autopsy/csv", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "CSV analysis failed.");
    renderReport(data);
    if (data.enrichment_notes?.length) {
      showAlert(data.enrichment_notes.join(" · "), "info");
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    setLoading(false);
  }
}

async function runSampleCsvAutopsy() {
  if (state.isStaticDemo) {
    loadDemoPersona("revenge_trader");
    return;
  }
  hideAlert();
  setLoading(true);
  try {
    const enrich = $("csv-enrich-toggle").checked ? "true" : "false";
    const res = await fetch(`/api/autopsy/sample-csv?enrich_with_kite=${enrich}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to load sample CSV.");
    renderReport(data);
  } catch (err) {
    showAlert(err.message);
  } finally {
    setLoading(false);
  }
}

async function runLiveKiteAutopsy() {
  if (state.isStaticDemo) {
    showAlert("Run Trading Autopsy locally with `kite-cli` installed to connect your live account in read-only mode.", "info");
    return;
  }
  hideAlert();
  setLoading(true);
  try {
    const res = await fetch("/api/autopsy/kite?enrich_candles=true", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not fetch live Kite trades.");
    renderReport(data);
    if (data.enrichment_notes?.length) {
      showAlert(data.enrichment_notes.join(" · "), "info");
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    setLoading(false);
  }
}

function renderReport(report) {
  state.report = report;
  $("open-wrapped-btn").disabled = !report.has_round_trips;

  if (!report.has_round_trips) {
    $("dashboard").classList.add("hidden");
    $("empty-state").classList.remove("hidden");
    $("empty-message").textContent = report.message || "No completed round-trip trades found.";
    return;
  }

  $("empty-state").classList.add("hidden");
  $("dashboard").classList.remove("hidden");

  const { archetype, summary, biases, charts, spotlights } = report;

  // Hero
  $("source-pill").textContent = report.source_label;
  $("candle-pill").textContent = summary.candles_enriched
    ? "✓ OHLCV Candle Enriched"
    : "Trades Only (No Candle Enrichment)";
  $("archetype-name").textContent = archetype.name;
  $("archetype-sub").textContent = archetype.subtitle;

  // Health ring
  const score = archetype.health_score;
  $("health-score-val").textContent = score;
  const arc = $("health-ring-arc");
  const circumference = 2 * Math.PI * 52;
  arc.style.strokeDashoffset = String(circumference * (1 - score / 100));
  arc.style.stroke = score >= 70 ? "#0f766e" : score >= 45 ? "#b45309" : "#d94626";

  $("tax-value").textContent = fmtINR(summary.behavior_tax_inr);

  // KPI Strip
  const kpis = [
    {
      label: "Gross P&L",
      tip: "Realized P&L across FIFO-matched completed round-trips before brokerage, STT, GST, and DP charges.",
      tipAlign: "tip-left",
      val: fmtSignedINR(summary.gross_pnl),
      cls: summary.gross_pnl >= 0 ? "pos" : "neg",
      sub: `${summary.total_round_trips} round-trips (${summary.winners}W / ${summary.losers}L)`,
    },
    {
      label: "Disciplined Counterfactual",
      tip: "What your cumulative Gross P&L would have been if every trade flagged as Revenge or FOMO had been skipped.",
      tipAlign: "",
      val: fmtSignedINR(summary.clean_pnl),
      cls: summary.clean_pnl >= 0 ? "pos" : "neg",
      sub: "If Revenge & FOMO trades were skipped",
    },
    {
      label: "Win Rate · Profit Factor",
      tip: "Win Rate = % of closed trades in profit. Profit Factor = Total Gross Profits ÷ Total Gross Losses (e.g., 2.0× means ₹2 earned per ₹1 lost).",
      tipAlign: "",
      val: `${summary.win_rate}% · ${summary.profit_factor}×`,
      cls: "",
      sub: `Avg Win ${fmtINR(summary.avg_win)} · Avg Loss ${fmtINR(summary.avg_loss)}`,
    },
    {
      label: "Hold Time (Win vs Loss)",
      tip: "Average holding duration of winning trades vs. losing trades. Ratio > 1.5× indicates holding losers much longer than winners (Disposition Effect).",
      tipAlign: "",
      val: `${fmtDuration(summary.avg_win_hold_mins)} / ${fmtDuration(summary.avg_loss_hold_mins)}`,
      cls: summary.hold_ratio > 1.5 ? "neg" : "pos",
      sub: `Losers held ${summary.hold_ratio}× relative to winners`,
    },
    {
      label: "Emotional Flags",
      tip: "🔥 Revenge: re-entering ≤15m after a loss at ≥1.25× size (or same symbol ≤10m). ⚡ FOMO: buying in the top 20% of a ≥1.6× volume-spike candle.",
      tipAlign: "tip-right",
      val: `${summary.revenge_count} 🔥 · ${summary.fomo_count} ⚡`,
      cls: summary.revenge_count + summary.fomo_count > 3 ? "neg" : "pos",
      sub: `${fmtINR(summary.left_on_table_inr)} post-exit drift left on table`,
    },
  ];
  $("kpi-strip").innerHTML = kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label">
          <span>${k.label}</span>
          <span class="info-tip ${k.tipAlign}" tabindex="0" aria-label="${k.label} info" data-tip="${k.tip}">i</span>
        </div>
        <div class="kpi-val ${k.cls}">${k.val}</div>
        <div class="kpi-sub">${k.sub}</div>
      </div>`
    )
    .join("");

  // Counterfactual badge
  const diff = summary.clean_pnl - summary.gross_pnl;
  const cfBadge = $("counterfactual-badge");
  if (diff > 0) {
    cfBadge.className = "chip chip-emerald";
    cfBadge.textContent = `+${fmtINR(diff)} Hidden Edge Unlocked`;
  } else {
    cfBadge.className = "chip chip-cyan";
    cfBadge.textContent = "Zero Emotional Drag";
  }

  renderCharts(charts);
  renderSpotlights(spotlights);
  renderBiases(biases);
  state.ledgerFilter = "all";
  document.querySelectorAll("#ledger-filters .pill").forEach((p) => {
    p.classList.toggle("active", p.dataset.filter === "all");
  });
  renderLedger();
}

function destroyChart(key) {
  if (state.charts[key]) {
    state.charts[key].destroy();
    delete state.charts[key];
  }
}

function renderCharts(charts) {
  Chart.defaults.color = "#52504a";
  Chart.defaults.borderColor = "rgba(20, 20, 19, 0.08)";
  Chart.defaults.font.family = "Inter, sans-serif";

  // 1. Equity Curve vs Clean Counterfactual
  destroyChart("equity");
  const eqCtx = $("equity-chart").getContext("2d");
  const gradClean = eqCtx.createLinearGradient(0, 0, 0, 300);
  gradClean.addColorStop(0, "rgba(15, 118, 110, 0.16)");
  gradClean.addColorStop(1, "rgba(15, 118, 110, 0.0)");

  const eq = charts.equity_curve;
  state.charts.equity = new Chart(eqCtx, {
    type: "line",
    data: {
      labels: eq.map((d) => d.label),
      datasets: [
        {
          label: "Disciplined Counterfactual (No Revenge/FOMO)",
          data: eq.map((d) => d.clean_pnl),
          borderColor: "#0f766e",
          backgroundColor: gradClean,
          borderWidth: 2.25,
          borderDash: [6, 4],
          fill: true,
          tension: 0.22,
          pointRadius: 2,
          pointBackgroundColor: "#0f766e",
        },
        {
          label: "Actual Realized P&L",
          data: eq.map((d) => d.real_pnl),
          borderColor: "#141413",
          backgroundColor: "transparent",
          borderWidth: 2.5,
          tension: 0.22,
          pointRadius: eq.map((d) => (d.flagged ? 5 : 2)),
          pointBackgroundColor: eq.map((d) => (d.flagged ? "#d94626" : "#141413")),
          pointBorderColor: eq.map((d) => (d.flagged ? "#fbf9f4" : "#141413")),
          pointBorderWidth: eq.map((d) => (d.flagged ? 1.5 : 0)),
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { position: "top", labels: { usePointStyle: true, padding: 16, color: "#141413" } },
        tooltip: {
          backgroundColor: "#141413",
          titleColor: "#fbf9f4",
          bodyColor: "#f4f1ea",
          padding: 10,
          cornerRadius: 2,
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${fmtSignedINR(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: { ticks: { maxTicksLimit: 10, color: "#78736a" }, grid: { display: false } },
        y: { ticks: { callback: (v) => fmtINR(v), color: "#52504a" } },
      },
    },
  });

  // 2. DNA Radar
  destroyChart("dna");
  state.charts.dna = new Chart($("dna-chart").getContext("2d"), {
    type: "radar",
    data: {
      labels: charts.dna_radar.labels,
      datasets: [
        {
          label: "Behavioral DNA",
          data: charts.dna_radar.values,
          borderColor: "#1e3a5f",
          backgroundColor: "rgba(30, 58, 95, 0.14)",
          borderWidth: 2.25,
          pointBackgroundColor: "#d94626",
          pointBorderColor: "#fbf9f4",
          pointRadius: 3.5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        r: {
          min: 0,
          max: 100,
          ticks: { stepSize: 25, backdropColor: "transparent", color: "#78736a" },
          grid: { color: "rgba(20, 20, 19, 0.1)" },
          angleLines: { color: "rgba(20, 20, 19, 0.1)" },
          pointLabels: { color: "#141413", font: { size: 12, weight: 600 } },
        },
      },
    },
  });

  // 3. Session Giveback Bar
  destroyChart("session");
  const sess = charts.time_of_day;
  state.charts.session = new Chart($("session-chart").getContext("2d"), {
    type: "bar",
    data: {
      labels: sess.map((s) => s.window),
      datasets: [
        {
          label: "Session P&L",
          data: sess.map((s) => s.pnl),
          backgroundColor: sess.map((s) => (s.pnl >= 0 ? "#0f766e" : "#d94626")),
          borderRadius: 2,
          barPercentage: 0.62,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#141413",
          titleColor: "#fbf9f4",
          bodyColor: "#f4f1ea",
          cornerRadius: 2,
          callbacks: {
            afterLabel: (ctx) => {
              const item = sess[ctx.dataIndex];
              return `${item.trades} trades · ${item.win_rate}% win rate`;
            },
            label: (ctx) => `P&L: ${fmtSignedINR(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: "#52504a" } },
        y: { ticks: { callback: (v) => fmtINR(v), color: "#52504a" } },
      },
    },
  });

  // 4. Post-Exit Drift Curve
  destroyChart("drift");
  const drift = charts.post_exit_drift;
  state.charts.drift = new Chart($("drift-chart").getContext("2d"), {
    type: "line",
    data: {
      labels: drift.labels,
      datasets: [
        {
          label: "After Winning Exits (%)",
          data: drift.winners,
          borderColor: "#b45309",
          backgroundColor: "rgba(180, 83, 9, 0.11)",
          borderWidth: 2.25,
          fill: true,
          tension: 0.25,
          spanGaps: true,
          pointBackgroundColor: "#b45309",
        },
        {
          label: "After Losing Exits (%)",
          data: drift.losers,
          borderColor: "#78736a",
          borderWidth: 2,
          borderDash: [5, 4],
          tension: 0.25,
          spanGaps: true,
          pointBackgroundColor: "#78736a",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { usePointStyle: true, color: "#141413" } },
        tooltip: {
          backgroundColor: "#141413",
          titleColor: "#fbf9f4",
          bodyColor: "#f4f1ea",
          cornerRadius: 2,
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${ctx.parsed.y > 0 ? "+" : ""}${ctx.parsed.y}%`,
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: "#52504a" } },
        y: { ticks: { callback: (v) => `${v > 0 ? "+" : ""}${v}%`, color: "#52504a" } },
      },
    },
  });
}

function renderSpotlights(spotlights) {
  const items = [];
  if (spotlights.best_trade) {
    const t = spotlights.best_trade;
    items.push({
      tag: "Cleanest Winner",
      color: "var(--emerald)",
      title: `${t.symbol} (${t.direction})`,
      meta: `${fmtShortTime(t.entry_time)} · held ${fmtDuration(t.holding_minutes)}`,
      val: fmtSignedINR(t.gross_pnl),
      valCls: "pos",
    });
  }
  if (spotlights.worst_revenge) {
    const t = spotlights.worst_revenge;
    items.push({
      tag: "Sharpest Revenge Trade",
      color: "var(--rose)",
      title: `${t.symbol} · ${t.revenge_gap_minutes}m after loss (${t.revenge_size_ratio}× size)`,
      meta: `${fmtShortTime(t.entry_time)} · held ${fmtDuration(t.holding_minutes)}`,
      val: fmtSignedINR(t.gross_pnl),
      valCls: "neg",
    });
  } else if (spotlights.worst_trade) {
    const t = spotlights.worst_trade;
    items.push({
      tag: "Largest Loss",
      color: "var(--rose)",
      title: `${t.symbol} (${t.direction})`,
      meta: `${fmtShortTime(t.entry_time)} · held ${fmtDuration(t.holding_minutes)}`,
      val: fmtSignedINR(t.gross_pnl),
      valCls: "neg",
    });
  }
  if (spotlights.biggest_regret && spotlights.biggest_regret.left_on_table_inr > 0) {
    const t = spotlights.biggest_regret;
    items.push({
      tag: "Biggest 'Sold Too Early' Regret",
      color: "var(--amber)",
      title: `${t.symbol} rallied +${t.post_exit_5d_pct ?? t.post_exit_1d_pct ?? 0}% after exit`,
      meta: `Booked ${fmtSignedINR(t.gross_pnl)} in ${fmtDuration(t.holding_minutes)}`,
      val: `~${fmtINR(t.left_on_table_inr)} missed`,
      valCls: "",
    });
  }

  $("spotlights-list").innerHTML = items
    .map(
      (i) => `
      <div class="spotlight-item">
        <div>
          <div class="spotlight-tag" style="color:${i.color}">${i.tag}</div>
          <div class="spotlight-title">${i.title}</div>
          <div class="spotlight-meta">${i.meta}</div>
        </div>
        <div class="spotlight-val ${i.valCls}">${i.val}</div>
      </div>`
    )
    .join("");
}

function renderBiases(biases) {
  $("biases-grid").innerHTML = biases
    .map((b) => {
      const barColor = b.severity === "high" ? "#d94626" : b.severity === "medium" ? "#b45309" : "#0f766e";
      return `
        <article class="bias-card glass">
          <div class="bias-top">
            <div>
              <div class="bias-title">${b.title}</div>
              <div class="bias-metric">${b.headline_metric}</div>
            </div>
            <span class="severity-badge sev-${b.severity}">${b.severity} · ${b.score}</span>
          </div>
          <div class="score-bar-track">
            <div class="score-bar-fill" style="width:${b.score}%; background:${barColor}"></div>
          </div>
          <p class="bias-verdict">${b.verdict}</p>
          <div class="bias-fix"><strong>Pattern Breakdown:</strong> ${b.observation_note || b.actionable_fix || ""}</div>
        </article>`;
    })
    .join("");
}

function setupLedgerFilters() {
  document.querySelectorAll("#ledger-filters .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.ledgerFilter = pill.dataset.filter;
      document.querySelectorAll("#ledger-filters .pill").forEach((p) => {
        p.classList.toggle("active", p === pill);
      });
      renderLedger();
    });
  });
}

function renderLedger() {
  if (!state.report?.round_trips) return;
  const rows = state.report.round_trips.filter((r) => {
    switch (state.ledgerFilter) {
      case "revenge":
        return r.is_revenge;
      case "fomo":
        return r.is_fomo;
      case "early":
        return r.tags.includes("Sold Too Early");
      case "winner":
        return r.is_winner;
      case "loser":
        return !r.is_winner;
      default:
        return true;
    }
  });

  const tbody = $("ledger-tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--ink-muted);padding:24px;">No trades match this filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const tagsHtml = r.tags.length
        ? r.tags
            .map((t) => {
              const cls = t.includes("Revenge")
                ? "tag-revenge"
                : t.includes("FOMO")
                ? "tag-fomo"
                : "tag-early";
              return `<span class="tag-chip ${cls}">${t}</span>`;
            })
            .join("")
        : `<span class="tag-chip tag-clean">Clean</span>`;

      const drift1d =
        r.post_exit_1d_pct === null || r.post_exit_1d_pct === undefined
          ? "—"
          : `${r.post_exit_1d_pct > 0 ? "+" : ""}${r.post_exit_1d_pct}%`;
      const vol =
        r.entry_vol_ratio === null || r.entry_vol_ratio === undefined
          ? "—"
          : `${r.entry_vol_ratio}×`;

      return `
        <tr>
          <td><strong>${r.symbol}</strong> <span style="color:var(--ink-muted);font-size:0.75rem">${r.direction}</span></td>
          <td style="color:var(--ink-soft)">${fmtShortTime(r.entry_time)} → ${fmtShortTime(r.exit_time)}</td>
          <td>${fmtDuration(r.holding_minutes)}</td>
          <td class="num">${r.quantity}</td>
          <td class="num ${r.gross_pnl >= 0 ? "pos" : "neg"}"><strong>${fmtSignedINR(r.gross_pnl)}</strong></td>
          <td class="num">${drift1d}</td>
          <td class="num">${vol}</td>
          <td>${tagsHtml}</td>
        </tr>`;
    })
    .join("");
}

/* Spotify-Wrapped Story Modal */
function setupWrappedModal() {
  $("open-wrapped-btn").addEventListener("click", openWrapped);
  $("hero-wrapped-btn").addEventListener("click", openWrapped);
  $("wrapped-close").addEventListener("click", closeWrapped);
  $("wrapped-backdrop").addEventListener("click", closeWrapped);
  $("slide-prev").addEventListener("click", () => goSlide(state.slideIdx - 1));
  $("slide-next").addEventListener("click", () => {
    const total = state.report?.wrapped_slides?.length || 0;
    if (state.slideIdx >= total - 1) closeWrapped();
    else goSlide(state.slideIdx + 1);
  });

  document.addEventListener("keydown", (e) => {
    if ($("wrapped-modal").classList.contains("hidden")) return;
    if (e.key === "Escape") closeWrapped();
    if (e.key === "ArrowRight") goSlide(state.slideIdx + 1);
    if (e.key === "ArrowLeft") goSlide(state.slideIdx - 1);
  });
}

function openWrapped() {
  if (!state.report?.wrapped_slides?.length) return;
  state.slideIdx = 0;
  $("wrapped-modal").classList.remove("hidden");
  renderSlide();
}

function closeWrapped() {
  $("wrapped-modal").classList.add("hidden");
}

function goSlide(idx) {
  const total = state.report?.wrapped_slides?.length || 0;
  if (idx < 0 || idx >= total) return;
  state.slideIdx = idx;
  renderSlide();
}

function renderSlide() {
  const slides = state.report.wrapped_slides;
  const s = slides[state.slideIdx];

  $("wrapped-progress").innerHTML = slides
    .map((_, i) => `<div class="prog-seg ${i <= state.slideIdx ? "active" : ""}"></div>`)
    .join("");

  const card = $("wrapped-slide-card");
  card.className = `wrapped-slide-card accent-${s.accent || "violet"}`;
  $("slide-kicker").textContent = s.kicker;
  $("slide-title").textContent = s.title;
  $("slide-stat").textContent = s.big_stat;
  $("slide-stat-label").textContent = s.stat_label;
  $("slide-body").textContent = s.body;
  $("slide-counter").textContent = `${state.slideIdx + 1} / ${slides.length}`;
  $("slide-prev").disabled = state.slideIdx === 0;
  $("slide-next").textContent = state.slideIdx === slides.length - 1 ? "Done ✓" : "Next →";
}

async function copyShareableSummary() {
  if (!state.report?.has_round_trips) return;
  const r = state.report;
  const s = r.summary;
  const text = [
    `🩺 Trading Autopsy (${r.source_label})`,
    `Archetype: ${r.archetype.name} — Behavioral Health: ${r.archetype.health_score}/100`,
    `Round-trips: ${s.total_round_trips} | Win Rate: ${s.win_rate}% | Profit Factor: ${s.profit_factor}x`,
    `Behavioral Tax (Revenge + FOMO): ${fmtINR(s.behavior_tax_inr)}`,
    `Hold Ratio (Losers vs Winners): ${s.hold_ratio}x`,
    `Built locally on Zerodha's open-source kite-cli (read-only).`,
  ].join("\n");

  try {
    await navigator.clipboard.writeText(text);
    const btn = $("copy-summary-btn");
    const old = btn.textContent;
    btn.textContent = "✓ Copied!";
    setTimeout(() => (btn.textContent = old), 1800);
  } catch {
    showAlert("Could not access clipboard automatically.", "info");
  }
}

document.addEventListener("DOMContentLoaded", init);
