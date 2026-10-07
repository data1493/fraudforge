"""Package builder feedstock gate — probe npi_feedstock BEFORE any lawyer-facing referral.

Authority:  options A+B,  Phase 1.

Hard rules
- Always probe ``npi_feedstock`` / ``lawyer_ready`` (and month×AO) first.
- ``lawyer_ready = 0`` or missing row → tip-only unless explicit approver override.
- AO only via ``person_entity_links`` (``role='authorized_official'``). Never
  ``nppes_active`` (slim; no AO columns).
- Activity = months + claims + benes (paid when present). Never SUM(paid) alone.
- No default external data path. No silent .db writes. Not a send.

Live probe (Data desk / explicit approval / in-memory tests)::

    python -m packages.feedstock_gate --npi 0000000104 --db /path/to/tokenized.db

Offline package builder (no .db / no external data) — citeable record or Cover text::

    python -m packages.feedstock_gate --from-json probe.json
    python -m packages.feedstock_gate --from-package draft.md
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

ACTIVITY_MONTH_PRED = (
    "COALESCE(Total_Paid,0)>0 OR COALESCE(Total_Claims,0)>0 "
    "OR COALESCE(Total_Beneficiaries,0)>0"
)

AO_ROLE = "authorized_official"
AO_ENTITY_TYPE = "npi"

# Cover / citeable-record patterns for the offline package builder (no .db).
LAWYER_READY_RE = re.compile(
    r"lawyer_ready\s*[=:]\s*(1|true|yes)\b", re.IGNORECASE
)
EXPLICIT_OVERRIDE_RE = re.compile(
    r"approver\s+(named\s+)?override", re.IGNORECASE
)
NPPES_AO_FORBIDDEN_RE = re.compile(
    r"nppes_active.{0,80}authorized.?official|ao.{0,40}from.{0,40}nppes_active",
    re.IGNORECASE | re.DOTALL,
)
PAID_ONLY_PROBE_RE = re.compile(
    r"SUM\s*\(\s*Total_Paid\s*\)\s*(?!.*(Total_Claims|Total_Beneficiaries|medicaid_claims|medicaid_benes))",
    re.IGNORECASE | re.DOTALL,
)

PATH_REFERRAL: Literal["referral"] = "referral"
PATH_TIP_ONLY: Literal["tip_only"] = "tip_only"
BOUNCE_B11 = "B11"

_APPROVER_NAMED = re.compile(
    r"^(approver)(\b|[\s,].*)", re.IGNORECASE
)


class FeedstockGateError(ValueError):
    """Referral path blocked (B11) or probe is unusable."""


@dataclass
class MonthAoReadiness:
    """Live month×AO check. AO is PEL-only; activity is not paid-only."""

    npi: str
    has_months: bool
    month_count: int
    medicaid_claims: int
    medicaid_benes: int
    medicaid_paid: float
    ao_name: str | None
    ao_source: str | None
    has_ao: bool
    month_ao_ready: bool
    ao_from: str
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FeedstockProbe:
    """Citeable package builder probe. Fail-closed: missing row is not lawyer-ready."""

    npi: str
    row_found: bool
    has_medicaid_months: bool
    month_count: int
    medicaid_claims: int
    medicaid_benes: int
    medicaid_paid: float
    ao_name: str | None
    ao_source: str | None
    lawyer_ready: bool
    month_ao_ready: bool
    path: Literal["referral", "tip_only"]
    bounce: str | None
    explicit_override: bool
    named_by: str | None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def override_is_named(named_by: str | None, explicit_override: bool) -> bool:
    """Explicit approver override flag plus an approver name. Both required."""
    if not explicit_override:
        return False
    if not named_by or not str(named_by).strip():
        return False
    return bool(_APPROVER_NAMED.match(str(named_by).strip()))


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def ao_from_person_entity_links(
    conn: sqlite3.Connection, npi: str
) -> tuple[str | None, str | None]:
    """AO name/source from person_entity_links only. Never nppes_active."""
    if not _table_exists(conn, "person_entity_links") or not _table_exists(
        conn, "people"
    ):
        return None, None
    row = conn.execute(
        """SELECT p.full_name, l.source FROM person_entity_links l
           JOIN people p ON p.person_id = l.person_id
           WHERE l.entity_type = ? AND l.entity_id = ? AND l.role = ?
           ORDER BY l.confidence DESC, l.created_at DESC LIMIT 1""",
        (AO_ENTITY_TYPE, npi, AO_ROLE),
    ).fetchone()
    if not row:
        return None, None
    name = (row[0] or "").strip() or None
    source = (row[1] or "").strip() or None
    return name, source


def compute_month_ao_readiness(
    conn: sqlite3.Connection, npi: str
) -> MonthAoReadiness:
    """Live month×AO: activity = paid OR claims OR benes; AO = PEL only."""
    notes: list[str] = []
    month_count = 0
    claims = 0
    benes = 0
    paid = 0.0
    has_months = False
    if _table_exists(conn, "medicaid_patterns"):
        med = conn.execute(
            f"""SELECT COUNT(DISTINCT year_month),
                       COALESCE(SUM(Total_Claims), 0),
                       COALESCE(SUM(Total_Beneficiaries), 0),
                       COALESCE(SUM(Total_Paid), 0)
                FROM medicaid_patterns
                WHERE NPI = ? AND ({ACTIVITY_MONTH_PRED})""",
            (npi,),
        ).fetchone()
        month_count = int(med[0] or 0)
        claims = int(med[1] or 0)
        benes = int(med[2] or 0)
        paid = float(med[3] or 0)
        has_months = month_count > 0
    elif _table_exists(conn, "v_npi_medicaid_month_rollup"):
        med = conn.execute(
            """SELECT COUNT(*),
                      COALESCE(SUM(total_claims), 0),
                      COALESCE(SUM(total_benes), 0),
                      COALESCE(SUM(total_paid), 0)
               FROM v_npi_medicaid_month_rollup
               WHERE npi = ? AND has_activity = 1""",
            (npi,),
        ).fetchone()
        month_count = int(med[0] or 0)
        claims = int(med[1] or 0)
        benes = int(med[2] or 0)
        paid = float(med[3] or 0)
        has_months = month_count > 0
        notes.append("activity from v_npi_medicaid_month_rollup")
    else:
        notes.append("no medicaid_patterns / month rollup — cannot live-count months")

    ao_name, ao_source = ao_from_person_entity_links(conn, npi)
    has_ao = bool(ao_name)
    return MonthAoReadiness(
        npi=npi,
        has_months=has_months,
        month_count=month_count,
        medicaid_claims=claims,
        medicaid_benes=benes,
        medicaid_paid=paid,
        ao_name=ao_name,
        ao_source=ao_source,
        has_ao=has_ao,
        month_ao_ready=bool(has_months and has_ao),
        ao_from="person_entity_links",
        notes=notes,
    )


def _decide(
    *,
    lawyer_ready: bool,
    month_ao_ready: bool,
    explicit_override: bool,
    named_by: str | None,
    notes: list[str],
) -> tuple[Literal["referral", "tip_only"], str | None]:
    named = override_is_named(named_by, explicit_override)
    if named and not (lawyer_ready and month_ao_ready):
        notes.append(
            f"approver override named by {named_by!r}: referral path allowed; "
            "still not a send"
        )
        return PATH_REFERRAL, None
    if explicit_override and not named:
        notes.append(
            "override flag ignored — named_by must be approver"
        )
    if lawyer_ready and month_ao_ready:
        return PATH_REFERRAL, None
    notes.append("B11: !lawyer_ready or !month_ao_ready — tip-only, no referral")
    return PATH_TIP_ONLY, BOUNCE_B11


def probe_npi_feedstock(
    conn: sqlite3.Connection,
    npi: str,
    *,
    explicit_override: bool = False,
    named_by: str | None = None,
    live_verify: bool = True,
) -> FeedstockProbe:
    """Read ``npi_feedstock`` then decide referral vs tip-only.

    Does not write. Does not open external data. Callers supply the connection.
    """
    npi = (npi or "").strip()
    notes: list[str] = []
    if not npi or not npi.isdigit():
        notes.append("invalid NPI — fail closed")
        path, bounce = _decide(
            lawyer_ready=False,
            month_ao_ready=False,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )
        return FeedstockProbe(
            npi=npi,
            row_found=False,
            has_medicaid_months=False,
            month_count=0,
            medicaid_claims=0,
            medicaid_benes=0,
            medicaid_paid=0.0,
            ao_name=None,
            ao_source=None,
            lawyer_ready=False,
            month_ao_ready=False,
            path=path,
            bounce=bounce,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )

    if not _table_exists(conn, "npi_feedstock"):
        notes.append("npi_feedstock missing — treat as lawyer_ready=0")
        live = (
            compute_month_ao_readiness(conn, npi)
            if live_verify
            else None
        )
        month_ao = bool(live.month_ao_ready) if live else False
        if live:
            notes.extend(live.notes)
            notes.append(
                "live month×AO computed but feedstock row required for referral"
            )
        path, bounce = _decide(
            lawyer_ready=False,
            month_ao_ready=month_ao,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )
        return FeedstockProbe(
            npi=npi,
            row_found=False,
            has_medicaid_months=bool(live.has_months) if live else False,
            month_count=int(live.month_count) if live else 0,
            medicaid_claims=int(live.medicaid_claims) if live else 0,
            medicaid_benes=int(live.medicaid_benes) if live else 0,
            medicaid_paid=float(live.medicaid_paid) if live else 0.0,
            ao_name=live.ao_name if live else None,
            ao_source=live.ao_source if live else None,
            lawyer_ready=False,
            month_ao_ready=month_ao,
            path=path,
            bounce=bounce,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )

    row = conn.execute(
        """SELECT has_medicaid_months, month_count,
                  COALESCE(medicaid_claims, 0), COALESCE(medicaid_benes, 0),
                  COALESCE(medicaid_paid, 0),
                  ao_name, ao_source, lawyer_ready
           FROM npi_feedstock WHERE npi = ?""",
        (npi,),
    ).fetchone()
    if row is None:
        notes.append("npi_feedstock row missing — lawyer_ready=0")
        live = (
            compute_month_ao_readiness(conn, npi) if live_verify else None
        )
        month_ao = bool(live.month_ao_ready) if live else False
        if live:
            notes.extend(live.notes)
        path, bounce = _decide(
            lawyer_ready=False,
            month_ao_ready=month_ao,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )
        return FeedstockProbe(
            npi=npi,
            row_found=False,
            has_medicaid_months=bool(live.has_months) if live else False,
            month_count=int(live.month_count) if live else 0,
            medicaid_claims=int(live.medicaid_claims) if live else 0,
            medicaid_benes=int(live.medicaid_benes) if live else 0,
            medicaid_paid=float(live.medicaid_paid) if live else 0.0,
            ao_name=live.ao_name if live else None,
            ao_source=live.ao_source if live else None,
            lawyer_ready=False,
            month_ao_ready=month_ao,
            path=path,
            bounce=bounce,
            explicit_override=explicit_override,
            named_by=named_by,
            notes=notes,
        )

    has_months = bool(int(row[0] or 0))
    month_count = int(row[1] or 0)
    claims = int(row[2] or 0)
    benes = int(row[3] or 0)
    paid = float(row[4] or 0)
    ao_name = (row[5] or "").strip() or None
    ao_source = (row[6] or "").strip() or None
    lawyer_ready = bool(int(row[7] or 0))
    month_ao_ready = bool(has_months and ao_name)

    if live_verify and (
        _table_exists(conn, "medicaid_patterns")
        or _table_exists(conn, "person_entity_links")
    ):
        live = compute_month_ao_readiness(conn, npi)
        notes.extend(live.notes)
        if live.has_ao and live.ao_from != "person_entity_links":
            raise FeedstockGateError("AO source escaped person_entity_links")
        if lawyer_ready and not live.month_ao_ready:
            notes.append(
                "feedstock lawyer_ready=1 but live month×AO failed — fail closed"
            )
            lawyer_ready = False
            month_ao_ready = False
        elif live.month_ao_ready:
            month_ao_ready = True
            if live.ao_name and not ao_name:
                ao_name = live.ao_name
                ao_source = live.ao_source

    path, bounce = _decide(
        lawyer_ready=lawyer_ready,
        month_ao_ready=month_ao_ready,
        explicit_override=explicit_override,
        named_by=named_by,
        notes=notes,
    )
    return FeedstockProbe(
        npi=npi,
        row_found=True,
        has_medicaid_months=has_months,
        month_count=month_count,
        medicaid_claims=claims,
        medicaid_benes=benes,
        medicaid_paid=paid,
        ao_name=ao_name,
        ao_source=ao_source,
        lawyer_ready=lawyer_ready,
        month_ao_ready=month_ao_ready,
        path=path,
        bounce=bounce,
        explicit_override=explicit_override,
        named_by=named_by,
        notes=notes,
    )


def decide_referral_path(probe: FeedstockProbe) -> Literal["referral", "tip_only"]:
    return probe.path


def require_referral_ready(probe: FeedstockProbe) -> FeedstockProbe:
    """Call before building a lawyer-facing referral. Raises on tip-only."""
    if probe.path != PATH_REFERRAL:
        raise FeedstockGateError(
            f"B11: NPI {probe.npi} not lawyer_ready — tip-only "
            f"(override requires --approver-override --named-by approver)"
        )
    return probe


def gate_from_package_text(text: str) -> FeedstockProbe:
    """Offline package builder hook: Cover must cite lawyer_ready=1 or approver override.

    Strength scorer stays .db-free. Missing citation is B11.
    """
    notes: list[str] = ["offline package-text probe (no .db)"]
    if NPPES_AO_FORBIDDEN_RE.search(text or ""):
        notes.append("Cover claims AO from nppes_active — forbidden")
        return FeedstockProbe(
            npi="",
            row_found=False,
            has_medicaid_months=False,
            month_count=0,
            medicaid_claims=0,
            medicaid_benes=0,
            medicaid_paid=0.0,
            ao_name=None,
            ao_source=None,
            lawyer_ready=False,
            month_ao_ready=False,
            path=PATH_TIP_ONLY,
            bounce=BOUNCE_B11,
            explicit_override=False,
            named_by=None,
            notes=notes,
        )
    ready = bool(LAWYER_READY_RE.search(text or ""))
    override = bool(EXPLICIT_OVERRIDE_RE.search(text or ""))
    named_by = "approver" if override else None
    path, bounce = _decide(
        lawyer_ready=ready,
        month_ao_ready=ready,
        explicit_override=override,
        named_by=named_by,
        notes=notes,
    )
    return FeedstockProbe(
        npi="",
        row_found=ready,
        has_medicaid_months=ready,
        month_count=1 if ready else 0,
        medicaid_claims=0,
        medicaid_benes=0,
        medicaid_paid=0.0,
        ao_name=None,
        ao_source=None,
        lawyer_ready=ready,
        month_ao_ready=ready,
        path=path,
        bounce=bounce,
        explicit_override=override,
        named_by=named_by,
        notes=notes,
    )


def probe_from_record(
    record: dict[str, Any],
    *,
    explicit_override: bool = False,
    named_by: str | None = None,
) -> FeedstockProbe:
    """Rebuild a probe from a citeable JSON record (no external data)."""
    npi = str(record.get("npi") or "").strip()
    lawyer_ready = bool(int(record.get("lawyer_ready") or 0))
    has_months = bool(int(record.get("has_medicaid_months") or record.get("has_months") or 0))
    ao_name = (record.get("ao_name") or "")
    ao_name = ao_name.strip() if isinstance(ao_name, str) else None
    month_ao = bool(
        record.get("month_ao_ready")
        if "month_ao_ready" in record
        else (has_months and ao_name)
    )
    notes = list(record.get("notes") or [])
    notes.append("loaded from citeable probe record")
    path, bounce = _decide(
        lawyer_ready=lawyer_ready,
        month_ao_ready=month_ao,
        explicit_override=bool(record.get("explicit_override") or explicit_override),
        named_by=record.get("named_by") or named_by,
        notes=notes,
    )
    return FeedstockProbe(
        npi=npi,
        row_found=bool(record.get("row_found", True)),
        has_medicaid_months=has_months,
        month_count=int(record.get("month_count") or 0),
        medicaid_claims=int(record.get("medicaid_claims") or 0),
        medicaid_benes=int(record.get("medicaid_benes") or 0),
        medicaid_paid=float(record.get("medicaid_paid") or 0),
        ao_name=ao_name or None,
        ao_source=(record.get("ao_source") or None),
        lawyer_ready=lawyer_ready,
        month_ao_ready=month_ao,
        path=path,
        bounce=bounce,
        explicit_override=bool(record.get("explicit_override") or explicit_override),
        named_by=record.get("named_by") or named_by,
        notes=notes,
    )


def dump_probe(probe: FeedstockProbe) -> str:
    return json.dumps(probe.to_dict(), indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Probe npi_feedstock / lawyer_ready before a referral package"
    )
    ap.add_argument("--npi", help="Subject NPI (live --db probe)")
    ap.add_argument(
        "--db",
        help="Tokenized SQLite path. No default external data path. Omit for offline modes.",
    )
    ap.add_argument("--from-json", help="Citeable probe JSON (offline package builder)")
    ap.add_argument("--from-package", help="Package markdown Cover (offline package builder)")
    ap.add_argument(
        "--approver-override",
        dest="explicit_override",
        action="store_true",
        help="Explicit approver override; still requires --named-by approver",
    )
    ap.add_argument("--named-by", default=None, help="Override name (approver)")
    ap.add_argument(
        "--require-referral",
        action="store_true",
        help="Exit 2 if path is tip-only (package builder preflight)",
    )
    args = ap.parse_args(argv)

    probe: FeedstockProbe | None = None
    if args.from_package:
        text = Path(args.from_package).read_text(encoding="utf-8")
        probe = gate_from_package_text(text)
    elif args.from_json:
        record = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        probe = probe_from_record(
            record,
            explicit_override=args.explicit_override,
            named_by=args.named_by,
        )
    elif args.npi and args.db:
        db = Path(args.db)
        if not db.exists():
            print(f"MISSING db (fail closed, no external data fallback): {db}", file=sys.stderr)
            return 2
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            probe = probe_npi_feedstock(
                conn,
                args.npi,
                explicit_override=args.explicit_override,
                named_by=args.named_by,
            )
        finally:
            conn.close()
    else:
        print(
            "need --npi + --db, or --from-json, or --from-package "
            "(no external data default)",
            file=sys.stderr,
        )
        return 2

    assert probe is not None
    sys.stdout.write(dump_probe(probe))
    if args.require_referral:
        try:
            require_referral_ready(probe)
        except FeedstockGateError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    return 0 if probe.path == PATH_REFERRAL or not args.require_referral else 2


if __name__ == "__main__":
    raise SystemExit(main())
