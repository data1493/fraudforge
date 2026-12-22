/* Detection SPA. Scoring and CSV/JSON lead export only — API calls, no local scorer. */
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
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => show(tab.dataset.tab)));
  /* A Set, not an object: #constructor / #__proto__ / #toString are not tabs. */
  const allowed = new Set(["home", "detect"]);
  const initial = (location.hash || "#home").replace("#", "") || "home";
  show(allowed.has(initial) ? initial : "home");

  const STATUS = { ready: "Ready", running: "Running…", done: "Done", blocked: "Blocked" };

  function dump(el, data) {
    const pre = el.querySelector("pre") || el.appendChild(document.createElement("pre"));
    pre.classList.remove("empty");
    pre.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  }

  function setBusy(busy) {
    document.querySelectorAll("[data-action]").forEach((btn) => {
      btn.disabled = busy;
    });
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

  function renderLeads(data, state) {
    const helpEl = document.getElementById("detect-help");
    const body = document.getElementById("detect-body");
    const homeLeads = document.getElementById("home-leads");
    const bannerLeads = document.getElementById("banner-leads");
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
    if (homeLeads) homeLeads.textContent = leads.length ? String(leads.length) : "—";
    if (bannerLeads) {
      bannerLeads.textContent = leads.length
        ? leads.length + " ranked leads"
        : "No ranked leads yet";
    }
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
    leads.slice(0, 24).forEach((row) => {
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
      setChips("detect-score", data && data.ml_ready ? "ready" : "blocked");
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
    const out = document.getElementById("out-detect");
    setBusy(true);
    setChips("detect-score", STATUS.running);
    renderLeads({}, "running");
    if (out) dump(out, { status: "Running…" });
    try {
      const data = await api("/api/detection/score", {
        method: "POST",
        body: JSON.stringify({ profile: "hospice", kind: "hospice", synthetic: true }),
      });
      const status = data && data.scored ? STATUS.done : STATUS.blocked;
      setChips("detect-score", status);
      renderLeads(data);
      if (out) dump(out, data);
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
      if (out) dump(out, (err && err.detail) || err);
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
    const out = document.getElementById("out-detect");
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
        leads: (data && data.leads) || [],
        error: data && data.error,
        display: (data && data.display) || {},
      });
      if (out) dump(out, { format: data.format, filename: data.filename, count: data.count, ok: data.ok, error: data.error });
      if (data && data.ok && data.body) {
        const mime = fmt === "json" ? "application/json" : "text/csv";
        downloadBody(data.filename || ("detection-leads." + fmt), data.body, mime);
      }
      loadHome();
    } catch (err) {
      setChips("detect-score", STATUS.blocked);
      renderLeads({
        leads: [],
        error: failText(err),
        display: { helper: failText(err) },
      });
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

  persistGuide();
  loadHome();
  loadDetectStatus();
  api("/api/guide").catch(() => {});
  api("/api/how-to-run").catch(() => {});
})();
