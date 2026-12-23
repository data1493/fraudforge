"""Cold-start UI contract: home, profile chips, legend, table, stored leads."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "ui" / "static"
INDEX = STATIC / "index.html"
APP_JS = STATIC / "app.js"
STYLES = STATIC / "styles.css"
UI_README = ROOT / "ui" / "README.md"
BASE = "http://127.0.0.1:8765"
PROFILE_LABELS = (
    ("aba", "ABA therapy"),
    ("ambulance_fraud", "Ambulance"),
    ("behavioral", "Behavioral health"),
    ("behavioral_mill", "Behavioral health, high-volume"),
    ("fqhc", "Community health centers (FQHC)"),
    ("day_hab", "Day habilitation"),
    ("dialysis", "Dialysis"),
    ("genetic", "Genetic testing"),
    ("home_health", "Home health"),
    ("hospice", "Hospice"),
    ("dme", "Medical equipment (DME)"),
    ("nemt_transport", "Non-emergency transport"),
    ("specialty_drug", "Specialty drugs"),
    ("telehealth", "Telehealth"),
)
PIP_LINE = "pip install -r ui/requirements.txt -r requirements-ml.txt"
DISCLAIMER = (
    "Results are leads for review, not findings of fraud. "
    "Never report anyone based only on this tool."
)


@pytest.fixture(autouse=True)
def _redirect_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(tmp_path / "workspace"))


def _html() -> str:
    return INDEX.read_text(encoding="utf-8")


def _js() -> str:
    return APP_JS.read_text(encoding="utf-8")


def _client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from ui.server import app

    return TestClient(app, base_url=BASE)


def test_home_is_post_launch_landing() -> None:
    html = _html()
    assert "Find billing patterns worth a closer look" in html
    assert "Start in Detection" in html
    assert "Clone the repo" not in html
    assert DISCLAIMER in html
    assert "Export CSV or JSON" in html
    assert 'id="home-status"' in html
    assert "View last results" in html
    client = _client()
    landing = client.get("/api/home")
    assert landing.status_code == 200
    assert landing.json()["app_status"] == "Online"


def test_fourteen_profile_selector_has_display_labels() -> None:
    html = _html()
    assert 'id="profile-grid"' in html
    assert "<select" not in html
    assert 'name="profile"' in html
    radios = re.findall(r'<input type="radio" name="profile" value="([^"]+)"', html)
    assert radios == [value for value, _ in PROFILE_LABELS]
    for value, label in PROFILE_LABELS:
        assert f'value="{value}"' in html
        assert f">{label}<" in html
    assert 'value="hospice" checked' in html
    assert 'id="score-btn"' in html
    assert "Score hospice leads" in html


def test_score_legend_and_ranked_table_markup() -> None:
    html = _html()
    assert 'id="score-legend"' in html
    assert "How to read scores" in html
    assert "not a percentage or probability" in html
    assert 'id="leads-table"' in html
    for column in ("Rank", "Provider NPI", "Score", "Relative", "Profile", "Note"):
        assert column in html
    assert ">Kind<" not in html
    assert 'id="raw-json"' in html
    assert "Show raw response (JSON)" in html
    assert 'id="export-confirm"' in html
    assert 'role="status"' in html
    assert 'id="zero-lead"' in html
    assert 'id="ml-blocked"' in html
    assert PIP_LINE in html
    assert 'id="ml-install-cmd">' + PIP_LINE + "</pre>" in html
    assert 'data-copy="ml-install"' in html
    js = _js()
    assert 'ml-install": "' + PIP_LINE + '"' in js
    assert "selectProfile" in js
    assert "profileMatchesStored" in js
    assert "setExportConfirm(\"\")" in js
    assert 'data-show-all="leads"' in html
    assert 'data-sort="score"' in html
    assert 'data-sort="npi"' in html
    assert "Score billing-code rows · Export ranked review leads (CSV or JSON)" in html


def test_score_post_sends_profile_and_synthetic_only() -> None:
    js = _js()
    assert "JSON.stringify({ profile: selectedProfile(), synthetic: true })" in js
    score_call = js[js.index("/api/detection/score") : js.index("/api/detection/score") + 280]
    assert "kind" not in score_call
    assert "loadHome()" in js
    home_fn = js[js.index("async function loadHome") : js.index("async function loadDetectStatus")]
    assert "renderLeads" not in home_fn


def test_csp_forbids_inline_handlers_and_styles() -> None:
    html = _html()
    js = _js()
    css = STYLES.read_text(encoding="utf-8")
    assert "onclick" not in html
    assert 'style="' not in html
    assert "element.style" not in js
    assert ".style." not in js
    assert "<progress" in html
    assert "style-src 'self'" in __import__("ui.server", fromlist=["CSP"]).CSP
    assert "unsafe-inline" not in css
    assert ":focus-visible" in css
    assert "prefers-reduced-motion" in css
    assert "button:disabled" in css
    assert ".btn.dead" not in css


def test_readme_install_includes_ml_extras() -> None:
    text = UI_README.read_text(encoding="utf-8")
    assert PIP_LINE in text
    assert "If port 8765 is busy" in text
    assert "another free port" in text
    assert "open that URL" in text


def test_detection_returns_stored_leads_after_score() -> None:
    client = _client()
    before = client.get("/api/detection")
    assert before.status_code == 200
    scored = client.post(
        "/api/detection/score",
        json={"profile": "hospice", "synthetic": True},
    )
    assert scored.status_code == 200
    payload = scored.json()
    after = client.get("/api/detection")
    assert after.status_code == 200
    body = after.json()
    if not payload.get("ok"):
        helper = (payload.get("error") or "") + " " + (payload.get("display") or {}).get("helper", "")
        assert "requirements-ml.txt" in helper
        assert PIP_LINE in helper or PIP_LINE in _html()
        return
    assert payload["scored"] is True
    assert payload["leads"]
    assert body["leads"]
    assert len(body["leads"]) == len(payload["leads"])
    row = body["leads"][0]
    assert row.get("npi")
    assert row.get("profile")
    assert row.get("kind")


def test_zero_lead_score_is_visible_after_reload() -> None:
    from ui.kernel import _store_detection_leads

    _store_detection_leads([])
    after = _client().get("/api/detection").json()
    assert after["scored"] is True
    assert after["leads"] == []


def test_ml_extras_helper_when_extras_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from ui import kernel

    real_cli = kernel._detection_cli()
    if real_cli is not None:
        monkeypatch.setattr(real_cli, "ml_requirements_ready", lambda: False)
        monkeypatch.setattr(kernel, "_detection_cli", lambda: real_cli)
    else:
        monkeypatch.setattr(kernel, "_detection_cli", lambda: None)
    status = kernel.detection_status()
    scored = kernel.detection_score(profile="dme", synthetic=True)
    helper = (
        (status.get("error") or "")
        + " "
        + ((status.get("display") or {}).get("helper") or "")
        + " "
        + (scored.get("error") or "")
        + " "
        + ((scored.get("display") or {}).get("helper") or "")
    )
    assert status["ml_ready"] is False
    assert scored["ok"] is False
    assert PIP_LINE in helper
    assert "requirements-ml.txt" in helper


def test_security_invariants_stay_green() -> None:
    client = _client()
    refused = client.get("/api/home", params={"db": "x"})
    assert refused.status_code == 400
    assert client.post("/api/ml-desk/train").status_code == 403
    assert client.post("/api/ml-desk/promote").status_code == 403
    home = client.get("/api/home")
    csp = home.headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "'unsafe-inline'" not in csp
