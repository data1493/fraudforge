/* Detection SPA. Scoring and CSV/JSON lead export only — API calls, no local scorer. */
(function () {
  const panels = document.querySelectorAll("[data-panel]");
  const tabs = document.querySelectorAll("[data-tab]");
  const PIP_LINE = "pip install -r ui/requirements.txt -r requirements-ml.txt";
  const PROFILE_LABELS = {
    aba: "ABA therapy",
    ambulance_fraud: "Ambulance",
    behavioral: "Behavioral health",
    behavioral_mill: "Behavioral health mill",
    day_hab: "Day habilitation",
    dialysis: "Dialysis",
    dme: "Durable medical equipment",
    fqhc: "Community health center",
    genetic: "Genetic testing",
    home_health: "Home health",
    hospice: "Hospice",
    nemt_transport: "Non-emergency transport",
    specialty_drug: "Specialty drugs",
    telehealth: "Telehealth",
  };

  let storedLeads = [];
  let sortKey = "rank";
  let sortDir = 1;
  let showAllLeads = true;
  let lastMlReady = true;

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
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => show(tab.dataset.tab)));
  /* A Set, not an object: #constructor / #__proto__ / #toString are not tabs. */
  const allowed = new Set(["home", "detect"]);
  const initial = (location.hash || "#home").replace("#", "") || "home";
  show(allowed.has(initial) ? initial : "home");

  const STATUS = { ready: "Ready", running: "Running…", done: "Done", blocked: "Blocked" };

  function dump(data) {
    const pre = document.getElementById("raw-json-body");
    if (!pre) return;
    pre.classList.remove("empty");
    pre.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  }

  function setBusy(busy) {
    document.querySelectorAll("[data-action]").forEach((btn) => {
      btn.disabled = busy;
    });
    const progress = document.getElementById("score-progress");
    if (progress) progress.hidden = !busy;
  }

  function chromeStatus(state) {
    if (state === "running") return STATUS.running;
    if (state === "done") return STATUS.done;
    if (state === "blocked" || state === "failed") return STATUS.blocked;
    if (state === "ready" || state === "idle") return STATUS.ready;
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

  function failText(err) {
    const detail = err && err.detail !== undefined ? err.detail : err;
    if (!detail) return "Run failed.";
    if (typeof detail === "string") return detail;
    if (detail.display && detail.display.summary) return detail.display.summary;
    if (detail.error) return detail.error;
    if (detail.summary) return detail.summary;
    return "Run failed.";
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

  function escapeText(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function selectedProfile() {
    const sel = document.getElementById("profile-select");
    const value = sel && sel.value ? sel.value : "hospice";
    return PROFILE_LABELS[value] ? value : "hospice";
  }

  function setMlBlocked(blocked) {
    lastMlReady = !blocked;
    const detectCard = document.getElementById("ml-blocked");
    const homeCard = document.getElementById("ml-home");
    if (detectCard) detectCard.hidden = !blocked;
    if (homeCard) homeCard.hidden = !blocked;
  }

  function setExportConfirm(text) {
    const el = document.getElementById("export-confirm");
    if (!el) return;
    if (!text) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = text;
  }

  function compareLead(a, b) {
    const left = a && a[sortKey];
    const right = b && b[sortKey];
    if (sortKey === "rank" || sortKey === "score") {
      return (Number(left) - Number(right)) * sortDir;
    }
    return String(left == null ? "" : left).localeCompare(String(right == null ? "" : right)) * sortDir;
  }

  function fillLeadTable(leads) {
    const tbody = document.getElementById("leads-tbody");
    const wrap = document.getElementById("leads-wrap");
    const countLine = document.getElementById("lead-count-line");
    if (!tbody || !wrap) return;
    tbody.innerHTML = "";
    const rows = leads.slice().sort(compareLead);
    rows.forEach((row) => {
      const tr = document.createElement("tr");
      ["rank", "npi", "score", "profile", "kind", "label"].forEach((key) => {
        const td = document.createElement("td");
        td.textContent = row[key] == null ? "" : String(row[key]);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    wrap.hidden = rows.length === 0;
    wrap.classList.toggle("is-compact", !showAllLeads && rows.length > 12);
    if (countLine) {
      countLine.textContent = rows.length
        ? rows.length + " ranked review leads"
        : "Ranked review leads";
    }
  }

  function renderLeads(data, state) {
    const helpEl = document.getElementById("detect-help");
    const body = document.getElementById("detect-body");
    const homeLeads = document.getElementById("home-leads");
    const bannerLeads = document.getElementById("banner-leads");
    const zeroEl = document.getElementById("zero-lead");
    if (state === "running") {
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = "Running…";
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      const wrapRunning = document.getElementById("leads-wrap");
      if (wrapRunning) wrapRunning.hidden = true;
      if (zeroEl) zeroEl.hidden = true;
      return;
    }
    const leads = (data && data.leads) || [];
    storedLeads = leads.slice();
    const helper =
      (data && data.display && data.display.helper) ||
      (data && data.error) ||
      "No ranked leads yet — score synthetic rows first";
    if (homeLeads) homeLeads.textContent = leads.length ? String(leads.length) : "—";
    if (bannerLeads) {
      bannerLeads.textContent = leads.length
        ? leads.length + " ranked leads"
        : "No ranked leads yet";
    }
    const scoredEmpty = Boolean(data && data.scored && !leads.length && data.ml_ready !== false);
    if (zeroEl) zeroEl.hidden = !scoredEmpty;
    if (!leads.length) {
      if (helpEl) {
        helpEl.hidden = false;
        helpEl.textContent = helper;
      }
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      const wrapEmpty = document.getElementById("leads-wrap");
      if (wrapEmpty) wrapEmpty.hidden = true;
      const tbody = document.getElementById("leads-tbody");
      if (tbody) tbody.innerHTML = "";
      return;
    }
    if (helpEl) {
      helpEl.hidden = false;
      helpEl.textContent = helper;
    }
    if (!body) return;
    body.hidden = true;
    body.innerHTML = "";
    leads.forEach((row) => {
      const line = document.createElement("p");
      line.className = "lede";
      line.hidden = true;
      line.textContent =
        "Rank " +
        escapeText(row.rank) +
        " · " +
        escapeText(row.npi || "") +
        " · score " +
        escapeText(row.score);
      body.appendChild(line);
    });
    fillLeadTable(leads);
  }

  async function loadHome() {
    const online = document.getElementById("home-online");
    const ml = document.getElementById("home-ml");
    const bannerOnline = document.getElementById("app-online");
    const bannerMl = document.getElementById("banner-ml");
    try {
      const data = await api("/api/home");
      const status = data.app_status || (data.ok ? "Online" : "Offline");
      if (online) {
        online.textContent = status;
        online.className = "stat-value " + (data.ok ? "cyan" : "mute");
      }
      if (bannerOnline) {
        bannerOnline.textContent = status;
        bannerOnline.className = "chip " + (data.ok ? "online" : "offline");
      }
      const scoring = data.ml_ready ? "Ready" : "Needs ML extras";
      if (ml) {
        ml.textContent = scoring;
        ml.className = "stat-value " + (data.ml_ready ? "cyan" : "mute");
      }
      if (bannerMl) bannerMl.textContent = scoring;
      setMlBlocked(!data.ml_ready);
      if (data.leads) renderLeads(data);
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

  async function loadDetectStatus() {
    try {
      const data = await api("/api/detection");
      renderLeads(data);
      setChips("detect-score", data && data.ml_ready ? (data.leads && data.leads.length ? "done" : "ready") : "blocked");
      setMlBlocked(!(data && data.ml_ready));
      const helpEl = document.getElementById("detect-help");
      if (helpEl && data && data.display && data.display.helper && !(data.leads || []).length) {
        helpEl.hidden = false;
        helpEl.textContent = data.display.helper;
      }
    } catch (err) {
      renderLeads({
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
      setChips("detect-score", STATUS.blocked);
    }
  }

  async function runDetectScore() {
    setBusy(true);
    setChips("detect-score", STATUS.running);
    setExportConfirm("");
    renderLeads({}, "running");
    dump({ status: "Running…" });
    try {
      const data = await api("/api/detection/score", {
        method: "POST",
        body: JSON.stringify({ profile: selectedProfile(), synthetic: true }),
      });
      const leads = (data && data.leads) || [];
      const status = data && data.scored ? STATUS.done : STATUS.blocked;
      setChips("detect-score", status);
      setMlBlocked(!(data && data.ml_ready) && !(data && data.scored));
      renderLeads(data);
      dump(data);
      if (data && data.scored && !leads.length) {
        const helpEl = document.getElementById("detect-help");
        if (helpEl) {
          helpEl.hidden = false;
          helpEl.textContent = "This profile returned 0 ranked leads.";
        }
      }
      loadHome();
    } catch (err) {
      setChips("detect-score", STATUS.blocked);
      renderLeads({
        ok: false,
        scored: false,
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
      dump((err && err.detail) || err);
    } finally {
      setBusy(false);
    }
  }

  function downloadBody(filename, body, mime) {
    const blob = new Blob([body], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function runDetectExport(fmt) {
    setBusy(true);
    setChips("detect-score", STATUS.running);
    try {
      const data = await api("/api/detection/export", {
        method: "POST",
        body: JSON.stringify({ format: fmt }),
      });
      const status = data && data.ok ? STATUS.done : STATUS.blocked;
      setChips("detect-score", status);
      renderLeads({
        leads: (data && data.leads) || storedLeads,
        scored: Boolean((data && data.leads && data.leads.length) || storedLeads.length),
        error: data && data.error,
        display: (data && data.display) || {},
      });
      dump({ format: data.format, filename: data.filename, count: data.count, ok: data.ok, error: data.error });
      if (data && data.ok && data.body) {
        const mime = fmt === "json" ? "application/json" : "text/csv";
        const filename = data.filename || ("detection-leads." + fmt);
        downloadBody(filename, data.body, mime);
        setExportConfirm(
          "Exported " +
            String(data.count || 0) +
            " ranked review leads as " +
            String(fmt).toUpperCase() +
            " (" +
            filename +
            ")."
        );
      } else {
        setExportConfirm("");
      }
      loadHome();
    } catch (err) {
      setChips("detect-score", STATUS.blocked);
      renderLeads({
        leads: storedLeads,
        error: failText(err),
        display: { helper: failText(err) },
      });
      dump((err && err.detail) || err);
    } finally {
      setBusy(false);
    }
  }

  function copyInstall() {
    const text = PIP_LINE;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
  }

  document.body.addEventListener("click", (event) => {
    const jump = event.target.closest("[data-jump]");
    if (jump) {
      show(jump.dataset.jump);
      return;
    }
    const copyBtn = event.target.closest("[data-copy]");
    if (copyBtn) {
      copyInstall();
      return;
    }
    const sortBtn = event.target.closest("[data-sort]");
    if (sortBtn) {
      const key = sortBtn.dataset.sort;
      if (sortKey === key) sortDir = -sortDir;
      else {
        sortKey = key;
        sortDir = 1;
      }
      fillLeadTable(storedLeads);
      return;
    }
    const showAll = event.target.closest("[data-show-all]");
    if (showAll) {
      showAllLeads = true;
      fillLeadTable(storedLeads);
      const raw = document.getElementById("raw-json");
      if (raw && showAll.dataset.showAll === "json") raw.open = true;
      return;
    }
    const btn = event.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    const run = {
      "detect-score": runDetectScore,
      "export-csv": () => runDetectExport("csv"),
      "export-json": () => runDetectExport("json"),
    }[action];
    if (run) run();
  });

  fetch("/api/health")
    .then((r) => r.json())
    .then((h) => {
      document.getElementById("health-line").textContent =
        (h.display && h.display.footer) || "Detection · scoring · CSV/JSON export";
    })
    .catch(() => {});

  loadHome();
  loadDetectStatus();
  api("/api/guide").catch(() => {});
  api("/api/how-to-run").catch(() => {});
})();
