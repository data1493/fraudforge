/* Detection SPA. Scoring and CSV/JSON lead export only — API calls, no local scorer. */
(function () {
  const panels = document.querySelectorAll("[data-panel]");
  const tabs = document.querySelectorAll("[data-tab]");
  const COPY = {
    "setup-install": "pip install -r ui/requirements.txt -r requirements-ml.txt",
    "setup-restart": "uvicorn ui.server:app --host 127.0.0.1 --port 8765",
    "ml-install": "pip install -r ui/requirements.txt -r requirements-ml.txt",
    "ml-restart": "uvicorn ui.server:app --host 127.0.0.1 --port 8765",
  };
  const PROFILE_LABELS = {
    aba: "ABA therapy",
    ambulance_fraud: "Ambulance",
    behavioral: "Behavioral health",
    behavioral_mill: "Behavioral health, high-volume",
    day_hab: "Day habilitation",
    dialysis: "Dialysis",
    dme: "Medical equipment (DME)",
    fqhc: "Community health centers (FQHC)",
    genetic: "Genetic testing",
    home_health: "Home health",
    hospice: "Hospice",
    nemt_transport: "Non-emergency transport",
    specialty_drug: "Specialty drugs",
    telehealth: "Telehealth",
  };

  let storedLeads = [];
  let storedProfile = "";
  let storedScored = false;
  let sortKey = "score";
  let sortDir = -1;
  let showAllLeads = false;
  let mlReady = true;
  let busy = false;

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

  function selectedProfile() {
    const picked = document.querySelector('input[name="profile"]:checked');
    const value = picked && picked.value ? picked.value : "hospice";
    return PROFILE_LABELS[value] ? value : "hospice";
  }

  function profileLabel(name) {
    return PROFILE_LABELS[name] || name || "Hospice";
  }

  function scoreButtonLabel() {
    return "Score " + profileLabel(selectedProfile()).toLowerCase() + " leads";
  }

  function refreshScoreButton() {
    const btn = document.getElementById("score-btn");
    if (btn) btn.textContent = scoreButtonLabel();
  }

  function selectProfile(name) {
    if (!PROFILE_LABELS[name]) return;
    const input = document.querySelector('input[name="profile"][value="' + name + '"]');
    if (input) input.checked = true;
    refreshScoreButton();
  }

  function profileMatchesStored() {
    if (!storedLeads.length || !storedProfile) return true;
    return storedProfile === selectedProfile();
  }

  function syncActionState() {
    const hasLeads = storedLeads.length > 0;
    const canExport = hasLeads && profileMatchesStored();
    document.querySelectorAll("[data-action='detect-score']").forEach((btn) => {
      btn.disabled = busy || !mlReady;
    });
    document.querySelectorAll("[data-action='export-csv'], [data-action='export-json']").forEach((btn) => {
      btn.disabled = busy || !mlReady || !canExport;
    });
    const progress = document.getElementById("score-progress");
    if (progress) progress.hidden = !busy;
  }

  function setBusy(next) {
    busy = next;
    syncActionState();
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

  function setDetectHelp(visible, text) {
    const helpEl = document.getElementById("detect-help");
    if (!helpEl) return;
    helpEl.hidden = !visible;
    if (text != null) helpEl.textContent = text;
  }

  function setMlBlocked(blocked) {
    mlReady = !blocked;
    const detectCard = document.getElementById("ml-blocked");
    if (detectCard) detectCard.hidden = !blocked;
    if (blocked) setDetectHelp(false);
    syncActionState();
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

  function setBannerLeads(count) {
    const bannerLeads = document.getElementById("banner-leads");
    const homeLeads = document.getElementById("home-leads");
    const last = document.getElementById("view-last-results");
    if (homeLeads) homeLeads.textContent = count ? String(count) : "—";
    if (bannerLeads) bannerLeads.textContent = count ? count + " ranked leads" : "No leads yet";
    if (last) last.hidden = !count;
  }

  function updateMismatch() {
    const note = document.getElementById("profile-mismatch");
    if (!note) return;
    if (storedLeads.length && storedProfile && storedProfile !== selectedProfile()) {
      note.hidden = false;
      note.textContent =
        "These results are from " +
        profileLabel(storedProfile) +
        ". Score again to rank " +
        profileLabel(selectedProfile()) +
        ".";
      return;
    }
    note.hidden = true;
    note.textContent = "";
  }

  function compareLead(a, b) {
    const left = a && a[sortKey];
    const right = b && b[sortKey];
    if (sortKey === "score") return (Number(left) - Number(right)) * sortDir;
    return String(left == null ? "" : left).localeCompare(String(right == null ? "" : right), undefined, {
      numeric: true,
    }) * sortDir;
  }

  function setAriaSort() {
    document.querySelectorAll("#leads-table th[aria-sort]").forEach((th) => {
      const btn = th.querySelector("[data-sort]");
      if (!btn) return;
      if (btn.dataset.sort !== sortKey) {
        th.setAttribute("aria-sort", "none");
        return;
      }
      th.setAttribute("aria-sort", sortDir < 0 ? "descending" : "ascending");
    });
  }

  function fillLeadTable(leads) {
    const tbody = document.getElementById("leads-tbody");
    const wrap = document.getElementById("leads-wrap");
    const countLine = document.getElementById("lead-count-line");
    const showAll = document.getElementById("show-all-leads");
    const profileLine = document.getElementById("results-profile");
    if (!tbody || !wrap) return;
    tbody.innerHTML = "";
    const rows = leads.slice().sort(compareLead);
    const top = rows.reduce((max, row) => Math.max(max, Number(row.score) || 0), 0);
    const page = !showAllLeads && rows.length > 100 ? rows.slice(0, 50) : rows;
    page.forEach((row) => {
      const tr = document.createElement("tr");
      const rank = document.createElement("td");
      rank.textContent = row.rank == null ? "" : String(row.rank);
      const npi = document.createElement("td");
      npi.className = "npi";
      npi.textContent = row.npi == null ? "" : String(row.npi);
      const score = document.createElement("td");
      const numeric = Number(row.score);
      score.textContent = Number.isFinite(numeric) ? numeric.toFixed(2) : "";
      if (Number.isFinite(numeric)) score.title = numeric.toFixed(4);
      const relative = document.createElement("td");
      const bar = document.createElement("progress");
      bar.className = "score-bar";
      bar.max = 100;
      bar.value = top > 0 && Number.isFinite(numeric) ? Math.round((numeric / top) * 100) : 0;
      relative.appendChild(bar);
      const profile = document.createElement("td");
      profile.className = "col-profile";
      profile.textContent = profileLabel(row.profile);
      const note = document.createElement("td");
      note.className = "col-note";
      note.textContent = "review lead";
      tr.appendChild(rank);
      tr.appendChild(npi);
      tr.appendChild(score);
      tr.appendChild(relative);
      tr.appendChild(profile);
      tr.appendChild(note);
      tbody.appendChild(tr);
    });
    wrap.hidden = rows.length === 0;
    if (showAll) showAll.hidden = !(rows.length > 100 && !showAllLeads);
    if (countLine) {
      countLine.textContent = rows.length ? rows.length + " ranked review leads" : "Ranked review leads";
    }
    if (profileLine) {
      const label = profileLabel(storedProfile || (rows[0] && rows[0].profile) || selectedProfile());
      profileLine.hidden = rows.length === 0;
      profileLine.textContent = "Profile: " + label;
    }
    setAriaSort();
    updateMismatch();
  }

  function renderLeads(data, state) {
    const body = document.getElementById("detect-body");
    const zeroEl = document.getElementById("zero-lead");
    if (state === "running") {
      setDetectHelp(true, "Running…");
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
    storedScored = Boolean(data && data.scored);
    storedProfile = (data && data.profile) || (leads[0] && leads[0].profile) || storedProfile;
    const helper =
      (data && data.display && data.display.helper) ||
      (data && data.error) ||
      "No leads yet — score synthetic rows first";
    setBannerLeads(leads.length);
    const scoredEmpty = Boolean(data && data.scored && !leads.length && data.ml_ready !== false);
    const mlBlocked = Boolean((data && data.ml_ready === false) || !mlReady);
    if (zeroEl) zeroEl.hidden = !scoredEmpty;
    syncActionState();
    if (!leads.length) {
      const showHelp = !scoredEmpty && !mlBlocked;
      setDetectHelp(showHelp, showHelp ? helper : undefined);
      if (body) {
        body.hidden = true;
        body.innerHTML = "";
      }
      const wrapEmpty = document.getElementById("leads-wrap");
      if (wrapEmpty) wrapEmpty.hidden = true;
      const tbody = document.getElementById("leads-tbody");
      if (tbody) tbody.innerHTML = "";
      updateMismatch();
      return;
    }
    setDetectHelp(false);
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
      const scoring = data.ml_ready ? "Scoring ready" : "Scoring not installed";
      if (ml) {
        ml.textContent = scoring;
        ml.className = "stat-value " + (data.ml_ready ? "cyan" : "amber");
      }
      if (bannerMl) {
        bannerMl.textContent = scoring;
        bannerMl.className = "chip " + (data.ml_ready ? "mute" : "amber");
      }
      setMlBlocked(!data.ml_ready);
      setBannerLeads((data.leads || []).length);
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
      setChips(
        "detect-score",
        data && data.ml_ready ? (data.leads && data.leads.length ? "done" : "ready") : "blocked"
      );
      setMlBlocked(!(data && data.ml_ready));
      const leads = (data && data.leads) || [];
      const scoredEmpty = Boolean(data && data.scored && !leads.length && data.ml_ready !== false);
      const blocked = !(data && data.ml_ready);
      if (data && data.profile) selectProfile(data.profile);
      else if (leads[0] && leads[0].profile) selectProfile(leads[0].profile);
      syncActionState();
      updateMismatch();
      if (leads.length || scoredEmpty || blocked) {
        setDetectHelp(false);
      } else {
        setDetectHelp(true, "No leads yet — score synthetic rows first");
      }
    } catch (err) {
      renderLeads({
        leads: storedLeads,
        scored: storedScored,
        error: failText(err),
        display: { helper: failText(err) },
      });
      setChips("detect-score", STATUS.blocked);
    }
  }

  async function runDetectScore() {
    if (!mlReady) return;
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
        setDetectHelp(false);
      }
      loadHome();
    } catch (err) {
      setChips("detect-score", STATUS.blocked);
      renderLeads({
        ok: false,
        scored: storedScored,
        leads: storedLeads,
        profile: storedProfile,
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
    if (!mlReady || !storedLeads.length || !profileMatchesStored()) return;
    setBusy(true);
    setChips("detect-score", STATUS.running);
    try {
      const data = await api("/api/detection/export", {
        method: "POST",
        body: JSON.stringify({ format: fmt }),
      });
      const status = data && data.ok ? STATUS.done : STATUS.blocked;
      setChips("detect-score", status);
      const leads = data && data.ok && data.leads && data.leads.length ? data.leads : storedLeads;
      renderLeads({
        leads: leads,
        scored: storedScored || Boolean(leads.length),
        profile: storedProfile,
        ml_ready: mlReady,
        display: (data && data.display) || {},
      });
      dump({ format: data.format, filename: data.filename, count: data.count, ok: data.ok, error: data.error });
      if (data && data.ok && data.body) {
        const mime = fmt === "json" ? "application/json" : "text/csv";
        const filename = data.filename || ("detection-leads." + fmt);
        downloadBody(filename, data.body, mime);
        setExportConfirm("Downloaded " + filename + " · " + String(data.count || leads.length) + " leads");
      }
      loadHome();
    } catch (err) {
      setChips("detect-score", STATUS.blocked);
      renderLeads({
        leads: storedLeads,
        scored: storedScored,
        profile: storedProfile,
        ml_ready: mlReady,
        error: failText(err),
        display: { helper: failText(err) },
      });
      dump((err && err.detail) || err);
    } finally {
      setBusy(false);
    }
  }

  function copyText(key) {
    const text = COPY[key];
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
  }

  document.querySelectorAll('input[name="profile"]').forEach((input) => {
    input.addEventListener("change", () => {
      refreshScoreButton();
      updateMismatch();
      setExportConfirm("");
      syncActionState();
    });
  });

  document.body.addEventListener("click", (event) => {
    const jump = event.target.closest("[data-jump]");
    if (jump) {
      show(jump.dataset.jump);
      return;
    }
    const copyBtn = event.target.closest("[data-copy]");
    if (copyBtn) {
      copyText(copyBtn.dataset.copy);
      return;
    }
    const sortBtn = event.target.closest("[data-sort]");
    if (sortBtn) {
      const key = sortBtn.dataset.sort;
      if (sortKey === key) sortDir = -sortDir;
      else {
        sortKey = key;
        sortDir = key === "score" ? -1 : 1;
      }
      fillLeadTable(storedLeads);
      return;
    }
    const showAll = event.target.closest("[data-show-all]");
    if (showAll) {
      showAllLeads = true;
      fillLeadTable(storedLeads);
      return;
    }
    const btn = event.target.closest("[data-action]");
    if (!btn || btn.disabled) return;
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

  refreshScoreButton();
  syncActionState();
  loadHome();
  loadDetectStatus();
  api("/api/guide").catch(() => {});
  api("/api/how-to-run").catch(() => {});
})();
