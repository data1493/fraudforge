/* Phase 7 SPA. No Strength / package builder / gate logic here — API only. */
(function () {
  const panels = document.querySelectorAll("[data-panel]");
  const tabs = document.querySelectorAll("[data-tab]");

  function show(name) {
    tabs.forEach((tab) => tab.classList.toggle("is-on", tab.dataset.tab === name));
    panels.forEach((panel) => {
      const on = panel.dataset.panel === name;
      panel.classList.toggle("is-on", on);
      panel.hidden = !on;
    });
    if (location.hash.replace("#", "") !== name) {
      history.replaceState(null, "", "#" + name);
    }
    if (name === "review" && typeof refreshReview === "function") {
      refreshReview();
    }
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => show(tab.dataset.tab)));
  /* A Set, not an object: #constructor / #__proto__ / #toString are not tabs. */
  const allowed = new Set([
    "home",
    "demo",
    "builder",
    "review",
    "commercial",
    "people",
    "ml",
    "search",
    "watch",
    "why",
    "enforce",
    "workspaces",
    "similar",
  ]);
  const initial = (location.hash || "#home").replace("#", "") || "home";
  show(allowed.has(initial) ? initial : "home");

  const TAB_FOR = { demo: "demo", builder: "builder", review: "review", commercial: "commercial" };
  /* One-click also lives at POST /api/run/{demo|builder|review|commercial}. */
  const STATUS = { ready: "Ready", running: "Running…", done: "Done", blocked: "Blocked" };
  const CHIP_FOR = {
    demo: "demo-ready",
    builder: "builder-ready",
    review: "review",
    commercial: "commercial",
  };

  function dump(el, data) {
    const pre = el.querySelector("pre") || el.appendChild(document.createElement("pre"));
    pre.classList.remove("empty");
    pre.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  }

  let packEligible = false;

  function setDownloadEnabled(on) {
    packEligible = !!on;
    const btn = document.getElementById("btn-download");
    const help = document.getElementById("download-help");
    if (btn) {
      btn.disabled = !packEligible;
      btn.classList.toggle("dead", !packEligible);
    }
    if (help) {
      help.hidden = packEligible;
      help.textContent = "No pack to download yet";
    }
  }

  function setBusy(busy) {
    document.querySelectorAll("[data-action], [data-run]").forEach((btn) => {
      if (
        btn.dataset.action === "send" ||
        btn.dataset.action === "ml-promote" ||
        btn.classList.contains("dead")
      ) {
        return;
      }
      if (btn.dataset.action === "download") {
        btn.disabled = busy || !packEligible;
        return;
      }
      btn.disabled = busy;
    });
  }

  function chromeStatus(state) {
    if (state === "running") return STATUS.running;
    if (state === "done") return STATUS.done;
    if (state === "blocked" || state === "failed") return STATUS.blocked;
    if (state === "ready" || state === "idle") return STATUS.ready;
    if (state && String(state).indexOf("Blocked") === 0) return STATUS.blocked;
    return state || STATUS.ready;
  }

  function chipClass(status) {
    if (status === STATUS.running) return "running";
    if (status === STATUS.done) return "done";
    if (status === STATUS.blocked || (status && String(status).indexOf("Blocked") === 0)) return "blocked";
    return "ready";
  }

  function setChips(kind, status) {
    const shown = chromeStatus(status);
    document.querySelectorAll("[data-chip='" + kind + "']").forEach((chip) => {
      chip.textContent = shown;
      chip.className = "chip status " + chipClass(shown);
    });
  }

  function setRunStatus(state, text) {
    const shown = chromeStatus(state);
    if (state === "running") {
      Object.values(CHIP_FOR).forEach((kind) => {
        /* Keep other chips; only the active run is marked below. */
      });
    }
    const empty = document.getElementById("progress-empty");
    if (state === "running" && empty) {
      empty.hidden = true;
    }
    if (text && state === "running") {
      const list = document.getElementById("progress-list");
      if (list) {
        list.hidden = false;
        list.innerHTML = "<li>" + ["Run", STATUS.running, "—"].join(" · ") + "</li>";
      }
    }
    return shown;
  }

  function renderProgress(rows) {
    const empty = document.getElementById("progress-empty");
    const list = document.getElementById("progress-list");
    if (!empty || !list) return;
    if (!rows || !rows.length) {
      empty.hidden = false;
      empty.textContent = "No runs yet";
      list.hidden = true;
      list.innerHTML = "";
      return;
    }
    empty.hidden = true;
    list.hidden = false;
    /* Progress rows stay Strength-null. Paint action · status · time only. */
    list.innerHTML = rows
      .map((row) => {
        const line =
          row.display ||
          [(row.chrome && row.chrome.action) || row.action, chromeStatus(row.status), row.at || "—"].join(" · ");
        return "<li>" + escapeText(line) + "</li>";
      })
      .join("");
  }

  function renderArtifactItems(items, helper) {
    const empty = document.getElementById("artifacts-empty");
    const help = document.getElementById("artifacts-help");
    const list = document.getElementById("artifact-list");
    if (!empty || !list) return;
    if (!items || !items.length) {
      empty.hidden = false;
      empty.textContent = "No artifacts yet";
      list.hidden = true;
      list.innerHTML = "";
      if (help) {
        help.hidden = !helper;
        help.textContent = helper || "Nothing landed";
      }
      return;
    }
    empty.hidden = true;
    if (help) {
      help.hidden = !helper;
      help.textContent = helper || "";
    }
    list.hidden = false;
    list.innerHTML = items
      .map((item) => {
        const name = item.name || (item.path ? String(item.path).split("/").pop() : "—");
        const mtime = item.mtime_display || item.mtime || "—";
        const fixture = item.fixture ? "<span class='chip fixture'>Fixture</span>" : "";
        return (
          "<li><span>" +
          escapeText(name) +
          " " +
          fixture +
          "</span><span class='artifact-meta'>" +
          escapeText(mtime) +
          "</span></li>"
        );
      })
      .join("");
  }

  async function loadOps() {
    try {
      const progress = await api("/api/progress");
      renderProgress(progress.rows || []);
    } catch (err) {
      renderProgress([]);
    }
    try {
      const arts = await api("/api/artifacts");
      const items = arts.items || arts.flat || [];
      renderArtifactItems(items, items.length ? "" : arts.nothing_landed || "Nothing landed");
    } catch (err) {
      renderArtifactItems([], "");
    }
  }

  function failText(err) {
    const detail = err && err.detail !== undefined ? err.detail : err;
    if (!detail) return "Run failed.";
    if (typeof detail === "string") return detail;
    if (detail.display && detail.display.summary) return detail.display.summary;
    if (detail.error) return detail.error;
    if (detail.summary) return detail.summary;
    return "Run failed.";
  }

  function renderArtifacts(hostId, items) {
    const host = document.getElementById(hostId);
    if (!host) return;
    if (!items || !items.length) {
      host.innerHTML = '<p class="empty">No artifacts from this run.</p>';
      return;
    }
    host.innerHTML = items
      .map((item) => {
        const bin = item.bin || "";
        const path = item.path || item.name || "";
        const flag = item.fixture ? '<span class="chip fixture">Fixture</span>' : "";
        const score =
          typeof item.strength === "number"
            ? '<span class="chip mute">Package score ' + escapeText(item.strength) + "</span>"
            : "";
        return (
          '<div class="artifact' +
          (item.fixture ? " fixture" : "") +
          '"><span class="bin">' +
          escapeText(bin) +
          "</span><code>" +
          escapeText(path) +
          "</code>" +
          flag +
          score +
          "</div>"
        );
      })
      .join("");
  }

  function renderHomeArtifacts(bundle) {
    const host = document.getElementById("home-artifacts");
    if (!host || !bundle) return;
    const rows = []
      .concat(bundle.drafts || [])
      .concat(bundle.ready_for_review || [])
      .concat(bundle.hunger || [])
      .concat(bundle.snapshot || []);
    if (!rows.length) {
      host.innerHTML = '<p class="empty">No artifacts yet</p>';
      return;
    }
    renderArtifacts("home-artifacts", rows);
  }

  function applyProgress(data, chipKind) {
    const run = data.run || {};
    const status = run.status || (data.display && data.display.status) || "done";
    const summary = (data.display && data.display.summary) || run.summary || "";
    setRunStatus(status, summary);
    if (chipKind) setChips(chipKind, status);
    if (run.display) {
      const existing = document.getElementById("progress-list");
      if (existing && existing.children.length) {
        /* loadOps will replace with the honest log */
      }
    }
    const arts = data.artifacts || run.artifacts || [];
    renderArtifactItems(arts, arts.length ? "" : "Nothing landed");
    return { status: status, artifacts: arts };
  }

  function showPlain(el, display) {
    let line = el.querySelector(".plain");
    if (!display) {
      if (line) line.remove();
      return;
    }
    if (!line) {
      line = document.createElement("p");
      line.className = "lede plain";
      const kicker = el.querySelector(".kicker");
      if (kicker && kicker.nextSibling) {
        el.insertBefore(line, kicker.nextSibling);
      } else {
        el.insertBefore(line, el.firstChild);
      }
    }
    if (typeof display === "string") {
      line.textContent = display;
      return;
    }
    line.textContent = display.summary || display.reason || "";
  }

  async function api(path, opts) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const body = await res.json().catch(() => ({ error: res.statusText }));
    if (!res.ok) {
      const detail = body.detail || body;
      throw { status: res.status, detail };
    }
    return body;
  }

  async function runDemo(kind) {
    const out = document.getElementById("out-demo");
    const chipKind = kind === "ready" ? "demo-ready" : "demo-bounce";
    setChips(chipKind, STATUS.running);
    setRunStatus("running", "Running…");
    dump(out, { status: "Running…" });
    const data = await api("/api/demo/" + kind, { method: "POST" });
    const progress = applyProgress(data, chipKind);
    showPlain(out, data.display);
    dump(out, data);
    renderArtifacts("list-demo", progress.artifacts);
    loadHome();
    loadOps();
  }

  async function runBuild(mode) {
    const out = document.getElementById("out-builder");
    const chipKind = "builder-" + mode;
    setChips(chipKind, STATUS.running);
    setChips("builder-ready", STATUS.running);
    setRunStatus("running", "Running…");
    dump(out, { status: "Running…" });
    const data = await api("/api/build", { method: "POST", body: JSON.stringify({ mode }) });
    const progress = applyProgress(data, chipKind);
    applyProgress(data, "builder-ready");
    showPlain(out, data.display);
    dump(out, data);
    renderArtifacts("list-builder", progress.artifacts);
    loadPreview();
    refreshReview();
    loadHome();
    loadOps();
  }

  /* DISPLAY ONLY. Never JS Strength.
   * Pillar integers come from packages.strength.score_package via /api/review.
   * Caps below are axis labels for bar width, not a second scorer.
   * Do not add feedstock fields, bounce ids, or floor logic here.
   * Never invent Package score while running.
   */
  function renderPillars(strength) {
    const max = { evidence: 25, dates: 15, graph: 15, no_scaffold: 20, provenance: 15, asks: 10 };
    const wrap = document.createElement("div");
    wrap.className = "pillars";
    Object.entries(strength.pillars || {}).forEach(([name, value]) => {
      const row = document.createElement("div");
      row.className = "pillar";
      const cap = max[name] || 1;
      /* DOM API only: no markup strings, no inline style attributes (CSP style-src 'self'). */
      const label = document.createElement("span");
      label.textContent = String(name);
      const bar = document.createElement("span");
      bar.className = "bar";
      const fill = document.createElement("i");
      const pct = Math.max(0, Math.min(100, Math.round((Number(value) / cap) * 100))) || 0;
      fill.style.width = pct + "%";
      bar.appendChild(fill);
      const amount = document.createElement("span");
      amount.textContent = String(value) + " / " + String(cap);
      row.appendChild(label);
      row.appendChild(bar);
      row.appendChild(amount);
      wrap.appendChild(row);
    });
    return wrap;
  }

  /* quiet=true: repaint the Review tab after a build or on opening the tab,
   * without a Progress row or chip change (GET /api/review never records).
   * The Review button records with POST /api/run/review. */
  async function runReview(quiet) {
    const strengthEl = document.getElementById("out-strength");
    if (!quiet) {
      setChips("review", STATUS.running);
      setRunStatus("running", "Running…");
      if (strengthEl) {
        strengthEl.innerHTML = "<p class='kicker'>Package score</p>";
        dump(strengthEl, { status: "Running…" });
      }
    }
    const data = quiet
      ? await api("/api/review")
      : await api("/api/run/review", { method: "POST", body: "{}" });
    /* Strength only after this response — never invent a total while running. */
    const triad = document.getElementById("triad");
    const inbox = data.inbox || {};
    const labels = (data.display && data.display.inbox) || {};
    triad.innerHTML =
      '<span class="chip mute">triad ' + escapeText(inbox.triad || "send | fix | decline") + "</span>" +
      '<span class="chip zero">Ready for review ' + escapeText(inbox.live_human_review) + "</span>" +
      '<span class="chip amber">Drafts ' + escapeText(inbox.builder_out_human_review) + "</span>" +
      '<span class="chip mute">sent ' + escapeText(inbox.live_sent) + "</span>";
    if (labels.note) {
      triad.insertAdjacentHTML("beforeend", '<span class="chip mute">' + escapeText(labels.note) + "</span>");
    }

    const draftEl = document.getElementById("out-draft");
    const arts = quiet
      ? data.artifacts || []
      : applyProgress(data, "review").artifacts;
    if (arts.length) {
      renderArtifacts("list-review", arts);
    } else {
      const host = document.getElementById("list-review");
      if (host) host.innerHTML = '<p class="empty">No draft in Drafts yet. Build a package first.</p>';
    }
    if (!data.found) {
      dump(strengthEl, { found: false, note: "No draft in Drafts yet. Build a package first." });
      dump(draftEl, { found: false });
      if (!quiet) {
        loadPreview();
        loadHome();
        loadOps();
      }
      return;
    }
    if (!data.strength || typeof data.strength.total !== "number") {
      dump(strengthEl, { found: true, strength: null, note: "Package score only after Review." });
      dump(draftEl, (data.draft && data.draft.text) || { found: true });
      if (!quiet) {
        loadPreview();
        loadHome();
        loadOps();
      }
      return;
    }
    strengthEl.innerHTML = "<p class='kicker'>Package score</p>";
    const head = document.createElement("pre");
    head.textContent =
      (data.strength.package_id || "") +
      "  " + data.strength.total + " / 100  floor " + data.floor +
      "  eligible=" + data.strength.eligible_for_inbox +
      "  action=" + data.strength.recommended_action;
    strengthEl.appendChild(head);
    strengthEl.appendChild(renderPillars(data.strength));
    dump(draftEl, data.draft.text);
    loadPreview();
    if (!quiet) {
      loadHome();
      loadOps();
    }
  }

  function refreshReview() {
    return runReview(true).catch(() => {
      /* fail closed: the Reload review button still works */
    });
  }

  function renderPreview(data) {
    const emptyEl = document.getElementById("preview-empty");
    const helpEl = document.getElementById("preview-help");
    const body = document.getElementById("preview-body");
    const found = !!(data && data.found);
    const eligible = !!(data && data.eligible && data.download_enabled);
    setDownloadEnabled(eligible);
    if (!found) {
      if (emptyEl) {
        emptyEl.hidden = false;
        emptyEl.textContent = "—";
      }
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = "Nothing ready yet — build a package and review first";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    if (emptyEl) emptyEl.hidden = true;
    if (helpEl) helpEl.hidden = true;
    if (!body) return;
    body.hidden = false;
    const display = (data && data.display) || {};
    const draft = (data && data.draft) || {};
    const line = display.line || [
      draft.package_id,
      typeof data.package_score === "number" ? "Package score " + data.package_score : "",
      draft.basename,
    ]
      .filter(Boolean)
      .join(" · ");
    const sample = data.sample_only || data.fixture
      ? "<span class='chip sample'>Sample only</span>"
      : "";
    body.innerHTML = "<p class='preview-line'>" + escapeText(line) + " " + sample + "</p>";
    /* Pillars display-only from kernel Review path. Never invent a score. */
    if (data.strength && typeof data.strength.total === "number") {
      body.appendChild(renderPillars(data.strength));
    }
  }

  async function loadPreview() {
    try {
      const data = await api("/api/package");
      renderPreview(data);
    } catch (err) {
      renderPreview({ found: false, eligible: false, download_enabled: false });
    }
  }

  async function downloadPack() {
    const help = document.getElementById("download-help");
    if (!packEligible) {
      if (help) {
        help.hidden = false;
        help.textContent = "No pack to download yet";
      }
      return;
    }
    const res = await fetch("/api/package/download");
    if (!res.ok) {
      setDownloadEnabled(false);
      if (help) {
        help.hidden = false;
        help.textContent = "No pack to download yet";
      }
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const disp = res.headers.get("content-disposition") || "";
    const match = /filename="?([^"]+)"?/.exec(disp);
    a.href = url;
    a.download = match ? match[1] : "package.md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderTileCard(item) {
    const card = document.createElement("div");
    const unknown = !!(item && (item.unknown || item.value === "UNKNOWN"));
    const zero = item && item.value === 0;
    const ghost = item && item.ghost;
    card.className =
      "tile" +
      (unknown ? " unknown" : "") +
      (zero ? " zero" : "") +
      (ghost ? " ghost" : "");
    const shown = item.shown !== undefined ? item.shown : item.value;
    const ghostLine = ghost
      ? "<div class='ghost-line'>" + escapeText(item.ghost) + "</div>"
      : "";
    card.innerHTML =
      "<div class='k'>" +
      escapeText(item.label || "") +
      "</div><div class='v'>" +
      escapeText(shown) +
      "</div>" +
      ghostLine;
    return card;
  }

  function renderTiles(tiles, hostId) {
    const host = document.getElementById(hostId || "tiles");
    if (!host) return;
    host.innerHTML = "";
    const labels = {
      people_graph_size: "People graph",
      escalate_markdown: "Priority",
      closure_markdown: "Closed / enforced",
      human_review_live: "Ready for review",
      packages_sold: "Sales",
      model_eval_trend: "Model",
      arr: "ARR",
      users: "Users",
      valuation: "Valuation",
      counsel_sent: "Counsel sent",
      transmissions: "Transmissions",
    };
    Object.keys(labels).forEach((key) => {
      const value = tiles[key];
      const unknown = value === "UNKNOWN";
      let shown = value;
      if (key === "packages_sold" && value === 0) {
        shown = "No sales yet";
      }
      if (key === "model_eval_trend" && value === "UNKNOWN") {
        shown = "UNKNOWN";
      }
      host.appendChild(
        renderTileCard({
          key: key,
          label: labels[key],
          value: value,
          shown: shown,
          unknown: unknown,
          ghost: unknown ? "Not in this clone" : "",
        })
      );
    });
  }

  function renderDiligence(data) {
    const host = document.getElementById("diligence-tiles");
    if (!host) return;
    host.innerHTML = "";
    const items = (data && data.items) || [];
    if (!items.length) {
      renderTiles((data && data.tiles) || {}, "diligence-tiles");
      return;
    }
    items.forEach((item) => host.appendChild(renderTileCard(item)));
  }

  async function runCommercial() {
    setChips("commercial", STATUS.running);
    setRunStatus("running", "Running…");
    const out = document.getElementById("out-commercial");
    dump(out, { status: "Running…" });
    const data = await api("/api/run/commercial", { method: "POST", body: "{}" });
    document.getElementById("buyer").textContent =
      (data.display && data.display.buyer) || data.buyer_paragraph;
    renderTiles(data.tiles);
    if (data.items) renderDiligence(data);
    const progress = applyProgress(data, "commercial");
    showPlain(out, data.display);
    dump(out, data.display || data.formatted);
    renderArtifacts("list-commercial", progress.artifacts);
    loadHome();
    loadOps();
  }

  async function refuseSend() {
    const out = document.getElementById("out-commercial");
    try {
      await api("/api/commercial/send", {
        method: "POST",
        body: JSON.stringify({ explicit_approval: true }),
      });
    } catch (err) {
      const detail = err.detail || err;
      setChips("commercial", STATUS.blocked);
      setRunStatus("blocked", failText(err));
      showPlain(out, detail && detail.display);
      dump(out, detail);
    }
  }

  async function loadHunger() {
    const host = document.getElementById("hunger-table");
    try {
      const data = await api("/api/hunger");
      if (!data.tickets.length) {
        host.innerHTML = "<p class='empty'>" + escapeText(data.live_hunger_note) + "</p>";
        return;
      }
      const rows = data.tickets
        .map((t) => {
          const subject = t.subject ? t.subject.kind + ":" + t.subject.id : "";
          const gap = (t.display && t.display.gap) || t.gap_type;
          return (
            "<tr><td>" + escapeText(t.rank) + "</td><td>" + escapeText(t.id) + "</td><td>" +
            escapeText(t.priority_score) + "</td><td>" +
            escapeText(gap) + "</td><td>" +
            escapeText(t.status) + "</td><td>" + escapeText(subject) + "</td></tr>"
          );
        })
        .join("");
      host.innerHTML =
        "<table class='table'><thead><tr><th>rank</th><th>id</th><th>score</th>" +
        "<th>gap</th><th>status</th><th>subject</th></tr></thead><tbody>" +
        rows + "</tbody></table>";
    } catch (err) {
      host.innerHTML = "<p class='empty'>Priority list unavailable.</p>";
    }
  }

  function setReady(id, card) {
    const el = document.getElementById(id);
    const help = document.getElementById(id + "-help");
    if (!el || !card) return;
    el.textContent = card.display || card.shown || "—";
    if (help) {
      help.textContent = card.helper || "";
      help.hidden = !card.helper;
    }
  }

  function stamp(value, row) {
    if (value) return value;
    if (row && row.display) return row.display;
    return "None yet";
  }

  async function loadHome() {
    const online = document.getElementById("home-online");
    const sales = document.getElementById("home-sales");
    const bannerOnline = document.getElementById("app-online");
    const bannerSales = document.getElementById("banner-sales");
    try {
      const data = await api("/api/home");
      const status = data.app_status || (data.ok ? "Online" : "Offline");
      const sold = data.sales || "No sales yet";
      if (online) {
        online.textContent = status;
        online.className = "stat-value " + (data.ok ? "cyan" : "mute");
      }
      if (bannerOnline) {
        bannerOnline.textContent = status;
        bannerOnline.className = "chip " + (data.ok ? "online" : "offline");
      }
      if (sales) sales.textContent = sold;
      if (bannerSales) bannerSales.textContent = sold;
      const ready = data.ready || data.whats_ready || {};
      setReady("ready-drafts", ready.drafts);
      setReady("ready-review", ready.ready_for_review);
      setReady("ready-case", ready.case_data_ready);
      const last = data.last_run || {};
      const demo = document.getElementById("last-demo");
      const lastBuilder = document.getElementById("last-builder");
      const review = document.getElementById("last-review");
      if (demo) demo.textContent = stamp(last.last_demo, last.demo);
      if (lastBuilder) lastBuilder.textContent = stamp(last.last_build_package, last.builder);
      if (review) review.textContent = stamp(last.last_review, last.review);
      const builderBtn = document.getElementById("home-builder-btn");
      if (builderBtn && typeof data.builder_button_label === "string" && data.builder_button_label) {
        /* Build label only. Never apply builder_button_label to Demo buttons. */
        builderBtn.textContent = data.builder_button_label;
      }
      renderHomeArtifacts(data.artifacts);
      if (data.diligence) renderDiligence(data.diligence);
      loadOps();
    } catch (err) {
      if (online) {
        online.textContent = "Offline";
        online.className = "stat-value mute";
      }
      if (bannerOnline) {
        bannerOnline.textContent = "Offline";
        bannerOnline.className = "chip offline";
      }
    }
  }

  async function clickRun(action, opts) {
    const tab = TAB_FOR[action];
    if (tab) show(tab);
    setBusy(true);
    const chipKind = action === "demo"
      ? ((opts && opts.kind) === "bounce" ? "demo-bounce" : "demo-ready")
      : action === "builder"
        ? "builder-" + ((opts && opts.mode) || "ready")
        : CHIP_FOR[action];
    if (chipKind) setChips(chipKind, STATUS.running);
    setRunStatus("running", "Running…");
    try {
      if (action === "demo") await runDemo((opts && opts.kind) || "ready");
      else if (action === "builder") await runBuild((opts && opts.mode) || "ready");
      else if (action === "review") await runReview();
      else if (action === "commercial") await runCommercial();
    } catch (err) {
      setRunStatus("blocked", failText(err));
      if (chipKind) setChips(chipKind, STATUS.blocked);
      const outId = {
        demo: "out-demo",
        builder: "out-builder",
        review: "out-strength",
        commercial: "out-commercial",
      }[action];
      const out = outId ? document.getElementById(outId) : null;
      if (out) dump(out, (err && err.detail) || err);
    } finally {
      setBusy(false);
    }
  }

  document.body.addEventListener("click", (event) => {
    const jump = event.target.closest("[data-jump]");
    if (jump) {
      show(jump.dataset.jump);
      return;
    }
    const one = event.target.closest("[data-run]");
    if (one) {
      clickRun(one.dataset.run, {
        kind: one.dataset.runKind,
        mode: one.dataset.runMode,
      });
      return;
    }
    const btn = event.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    const run = {
      "demo-ready": () => clickRun("demo", { kind: "ready" }),
      "demo-bounce": () => clickRun("demo", { kind: "bounce" }),
      "builder-ready": () => clickRun("builder", { mode: "ready" }),
      "builder-bounce": () => clickRun("builder", { mode: "bounce" }),
      "builder-pull": () => clickRun("builder", { mode: "pull" }),
      review: () => clickRun("review"),
      commercial: () => clickRun("commercial"),
      preview: loadPreview,
      download: downloadPack,
      send: refuseSend,
      "people-map": loadPeopleMap,
      "ml-score": runMlScore,
      "ml-search": loadMlDesk,
      "ml-batch": runMlBatch,
      "ml-promote": refuseMlPromote,
      "ml-detect-score": runDetectScore,
      "ml-export-csv": () => runDetectExport("csv"),
      "ml-export-json": () => runDetectExport("json"),
      "case-search": loadCaseSearch,
      "watch-pin": pinWatch,
      "watch-unpin": unpinWatch,
      "why-score": loadWhyScore,
      "enforce-load": loadEnforcement,
      "workspace-save": saveWorkspace,
      "similar-load": loadSimilar,
    }[action];
    if (run) run();
  });

  fetch("/api/health")
    .then((r) => r.json())
    .then((h) => {
      const sold = h.packages_sold === 0 ? "No sales yet" : String(h.packages_sold);
      document.getElementById("health-line").textContent =
        (h.display && h.display.footer) || ("App · " + sold);
    })
    .catch(() => {});

  function persistGuide() {
    document.querySelectorAll("[data-guide]").forEach((box) => {
      const key = "ff-guide-" + box.dataset.guide;
      box.addEventListener("change", () => {
        try {
          localStorage.setItem(key, box.checked ? "1" : "0");
        } catch (err) {
          /* ignore */
        }
      });
      try {
        box.checked = localStorage.getItem(key) === "1";
      } catch (err) {
        /* ignore */
      }
    });
  }

  async function loadDiligence() {
    try {
      const data = await api("/api/diligence");
      renderDiligence(data);
    } catch (err) {
      /* fail closed — tiles stay empty rather than invent ARR/users/sold */
    }
  }

  function escapeText(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function drawPeopleGraph(nodes, edges) {
    const svg = document.getElementById("people-svg");
    if (!svg) return;
    if (!nodes || !nodes.length || !edges || !edges.length) {
      svg.hidden = true;
      svg.innerHTML = "";
      return;
    }
    svg.hidden = false;
    const width = 640;
    const height = 320;
    const cx = width / 2;
    const cy = height / 2;
    const radius = Math.min(width, height) * 0.32;
    const placed = nodes.map((node, index) => {
      const angle = nodes.length === 1 ? 0 : (Math.PI * 2 * index) / nodes.length - Math.PI / 2;
      return {
        ...node,
        x: nodes.length === 1 ? cx : cx + Math.cos(angle) * radius,
        y: nodes.length === 1 ? cy : cy + Math.sin(angle) * radius,
      };
    });
    const byId = {};
    placed.forEach((node) => {
      byId[node.id] = node;
    });
    const lines = edges
      .map((edge) => {
        const a = byId[edge.source];
        const b = byId[edge.target];
        if (!a || !b) return "";
        const mx = (a.x + b.x) / 2;
        const my = (a.y + b.y) / 2;
        return (
          "<line x1='" +
          a.x.toFixed(1) +
          "' y1='" +
          a.y.toFixed(1) +
          "' x2='" +
          b.x.toFixed(1) +
          "' y2='" +
          b.y.toFixed(1) +
          "' stroke='rgba(62,224,208,0.45)' stroke-width='1.5'></line>" +
          "<text x='" +
          mx.toFixed(1) +
          "' y='" +
          (my - 8).toFixed(1) +
          "' fill='#8b96a3' font-size='10' text-anchor='middle'>" +
          escapeText(edge.label || edge.type || "") +
          "</text>"
        );
      })
      .join("");
    const dots = placed
      .map((node) => {
        const fill = node.kind === "person" ? "#f5b942" : "#3ee0d0";
        const title = escapeText(node.label || node.id);
        return (
          "<circle cx='" +
          node.x.toFixed(1) +
          "' cy='" +
          node.y.toFixed(1) +
          "' r='10' fill='" +
          fill +
          "'></circle>" +
          "<text x='" +
          node.x.toFixed(1) +
          "' y='" +
          (node.y + 24).toFixed(1) +
          "' fill='#e8eef2' font-size='11' text-anchor='middle'>" +
          title +
          "</text>"
        );
      })
      .join("");
    svg.innerHTML = lines + dots;
  }

  function renderPeopleMap(data) {
    const size = document.getElementById("people-size");
    const sizeHelp = document.getElementById("people-size-help");
    const edgeCount = document.getElementById("people-edge-count");
    const edgeHelp = document.getElementById("people-edge-help");
    const empty = document.getElementById("people-empty");
    const list = document.getElementById("people-list");
    const detail = document.getElementById("people-detail");
    const seedsHost = document.getElementById("people-seeds");
    const display = (data && data.display) || {};
    const nodes = (data && data.nodes) || [];
    const edges = (data && data.edges) || [];
    const found = !!(data && data.found && edges.length);
    if (size) size.textContent = display.size || "—";
    if (sizeHelp) {
      sizeHelp.hidden = !display.ghost || found;
      sizeHelp.textContent = display.ghost || "Not in this clone";
    }
    if (edgeCount) edgeCount.textContent = found ? String(edges.length) : "—";
    if (edgeHelp) {
      edgeHelp.hidden = found;
      edgeHelp.textContent = display.need_snapshot || "Need data snapshot";
    }
    if (empty) {
      empty.hidden = found;
      empty.textContent = display.empty || "Not in this clone";
    }
    drawPeopleGraph(found ? nodes : [], found ? edges : []);
    if (list) {
      if (!found) {
        list.innerHTML = '<p class="empty">No links yet.</p>';
      } else {
        list.innerHTML = edges
          .map((edge) => {
            const flag = edge.fixture ? "<span class='chip fixture'>Fixture</span>" : "";
            return (
              "<div class='link-row'><span>" +
              escapeText(edge.source) +
              " → " +
              escapeText(edge.target) +
              "</span><span>" +
              escapeText(edge.label || edge.type) +
              " " +
              flag +
              "</span></div>"
            );
          })
          .join("");
      }
    }
    if (detail) {
      const seed = (data && data.seed) || "";
      const first = nodes[0];
      detail.innerHTML =
        "<p class='kicker'>Detail</p>" +
        (first
          ? "<p class='lede'>" +
            escapeText(first.label || first.id) +
            (seed ? " · seed " + escapeText(seed) : "") +
            "</p>"
          : "<p class='empty'>Select a seed or a node.</p>");
    }
    if (seedsHost) {
      const seeds = (data && data.seeds) || [];
      const shown = seeds.slice(0, 12);
      seedsHost.innerHTML = shown
        .map((seed) => {
          return (
            "<button type='button' class='chip' data-seed='" +
            escapeText(seed.id) +
            "'>" +
            escapeText(seed.id) +
            "</button>"
          );
        })
        .join("");
    }
  }

  async function loadPeopleMap() {
    const input = document.getElementById("people-seed");
    const seed = input && input.value ? input.value.trim() : "";
    const path = seed ? "/api/people-map?seed=" + encodeURIComponent(seed) : "/api/people-map";
    try {
      const data = await api(path);
      renderPeopleMap(data);
    } catch (err) {
      renderPeopleMap({ found: false, nodes: [], edges: [], display: { size: "—", empty: "Not in this clone", ghost: "Not in this clone", need_snapshot: "Need data snapshot" } });
    }
  }

  function selectedMlCases() {
    return Array.from(document.querySelectorAll("#ml-cases [data-case-id]:checked")).map(
      (box) => box.dataset.caseId || box.value
    );
  }

  function renderMlCases(cases) {
    const empty = document.getElementById("ml-cases-empty");
    const host = document.getElementById("ml-cases");
    const rows = Array.isArray(cases) ? cases : [];
    if (empty) {
      empty.hidden = rows.length > 0;
      empty.textContent = "No cases — run Demo or Build package first";
    }
    if (!host) return;
    if (!rows.length) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }
    host.hidden = false;
    host.innerHTML = rows
      .map((row) => {
        const id = escapeText(row.id || row.package_id || row.npi || "");
        const label = escapeText(row.label || row.package_id || row.npi || "—");
        const sample = row.sample_only || row.fixture
          ? "<span class='chip sample'>Sample only</span>"
          : "";
        return (
          "<label class='case-row'><input type='checkbox' data-case-id='" +
          id +
          "' /><span class='case-id'>" +
          label +
          "</span>" +
          sample +
          "</label>"
        );
      })
      .join("");
  }

  function renderMlScore(data, state) {
    const emptyEl = document.getElementById("ml-score-empty");
    const helpEl = document.getElementById("ml-score-help");
    const body = document.getElementById("ml-score-body");
    const held = document.getElementById("ml-held");
    if (held) {
      held.textContent =
        (data && data.display && data.display.banner) ||
        (data && data.banner) ||
        "Model not updated — kept current";
    }
    const running = state === "running";
    const scored = !!(data && data.scored && typeof data.package_score === "number");
    const blocked = !!(data && (data.status === "blocked" || data.ok === false) && !scored);
    if (running) {
      if (emptyEl) {
        emptyEl.hidden = false;
        emptyEl.textContent = "—";
      }
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = "Running…";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    if (!scored) {
      if (emptyEl) {
        emptyEl.hidden = false;
        emptyEl.textContent = "—";
      }
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = blocked
          ? (data && data.display && data.display.helper) ||
            (data && data.error) ||
            "Blocked"
          : "Nothing scored yet";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    if (emptyEl) emptyEl.hidden = true;
    if (helpEl) helpEl.hidden = true;
    if (!body) return;
    body.hidden = false;
    const sample = data.sample_only || data.fixture
      ? "<span class='chip sample'>Sample only</span>"
      : "";
    body.innerHTML =
      "<p class='preview-line'>Package score " +
      escapeText(data.package_score) +
      " " +
      sample +
      "</p>";
    /* Pillars display-only from kernel score_package. Never invent a score. */
    if (data.strength && typeof data.strength.total === "number") {
      body.appendChild(renderPillars(data.strength));
    }
    const extras = (data.scores || []).filter(
      (row) => row && row.scored && typeof row.package_score === "number"
    );
    if (extras.length > 1) {
      extras.forEach((row) => {
        const line = document.createElement("p");
        line.className = "lede";
        line.textContent =
          (row.package_id || row.query || "") + " · Package score " + row.package_score;
        body.appendChild(line);
      });
    }
  }

  async function loadMlDesk() {
    try {
      const data = await api("/api/ml-desk");
      renderMlCases(data.cases || []);
      renderMlScore(data);
      setChips("ml-score", "ready");
      setChips("ml-batch", "ready");
    } catch (err) {
      renderMlCases([]);
      renderMlScore({ scored: false, package_score: null });
    }
  }

  async function runMlScore() {
    const input = document.getElementById("ml-query");
    const query = input && input.value ? input.value.trim() : "";
    setChips("ml-score", STATUS.running);
    renderMlScore({}, "running");
    try {
      const data = await api("/api/ml-desk/score", {
        method: "POST",
        body: JSON.stringify({ query: query, action: "score" }),
      });
      const status = data.scored ? STATUS.done : STATUS.blocked;
      setChips("ml-score", status);
      renderMlCases(data.cases || []);
      renderMlScore(data);
    } catch (err) {
      setChips("ml-score", STATUS.blocked);
      renderMlScore(
        {
          ok: false,
          scored: false,
          status: "blocked",
          error: failText(err),
          display: { helper: failText(err) },
        }
      );
    }
  }

  async function runMlBatch() {
    const selected = selectedMlCases();
    setChips("ml-batch", STATUS.running);
    renderMlScore({}, "running");
    try {
      const data = await api("/api/ml-desk/score", {
        method: "POST",
        body: JSON.stringify({ action: "batch", selected: selected }),
      });
      const status = data.scored ? STATUS.done : STATUS.blocked;
      setChips("ml-batch", status);
      renderMlCases(data.cases || []);
      renderMlScore(data);
    } catch (err) {
      setChips("ml-batch", STATUS.blocked);
      renderMlScore(
        {
          ok: false,
          scored: false,
          status: "blocked",
          error: failText(err),
          display: { helper: failText(err) },
        }
      );
    }
  }

  async function refuseMlPromote() {
    try {
      await api("/api/ml-desk/promote", { method: "POST" });
    } catch (err) {
      const help = document.getElementById("ml-promote-help");
      if (help) {
        help.textContent = "Promotion gated — Your approval to send stays locked";
      }
      renderMlScore(
        {
          ok: false,
          scored: false,
          status: "blocked",
          error: "Promotion gated — Your approval to send stays locked",
          display: { helper: "Promotion gated — Your approval to send stays locked" },
        }
      );
      setChips("ml-score", STATUS.blocked);
    }
  }

  function renderDetectLeads(data, state) {
    const helpEl = document.getElementById("ml-detect-help");
    const body = document.getElementById("ml-detect-body");
    if (state === "running") {
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = "Running…";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    const leads = (data && data.leads) || [];
    const helper =
      (data && data.display && data.display.helper) ||
      (data && data.error) ||
      "No ranked leads yet — score synthetic rows first";
    if (!leads.length) {
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = helper;
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    if (helpEl) {
      helpEl.hidden = false;
      helpEl.textContent = helper;
    }
    if (!body) return;
    body.hidden = false;
    body.innerHTML = "";
    leads.slice(0, 12).forEach((row) => {
      const line = document.createElement("p");
      line.className = "lede";
      line.textContent =
        "Rank " +
        escapeText(row.rank) +
        " · " +
        escapeText(row.npi || "") +
        " · score " +
        escapeText(row.score);
      body.appendChild(line);
    });
  }

  async function loadDetectStatus() {
    try {
      const data = await api("/api/detection");
      renderDetectLeads(data);
      setChips("ml-detect-score", data && data.ml_ready ? "ready" : "blocked");
    } catch (err) {
      renderDetectLeads({
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
      setChips("ml-detect-score", STATUS.blocked);
    }
  }

  async function runDetectScore() {
    setChips("ml-detect-score", STATUS.running);
    renderDetectLeads({}, "running");
    try {
      const data = await api("/api/detection/score", {
        method: "POST",
        body: JSON.stringify({ profile: "hospice", kind: "hospice", synthetic: true }),
      });
      const status = data && data.scored ? STATUS.done : STATUS.blocked;
      setChips("ml-detect-score", status);
      renderDetectLeads(data);
    } catch (err) {
      setChips("ml-detect-score", STATUS.blocked);
      renderDetectLeads({
        ok: false,
        scored: false,
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
    }
  }

  async function runDetectExport(fmt) {
    setChips("ml-detect-score", STATUS.running);
    try {
      const data = await api("/api/detection/export", {
        method: "POST",
        body: JSON.stringify({ format: fmt }),
      });
      const status = data && data.ok ? STATUS.done : STATUS.blocked;
      setChips("ml-detect-score", status);
      renderDetectLeads({
        leads: (data && data.leads) || [],
        error: data && data.error,
        display: (data && data.display) || {},
      });
    } catch (err) {
      setChips("ml-detect-score", STATUS.blocked);
      renderDetectLeads({
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
    }
  }

  document.body.addEventListener("click", (event) => {
    const seed = event.target.closest("[data-seed]");
    if (seed) {
      const input = document.getElementById("people-seed");
      if (input) input.value = seed.dataset.seed || "";
      loadPeopleMap();
    }
    const view = event.target.closest("[data-workspace]");
    if (view) {
      restoreWorkspace(view.dataset.workspace || "");
    }
  });

  function renderCaseRows(hostId, emptyId, cases, emptyCopy) {
    const empty = document.getElementById(emptyId);
    const host = document.getElementById(hostId);
    const rows = Array.isArray(cases) ? cases : [];
    if (empty) {
      empty.hidden = rows.length > 0;
      empty.textContent = emptyCopy || "No cases — run Demo or Build package first";
    }
    if (!host) return;
    if (!rows.length) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }
    host.hidden = false;
    host.innerHTML = rows
      .map((row) => {
        const id = escapeText(row.id || row.package_id || row.npi || "");
        const label = escapeText(row.label || row.package_id || row.npi || "—");
        const sample = row.sample_only || row.fixture
          ? "<span class='chip sample'>Sample only</span>"
          : "";
        const bin = row.bin ? "<span class='chip mute'>" + escapeText(row.bin) + "</span>" : "";
        return (
          "<label class='case-row'><span class='case-id' data-case-id='" +
          id +
          "'>" +
          label +
          "</span>" +
          bin +
          sample +
          "</label>"
        );
      })
      .join("");
  }

  async function loadCaseSearch() {
    const input = document.getElementById("search-query");
    const query = input && input.value ? input.value.trim() : "";
    const path = query
      ? "/api/case-search?q=" + encodeURIComponent(query)
      : "/api/case-search";
    try {
      const data = await api(path);
      renderCaseRows(
        "search-results",
        "search-empty",
        data.cases || [],
        (data.display && data.display.cases_empty) ||
          "No cases — run Demo or Build package first"
      );
    } catch (err) {
      renderCaseRows(
        "search-results",
        "search-empty",
        [],
        "No cases — run Demo or Build package first"
      );
    }
  }

  function renderWatchBoard(data) {
    const host = document.getElementById("watch-board");
    const empty = document.getElementById("watch-empty");
    const items = (data && data.items) || [];
    if (empty) {
      empty.hidden = items.length > 0;
      empty.textContent =
        (data && data.display && data.display.watch) || "Watch list · not send";
    }
    if (!host) return;
    host.innerHTML = "";
    items.forEach((item) => {
      const card = document.createElement("div");
      card.className = "tile";
      card.setAttribute("data-forge", "watch-card");
      const kind = item.watch_only ? "Watch only" : "Watch list · not send";
      card.innerHTML =
        "<div class='k'>" +
        escapeText(kind) +
        "</div><div class='v'>" +
        escapeText(item.label || item.id || "—") +
        "</div><div class='ghost-line'>Watch is local interest only — not a send</div>";
      host.appendChild(card);
    });
  }

  async function loadWatchList() {
    try {
      const data = await api("/api/watch-list");
      renderWatchBoard(data);
    } catch (err) {
      renderWatchBoard({ items: [], display: { watch: "Watch list · not send" } });
    }
  }

  async function pinWatch() {
    const input = document.getElementById("watch-pin");
    const value = input && input.value ? input.value.trim() : "";
    try {
      const data = await api("/api/watch-list", {
        method: "POST",
        body: JSON.stringify({ npi: value, action: "pin" }),
      });
      renderWatchBoard(data);
    } catch (err) {
      loadWatchList();
    }
  }

  async function unpinWatch() {
    const input = document.getElementById("watch-pin");
    const value = input && input.value ? input.value.trim() : "";
    try {
      const data = await api("/api/watch-list", {
        method: "POST",
        body: JSON.stringify({ npi: value, action: "unpin" }),
      });
      renderWatchBoard(data);
    } catch (err) {
      loadWatchList();
    }
  }

  function renderWhyScore(data) {
    const emptyEl = document.getElementById("why-empty");
    const helpEl = document.getElementById("why-help");
    const body = document.getElementById("why-body");
    const scored = !!(data && data.scored && typeof data.package_score === "number");
    if (!scored) {
      if (emptyEl) {
        emptyEl.hidden = false;
        emptyEl.textContent = "—";
      }
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent =
          (data && data.display && (data.display.ghost || data.display.helper)) ||
          "No explanation yet — score a case first";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      return;
    }
    if (emptyEl) emptyEl.hidden = true;
    if (helpEl) helpEl.hidden = true;
    if (!body) return;
    body.hidden = false;
    const sample = data.sample_only || data.fixture
      ? "<span class='chip sample'>Sample only</span>"
      : "";
    body.innerHTML =
      "<p class='preview-line'>Package score " +
      escapeText(data.package_score) +
      " " +
      sample +
      "</p>";
    /* Pillars display-only from kernel score_package. Never invent a score. */
    if (data.strength && typeof data.strength.total === "number") {
      body.appendChild(renderPillars(data.strength));
    }
    const notes = (data.factors || []).filter((row) => row && row.kind === "note");
    notes.forEach((row) => {
      const line = document.createElement("p");
      line.className = "lede";
      line.textContent = row.value || "";
      body.appendChild(line);
    });
  }

  async function loadWhyScore() {
    const input = document.getElementById("why-query");
    const query = input && input.value ? input.value.trim() : "";
    const path = query
      ? "/api/why-this-score?q=" + encodeURIComponent(query)
      : "/api/why-this-score";
    try {
      const data = await api(path);
      renderWhyScore(data);
    } catch (err) {
      renderWhyScore({
        scored: false,
        display: { ghost: "No explanation yet — score a case first" },
      });
    }
  }

  function renderEnforcement(data) {
    const empty = document.getElementById("enforce-empty");
    const list = document.getElementById("enforce-list");
    const events = (data && data.events) || [];
    const found = !!(data && data.found && events.length);
    if (empty) {
      empty.hidden = found;
      empty.textContent =
        (data && data.display && (data.display.ghost || data.display.helper)) ||
        "Not in this clone";
    }
    if (!list) return;
    if (!found) {
      list.hidden = true;
      list.innerHTML = "";
      return;
    }
    list.hidden = false;
    list.innerHTML = events
      .map((row) => {
        return (
          "<div class='link-row'><span>" +
          escapeText(row.at_display || "—") +
          " · " +
          escapeText(row.label || row.npi || "—") +
          "</span><span>" +
          escapeText(row.action_type || "") +
          "</span></div>"
        );
      })
      .join("");
  }

  async function loadEnforcement() {
    const input = document.getElementById("enforce-seed");
    const seed = input && input.value ? input.value.trim() : "";
    const path = seed
      ? "/api/enforcement-timeline?seed=" + encodeURIComponent(seed)
      : "/api/enforcement-timeline";
    try {
      const data = await api(path);
      renderEnforcement(data);
    } catch (err) {
      renderEnforcement({
        found: false,
        events: [],
        display: { ghost: "Not in this clone" },
      });
    }
  }

  function localWorkspaces() {
    try {
      const raw = localStorage.getItem("ff-workspaces");
      const rows = raw ? JSON.parse(raw) : [];
      return Array.isArray(rows) ? rows : [];
    } catch (err) {
      return [];
    }
  }

  const WORKSPACE_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$/;

  function persistLocalWorkspaces(views) {
    try {
      localStorage.setItem("ff-workspaces", JSON.stringify(views || []));
    } catch (err) {
      /* fail closed — no cloud fallback */
    }
  }

  function renderWorkspaces(data) {
    const empty = document.getElementById("workspace-empty");
    const host = document.getElementById("workspace-list");
    let views = (data && data.views) || [];
    if (!views.length) views = localWorkspaces();
    if (empty) {
      empty.hidden = views.length > 0;
      empty.textContent =
        (data && data.display && data.display.helper) || "No saved views yet";
    }
    if (!host) return;
    if (!views.length) {
      host.hidden = true;
      host.innerHTML = "";
      return;
    }
    host.hidden = false;
    host.innerHTML = views
      .map((row) => {
        const name = escapeText(row.name || "—");
        return (
          "<label class='case-row'><span class='case-id'>" +
          name +
          "</span><button type='button' class='btn ghost' data-workspace='" +
          name +
          "'>Open view</button></label>"
        );
      })
      .join("");
  }

  async function loadWorkspaces() {
    try {
      const data = await api("/api/workspaces");
      if (data.views && data.views.length) persistLocalWorkspaces(data.views);
      renderWorkspaces(data);
    } catch (err) {
      renderWorkspaces({ views: localWorkspaces(), display: { helper: "No saved views yet" } });
    }
  }

  async function saveWorkspace() {
    const input = document.getElementById("workspace-name");
    const name = input && input.value ? input.value.trim() : "";
    const hash = (location.hash || "#home").replace("#", "") || "home";
    const payload = {
      name: name,
      action: "save",
      room: hash,
      selected_case: "",
      filters: { room: hash },
      layout: {},
    };
    const errorEl = document.getElementById("workspace-error");
    const showError = (text) => {
      if (!errorEl) return;
      errorEl.textContent = text || "";
      errorEl.hidden = !text;
    };
    showError("");
    if (!WORKSPACE_NAME_RE.test(name)) {
      /* Same rule as the server, checked first so a bad name never leaves the page. */
      showError(
        name
          ? "Use 1-64 letters, numbers, spaces, dots, dashes or underscores (start with a letter or number)."
          : "Type a view name first."
      );
      return;
    }
    try {
      const data = await api("/api/workspaces", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (data.ok && data.views) persistLocalWorkspaces(data.views);
      renderWorkspaces(data);
    } catch (err) {
      if (err && err.status) {
        /* 400 = the server refused the name or snapshot. Say why; never save it locally. */
        const detail = (err && err.detail) || {};
        showError(
          (typeof detail === "object" && (detail.error || (detail.display && detail.display.helper))) ||
            "Could not save that view."
        );
        renderWorkspaces(typeof detail === "object" && detail.views ? detail : { views: localWorkspaces() });
        return;
      }
      /* Server unreachable: keep a browser-only copy, with the same name rule. */
      if (name && WORKSPACE_NAME_RE.test(name)) {
        const rows = localWorkspaces().filter((row) => row.name !== name);
        rows.push({ name: name, room: hash, filters: { room: hash } });
        persistLocalWorkspaces(rows);
      } else if (name) {
        showError("Use 1-64 letters, numbers, spaces, dots, dashes or underscores.");
      }
      renderWorkspaces({ views: localWorkspaces() });
    }
  }

  function restoreWorkspace(name) {
    const views = localWorkspaces();
    const row = views.find((item) => item && item.name === name);
    if (row && typeof row.room === "string" && allowed.has(row.room)) show(row.room);
  }

  function renderSimilar(data) {
    const empty = document.getElementById("similar-empty");
    const help = document.getElementById("similar-help");
    const list = document.getElementById("similar-list");
    const neighbors = (data && data.neighbors) || [];
    if (empty) {
      empty.hidden = false;
      empty.textContent = "—";
    }
    if (help) {
      help.hidden = false;
      help.textContent =
        (data && data.display && (data.display.ghost || data.display.helper)) ||
        "not wired yet";
    }
    if (list) {
      list.hidden = true;
      list.innerHTML = "";
    }
    void neighbors;
  }

  async function loadSimilar() {
    const input = document.getElementById("similar-npi");
    const npi = input && input.value ? input.value.trim() : "";
    const path = npi
      ? "/api/similar-npis?npi=" + encodeURIComponent(npi)
      : "/api/similar-npis";
    try {
      const data = await api(path);
      renderSimilar(data);
    } catch (err) {
      renderSimilar({ neighbors: [], display: { ghost: "not wired yet" } });
    }
  }

  persistGuide();
  loadHunger();
  loadHome();
  loadOps();
  loadPreview();
  loadDiligence();
  loadPeopleMap();
  loadMlDesk();
  loadDetectStatus();
  loadCaseSearch();
  loadWatchList();
  loadWhyScore();
  loadEnforcement();
  loadWorkspaces();
  loadSimilar();
  api("/api/guide").catch(() => {});
  api("/api/how-to-run").catch(() => {});
})();
