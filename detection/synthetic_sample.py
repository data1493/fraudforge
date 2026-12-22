"""Synthetic Medicaid and hospice billing sample for detection.

All provider NPIs are in ``0000000000``–``0000000999``. Rows are generated in
memory from ``config/fraud_types/*.yaml`` so billing-code scanning can run
without external data files.

Stable import API
-----------------
``load_fraud_type_configs`` / ``list_fraud_types`` / ``billing_codes_by_type``
    Load the 14 fraud-type YAML configs and their HCPCS/CPT/UB-04 codes.

``generate_sample`` / ``load_claims`` / ``load_providers`` / ``load_labels`` / ``load_nppes``
    Deterministic claim, provider, label, and NPPES-like tables.
``medicaid_rows`` / ``general_rows`` / ``hospice_rows`` / ``sample``
    Claim-row aliases used by the detection CLI and training entry points.

``scan_billing_codes``
    Map claim HCPCS codes onto fraud types using the YAML configs.

``gip_features``
    Hospice GIP features from UB-04 ``0659`` / ``0650`` monthly billing.

``general_cohort`` / ``hospice_cohort`` / ``training_matrix``
    Labeled feature rows for General and Hospice XGBoost train/score.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

try:
    import yaml
except ImportError:  # pragma: no cover - optional until PyYAML is installed
    yaml = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent.parent
FRAUD_TYPES_DIR = ROOT / "config" / "fraud_types"

NPI_MIN = "0000000000"
NPI_MAX = "0000000999"
DEFAULT_SEED = 7
CLAIM_MONTHS: tuple[str, ...] = tuple(f"2024-{month:02d}" for month in range(1, 13))

CLAIM_COLUMNS: tuple[str, ...] = (
    "npi",
    "hcpcs_code",
    "claim_month",
    "benes",
    "claims",
    "paid",
    "payer",
    "fraud_type",
    "label_binary",
    "cohort",
)
PROVIDER_COLUMNS: tuple[str, ...] = (
    "npi",
    "provider_label",
    "fraud_type",
    "payer",
    "cohort",
    "label_binary",
    "taxonomy_hint",
)
LABEL_COLUMNS: tuple[str, ...] = (
    "npi",
    "label",
    "label_binary",
    "label_source",
    "fraud_type",
    "cohort",
)
FEATURE_COLUMNS: tuple[str, ...] = (
    "total_paid",
    "total_claims",
    "total_benes",
    "claims_per_bene",
    "paid_per_claim",
    "n_hcpcs",
    "n_months",
    "gip_ratio",
    "sustained_pure_gip_months",
    "gip_cap_breach_ratio",
)
GIP_CODE = "0659"
ROUTINE_CODE = "0650"
HOSPICE_CODES = frozenset(
    {GIP_CODE, ROUTINE_CODE, "0651", "0652", "0655", "G0182", "Q5010",
     "S9126", "S9127", "S9128", "S9129", "99377", "99378", "Q5001"}
)

# Typical paid-per-claim by fraud type. Hospice GIP vs routine is applied later.
_UNIT_PAID: dict[str, float] = {
    "aba": 42.0,
    "ambulance_fraud": 480.0,
    "behavioral": 95.0,
    "behavioral_mill": 38.0,
    "day_hab": 55.0,
    "dialysis": 260.0,
    "dme": 820.0,
    "fqhc": 175.0,
    "genetic": 1450.0,
    "home_health": 120.0,
    "hospice": 155.0,
    "nemt_transport": 28.0,
    "specialty_drug": 2100.0,
    "telehealth": 72.0,
    "general": 90.0,
}

_TAXONOMY: dict[str, str] = {
    "aba": "Applied Behavior Analysis",
    "ambulance_fraud": "Ambulance",
    "behavioral": "Behavioral Health",
    "behavioral_mill": "Community Mental Health",
    "day_hab": "Day Habilitation",
    "dialysis": "Dialysis",
    "dme": "Durable Medical Equipment",
    "fqhc": "Federally Qualified Health Center",
    "genetic": "Clinical Laboratory",
    "home_health": "Home Health Agency",
    "hospice": "Hospice",
    "nemt_transport": "Non-Emergency Medical Transportation",
    "specialty_drug": "Specialty Pharmacy",
    "telehealth": "Telehealth",
    "general": "Family Medicine",
}

_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def _npi(index: int) -> str:
    if index < 0 or index > 999:
        raise ValueError(f"synthetic NPI index out of range: {index}")
    return f"{index:010d}"


def is_synthetic_npi(npi: str) -> bool:
    text = str(npi).strip()
    return len(text) == 10 and text.isdigit() and NPI_MIN <= text <= NPI_MAX


def _require_yaml() -> Any:
    if yaml is None:
        raise ImportError("PyYAML is required to load config/fraud_types/*.yaml")
    return yaml


def load_fraud_type_configs(
    config_dir: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Return fraud-type YAML documents keyed by ``name`` (or file stem)."""
    loader = _require_yaml()
    directory = Path(config_dir) if config_dir is not None else FRAUD_TYPES_DIR
    configs: dict[str, dict[str, Any]] = {}
    if not directory.is_dir():
        return configs
    for path in sorted(directory.glob("*.yaml")):
        data = loader.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        name = str(data.get("name") or path.stem)
        codes = [str(code).strip().upper() for code in data.get("hcpcs_codes", [])]
        data = dict(data)
        data["hcpcs_codes"] = codes
        configs[name] = data
    return configs


def list_fraud_types(config_dir: str | Path | None = None) -> list[str]:
    return list(load_fraud_type_configs(config_dir).keys())


def billing_codes_by_type(
    config_dir: str | Path | None = None,
) -> dict[str, list[str]]:
    configs = load_fraud_type_configs(config_dir)
    return {name: list(cfg.get("hcpcs_codes", [])) for name, cfg in configs.items()}


def all_billing_codes(config_dir: str | Path | None = None) -> list[str]:
    seen: list[str] = []
    for codes in billing_codes_by_type(config_dir).values():
        for code in codes:
            if code not in seen:
                seen.append(code)
    return seen


def hcpcs_type_map(config_dir: str | Path | None = None) -> dict[str, str]:
    """First alphabetical fraud type wins when a code appears in multiple YAMLs."""
    mapping: dict[str, str] = {}
    for name in sorted(load_fraud_type_configs(config_dir)):
        for code in billing_codes_by_type(config_dir).get(name, []):
            mapping.setdefault(code, name)
    return mapping


def _rng(seed: int):
    # Local LCG so the sample stays stdlib-only and seed-stable.
    state = seed & 0xFFFFFFFF

    def next_unit() -> float:
        nonlocal state
        # Keep constants under 10 digits so leak checks do not treat them as NPIs.
        state = (1664525 * state + 12345) & 0xFFFFFFFF
        return state / 0xFFFFFFFF

    return next_unit


def _pick_codes(codes: Sequence[str], anomalous: bool, fraud_type: str) -> list[str]:
    if not codes:
        return ["99213"]
    if fraud_type == "hospice":
        if anomalous:
            return [GIP_CODE, "S9129", "G0182"]
        return [ROUTINE_CODE, "0651", "S9126", "G0182"]
    if anomalous:
        return list(codes[: min(3, len(codes))])
    width = min(len(codes), 5)
    return list(codes[:width])


def _month_volume(
    *,
    fraud_type: str,
    anomalous: bool,
    month_index: int,
    jitter: float,
) -> tuple[int, int, float]:
    """Return (benes, claims, paid_multiplier) for one provider-month-code."""
    benes = 52 + int(jitter * 8)
    if anomalous:
        claims_per_bene = 12.0 + jitter * 4.0
        paid_mult = 1.8 + jitter * 0.4
        if fraud_type in {"aba", "behavioral_mill", "home_health", "day_hab"}:
            claims_per_bene = 15.0 + jitter * 3.0
        if fraud_type in {"dme", "genetic", "specialty_drug", "hospice"}:
            paid_mult = 3.2 + jitter * 0.6
        if month_index in {3, 7, 10}:
            claims_per_bene *= 1.15
            paid_mult *= 1.2
    else:
        claims_per_bene = 2.0 + jitter * 1.5
        paid_mult = 0.9 + jitter * 0.2
    claims = max(benes, int(round(benes * claims_per_bene / 4.0)))
    # Keep annual claims-per-bene scoreable under a 20-claim hard filter.
    claims = min(claims, benes * 4)
    return benes, claims, paid_mult


def _emit_claim(
    *,
    npi: str,
    code: str,
    month: str,
    benes: int,
    claims: int,
    paid: float,
    payer: str,
    fraud_type: str,
    label_binary: int,
    cohort: str,
) -> dict[str, Any]:
    return {
        "npi": npi,
        "hcpcs_code": str(code).strip().upper(),
        "claim_month": month,
        "benes": int(benes),
        "claims": int(claims),
        "paid": round(float(paid), 2),
        "payer": payer,
        "fraud_type": fraud_type,
        "label_binary": int(label_binary),
        "cohort": cohort,
    }


def _provider_row(
    *,
    npi: str,
    fraud_type: str,
    payer: str,
    cohort: str,
    label_binary: int,
    serial: int,
) -> dict[str, Any]:
    return {
        "npi": npi,
        "provider_label": f"SYN-{fraud_type.upper()}-{serial:03d}",
        "fraud_type": fraud_type,
        "payer": payer,
        "cohort": cohort,
        "label_binary": int(label_binary),
        "taxonomy_hint": _TAXONOMY.get(fraud_type, "Family Medicine"),
    }


def _payer_for(cfg: Mapping[str, Any], fallback: str = "medicaid") -> str:
    payers = cfg.get("payers") or [fallback]
    if "medicaid" in payers:
        return "medicaid"
    return str(payers[0])


def generate_sample(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Build the full synthetic Medicaid + hospice sample.

    Returns a dict with ``claims``, ``providers``, ``labels``, ``gip_features``,
    and ``configs``. Results are cached per ``(seed, config_dir)``.
    """
    cache_key = (int(seed), str(config_dir) if config_dir is not None else "")
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return cached

    configs = load_fraud_type_configs(config_dir)
    if len(configs) < 14:
        raise FileNotFoundError(
            f"expected 14 fraud-type YAML configs in {config_dir or FRAUD_TYPES_DIR}, "
            f"found {len(configs)}"
        )

    rand = _rng(int(seed))
    claims: list[dict[str, Any]] = []
    providers: list[dict[str, Any]] = []
    npi_index = 1
    serial = 1

    type_names = [
        "aba",
        "ambulance_fraud",
        "behavioral",
        "behavioral_mill",
        "day_hab",
        "dialysis",
        "dme",
        "fqhc",
        "genetic",
        "home_health",
        "hospice",
        "nemt_transport",
        "specialty_drug",
        "telehealth",
    ]

    # General cohort: four providers per fraud type (two clean, two anomalous).
    for fraud_type in type_names:
        cfg = configs[fraud_type]
        codes = list(cfg.get("hcpcs_codes") or [])
        payer = _payer_for(cfg)
        for slot, anomalous in enumerate((False, False, True, True)):
            npi = _npi(npi_index)
            npi_index += 1
            label = 1 if anomalous else 0
            providers.append(
                _provider_row(
                    npi=npi,
                    fraud_type=fraud_type,
                    payer=payer,
                    cohort="general",
                    label_binary=label,
                    serial=serial,
                )
            )
            serial += 1
            chosen = _pick_codes(codes, anomalous, fraud_type)
            unit = _UNIT_PAID[fraud_type]
            for month_index, month in enumerate(CLAIM_MONTHS):
                jitter = rand()
                benes, claim_count, paid_mult = _month_volume(
                    fraud_type=fraud_type,
                    anomalous=anomalous,
                    month_index=month_index,
                    jitter=jitter,
                )
                per_code_claims = max(1, claim_count // len(chosen))
                for code in chosen:
                    code_unit = unit
                    if fraud_type == "hospice" and code == GIP_CODE:
                        code_unit = 820.0 if anomalous else 780.0
                    paid = per_code_claims * code_unit * paid_mult
                    claims.append(
                        _emit_claim(
                            npi=npi,
                            code=code,
                            month=month,
                            benes=benes,
                            claims=per_code_claims,
                            paid=paid,
                            payer=payer,
                            fraud_type=fraud_type,
                            label_binary=label,
                            cohort="general",
                        )
                    )

    # Extra mixed controls so the general model sees non-specialty billing.
    for slot, anomalous in enumerate((False, False, True, True)):
        npi = _npi(npi_index)
        npi_index += 1
        label = 1 if anomalous else 0
        providers.append(
            _provider_row(
                npi=npi,
                fraud_type="general",
                payer="medicaid",
                cohort="general",
                label_binary=label,
                serial=serial,
            )
        )
        serial += 1
        chosen = ["99213", "99214"] if not anomalous else ["99215", "J3490"]
        for month_index, month in enumerate(CLAIM_MONTHS):
            jitter = rand()
            benes, claim_count, paid_mult = _month_volume(
                fraud_type="general",
                anomalous=anomalous,
                month_index=month_index,
                jitter=jitter,
            )
            per_code_claims = max(1, claim_count // len(chosen))
            for code in chosen:
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code=code,
                        month=month,
                        benes=benes,
                        claims=per_code_claims,
                        paid=per_code_claims * _UNIT_PAID["general"] * paid_mult,
                        payer="medicaid",
                        fraud_type="general",
                        label_binary=label,
                        cohort="general",
                    )
                )

    # Dedicated hospice cohort for the Hospice XGBoost model.
    hospice_cfg = configs["hospice"]
    hospice_payer = _payer_for(hospice_cfg, fallback="medicare")
    for slot in range(32):
        anomalous = slot >= 16
        npi = _npi(100 + slot)
        label = 1 if anomalous else 0
        providers.append(
            _provider_row(
                npi=npi,
                fraud_type="hospice",
                payer=hospice_payer,
                cohort="hospice",
                label_binary=label,
                serial=serial,
            )
        )
        serial += 1
        for month_index, month in enumerate(CLAIM_MONTHS):
            jitter = rand()
            benes = 55 + int(jitter * 10)
            if anomalous:
                # Pure or near-pure GIP: 0659 with little or no 0650.
                gip_claims = 40 + int(jitter * 12)
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code=GIP_CODE,
                        month=month,
                        benes=benes,
                        claims=gip_claims,
                        paid=gip_claims * (800.0 + jitter * 80.0),
                        payer=hospice_payer,
                        fraud_type="hospice",
                        label_binary=label,
                        cohort="hospice",
                    )
                )
                if slot % 4 == 0:
                    routine_claims = 4
                    claims.append(
                        _emit_claim(
                            npi=npi,
                            code=ROUTINE_CODE,
                            month=month,
                            benes=benes,
                            claims=routine_claims,
                            paid=routine_claims * 155.0,
                            payer=hospice_payer,
                            fraud_type="hospice",
                            label_binary=label,
                            cohort="hospice",
                        )
                    )
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code="S9129",
                        month=month,
                        benes=benes,
                        claims=8,
                        paid=8 * 790.0,
                        payer=hospice_payer,
                        fraud_type="hospice",
                        label_binary=label,
                        cohort="hospice",
                    )
                )
            else:
                routine_claims = 48 + int(jitter * 10)
                gip_claims = 3 + int(jitter * 2)
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code=ROUTINE_CODE,
                        month=month,
                        benes=benes,
                        claims=routine_claims,
                        paid=routine_claims * (148.0 + jitter * 10.0),
                        payer=hospice_payer,
                        fraud_type="hospice",
                        label_binary=label,
                        cohort="hospice",
                    )
                )
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code=GIP_CODE,
                        month=month,
                        benes=max(4, benes // 12),
                        claims=gip_claims,
                        paid=gip_claims * 820.0,
                        payer=hospice_payer,
                        fraud_type="hospice",
                        label_binary=label,
                        cohort="hospice",
                    )
                )
                claims.append(
                    _emit_claim(
                        npi=npi,
                        code="S9126",
                        month=month,
                        benes=benes,
                        claims=10,
                        paid=10 * 150.0,
                        payer=hospice_payer,
                        fraud_type="hospice",
                        label_binary=label,
                        cohort="hospice",
                    )
                )

    # Catalog pass: every YAML billing code appears at least once.
    catalog_npi = _npi(200)
    providers.append(
        _provider_row(
            npi=catalog_npi,
            fraud_type="general",
            payer="medicaid",
            cohort="catalog",
            label_binary=0,
            serial=serial,
        )
    )
    present = {row["hcpcs_code"] for row in claims}
    for fraud_type, cfg in configs.items():
        payer = _payer_for(cfg)
        for code in cfg.get("hcpcs_codes") or []:
            code_u = str(code).strip().upper()
            if code_u in present:
                continue
            claims.append(
                _emit_claim(
                    npi=catalog_npi,
                    code=code_u,
                    month=CLAIM_MONTHS[0],
                    benes=12,
                    claims=12,
                    paid=12 * _UNIT_PAID.get(fraud_type, 90.0),
                    payer=payer,
                    fraud_type=fraud_type,
                    label_binary=0,
                    cohort="catalog",
                )
            )
            present.add(code_u)

    labels = [
        {
            "npi": row["npi"],
            "label": float(row["label_binary"]),
            "label_binary": int(row["label_binary"]),
            "label_source": "synthetic",
            "fraud_type": row["fraud_type"],
            "cohort": row["cohort"],
        }
        for row in providers
    ]
    sample = {
        "claims": claims,
        "providers": providers,
        "labels": labels,
        "gip_features": compute_gip_features(claims),
        "configs": configs,
        "seed": int(seed),
    }
    _CACHE[cache_key] = sample
    return sample


def load_claims(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
    cohort: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(generate_sample(seed=seed, config_dir=config_dir)["claims"])
    if cohort is None:
        return rows
    return [row for row in rows if row["cohort"] == cohort]


def load_providers(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
    cohort: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(generate_sample(seed=seed, config_dir=config_dir)["providers"])
    if cohort is None:
        return rows
    return [row for row in rows if row["cohort"] == cohort]


def load_labels(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
    cohort: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(generate_sample(seed=seed, config_dir=config_dir)["labels"])
    if cohort is None:
        return rows
    return [row for row in rows if row["cohort"] == cohort]


def load_nppes(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Synthetic NPPES-like rows: NPI plus specialty hint. No real provider names."""
    rows = []
    for provider in load_providers(seed=seed, config_dir=config_dir):
        rows.append(
            {
                "npi": provider["npi"],
                "NPI": provider["npi"],
                "specialty": provider["taxonomy_hint"],
                "taxonomy_code": "",
                "provider_label": provider["provider_label"],
            }
        )
    return rows


def medicaid_rows(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Claim rows for the General Medicaid sample, including catalog codes."""
    return [
        row
        for row in load_claims(seed=seed, config_dir=config_dir)
        if row["cohort"] in {"general", "catalog"}
    ]


def general_rows(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    return medicaid_rows(seed=seed, config_dir=config_dir)


def hospice_rows(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Claim rows for hospice providers used by the Hospice model."""
    return [
        row
        for row in load_claims(seed=seed, config_dir=config_dir)
        if row["fraud_type"] == "hospice"
    ]


def sample(
    kind: str = "general",
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    resolved = (kind or "general").strip().lower()
    if resolved in {"hospice"}:
        return hospice_rows(seed=seed, config_dir=config_dir)
    if resolved in {"general", "medicaid"}:
        return medicaid_rows(seed=seed, config_dir=config_dir)
    raise ValueError("kind must be 'general', 'medicaid', or 'hospice'")


def rows(
    kind: str = "general",
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    return sample(kind=kind, seed=seed, config_dir=config_dir)


def load_sample(
    kind: str = "general",
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    return sample(kind=kind, seed=seed, config_dir=config_dir)


def scan_billing_codes(
    claims: Iterable[Mapping[str, Any]] | None = None,
    config_dir: str | Path | None = None,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Scan claim HCPCS/CPT/UB-04 codes against the fraud-type YAML configs."""
    configs = load_fraud_type_configs(config_dir)
    mapping = hcpcs_type_map(config_dir)
    rows = list(claims) if claims is not None else load_claims(seed=seed, config_dir=config_dir)
    hits: dict[str, int] = defaultdict(int)
    unmatched: dict[str, int] = defaultdict(int)
    codes_by_type: dict[str, set[str]] = {name: set() for name in configs}
    for row in rows:
        code = str(row.get("hcpcs_code", "")).strip().upper()
        fraud_type = mapping.get(code)
        if fraud_type is None:
            unmatched[code] += 1
            continue
        hits[fraud_type] += 1
        codes_by_type[fraud_type].add(code)
    yaml_codes = {code for cfg in configs.values() for code in cfg.get("hcpcs_codes", [])}
    seen_codes = {str(row.get("hcpcs_code", "")).strip().upper() for row in rows}
    return {
        "n_claims": len(rows),
        "hits_by_type": dict(hits),
        "codes_by_type": {name: sorted(codes) for name, codes in codes_by_type.items()},
        "unmatched_codes": dict(unmatched),
        "yaml_codes_missing_from_sample": sorted(yaml_codes - seen_codes),
        "types_with_zero_hits": sorted(name for name in configs if hits.get(name, 0) == 0),
    }


def compute_gip_features(
    claims: Iterable[Mapping[str, Any]] | None = None,
    seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """Per-NPI GIP features from monthly ``0659`` / ``0650`` billing."""
    rows = list(claims) if claims is not None else load_claims(seed=seed)
    by_npi: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        code = str(row.get("hcpcs_code", "")).strip().upper()
        if code in {GIP_CODE, ROUTINE_CODE}:
            by_npi[str(row["npi"])].append(row)

    features: list[dict[str, Any]] = []
    for npi, sub in sorted(by_npi.items()):
        gip_paid = 0.0
        routine_paid = 0.0
        gip_months: dict[str, float] = defaultdict(float)
        routine_months: dict[str, float] = defaultdict(float)
        for row in sub:
            month = str(row["claim_month"])
            paid = float(row["paid"])
            claim_count = float(row["claims"])
            if str(row["hcpcs_code"]).strip().upper() == GIP_CODE:
                gip_paid += paid
                gip_months[month] += claim_count
            else:
                routine_paid += paid
                routine_months[month] += claim_count
        hospice_paid = gip_paid + routine_paid
        gip_ratio = gip_paid / hospice_paid if hospice_paid else 0.0
        pure_gip_months = sum(
            1 for month in gip_months if month not in routine_months or routine_months[month] == 0
        )
        breach_months = 0
        for month, gip_claims in gip_months.items():
            routine_claims = routine_months.get(month, 0.0)
            if gip_claims > routine_claims:
                breach_months += 1
        breach_ratio = breach_months / max(len(gip_months), 1)
        features.append(
            {
                "npi": npi,
                "gip_ratio": round(gip_ratio, 6),
                "sustained_pure_gip_months": float(pure_gip_months),
                "gip_cap_breach_ratio": round(breach_ratio, 6),
            }
        )
    return features


def gip_features(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    return list(generate_sample(seed=seed, config_dir=config_dir)["gip_features"])


def _aggregate_provider_features(
    claims: Sequence[Mapping[str, Any]],
    providers: Sequence[Mapping[str, Any]],
    gip_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    gip_by_npi = {row["npi"]: row for row in gip_rows}
    claims_by_npi: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in claims:
        claims_by_npi[str(row["npi"])].append(row)

    matrix: list[dict[str, Any]] = []
    for provider in providers:
        npi = str(provider["npi"])
        rows = claims_by_npi.get(npi, [])
        total_paid = sum(float(row["paid"]) for row in rows)
        total_claims = sum(int(row["claims"]) for row in rows)
        # Monthly unique-bene counts are not additive; use the max month as census.
        benes_by_month: dict[str, int] = defaultdict(int)
        months = set()
        codes = set()
        for row in rows:
            month = str(row["claim_month"])
            months.add(month)
            codes.add(str(row["hcpcs_code"]))
            benes_by_month[month] = max(benes_by_month[month], int(row["benes"]))
        total_benes = max(benes_by_month.values()) if benes_by_month else 0
        claims_per_bene = (total_claims / total_benes) if total_benes else 0.0
        paid_per_claim = (total_paid / total_claims) if total_claims else 0.0
        gip = gip_by_npi.get(npi, {})
        matrix.append(
            {
                "npi": npi,
                "fraud_type": provider["fraud_type"],
                "cohort": provider["cohort"],
                "label_binary": int(provider["label_binary"]),
                "total_paid": round(total_paid, 2),
                "total_claims": int(total_claims),
                "total_benes": int(total_benes),
                "claims_per_bene": round(claims_per_bene, 6),
                "paid_per_claim": round(paid_per_claim, 6),
                "n_hcpcs": len(codes),
                "n_months": len(months),
                "gip_ratio": float(gip.get("gip_ratio", 0.0)),
                "sustained_pure_gip_months": float(gip.get("sustained_pure_gip_months", 0.0)),
                "gip_cap_breach_ratio": float(gip.get("gip_cap_breach_ratio", 0.0)),
            }
        )
    return matrix


def training_matrix(
    cohort: str = "general",
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Labeled provider features for General or Hospice XGBoost train/score.

    ``cohort="general"`` includes every non-catalog provider.
    ``cohort="hospice"`` includes hospice-cohort providers plus general-cohort
    hospice billers so GIP features are populated.
    """
    sample = generate_sample(seed=seed, config_dir=config_dir)
    providers = [row for row in sample["providers"] if row["cohort"] != "catalog"]
    if cohort == "hospice":
        providers = [row for row in providers if row["fraud_type"] == "hospice"]
    elif cohort != "general":
        raise ValueError("cohort must be 'general' or 'hospice'")
    npis = {row["npi"] for row in providers}
    claims = [row for row in sample["claims"] if row["npi"] in npis]
    return _aggregate_provider_features(claims, providers, sample["gip_features"])


def general_cohort(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> dict[str, Any]:
    sample = generate_sample(seed=seed, config_dir=config_dir)
    providers = [row for row in sample["providers"] if row["cohort"] == "general"]
    npis = {row["npi"] for row in providers}
    return {
        "claims": [row for row in sample["claims"] if row["npi"] in npis],
        "providers": providers,
        "labels": [row for row in sample["labels"] if row["npi"] in npis],
        "features": training_matrix("general", seed=seed, config_dir=config_dir),
    }


def hospice_cohort(
    seed: int = DEFAULT_SEED,
    config_dir: str | Path | None = None,
) -> dict[str, Any]:
    sample = generate_sample(seed=seed, config_dir=config_dir)
    providers = [
        row
        for row in sample["providers"]
        if row["fraud_type"] == "hospice" and row["cohort"] != "catalog"
    ]
    npis = {row["npi"] for row in providers}
    return {
        "claims": [row for row in sample["claims"] if row["npi"] in npis],
        "providers": providers,
        "labels": [row for row in sample["labels"] if row["npi"] in npis],
        "gip_features": [row for row in sample["gip_features"] if row["npi"] in npis],
        "features": training_matrix("hospice", seed=seed, config_dir=config_dir),
    }


def as_dataframe(rows: Sequence[Mapping[str, Any]]):
    """Optional pandas conversion. Raises ImportError if pandas is absent."""
    import pandas as pd

    return pd.DataFrame(list(rows))


__all__ = [
    "CLAIM_COLUMNS",
    "CLAIM_MONTHS",
    "DEFAULT_SEED",
    "FEATURE_COLUMNS",
    "FRAUD_TYPES_DIR",
    "GIP_CODE",
    "LABEL_COLUMNS",
    "NPI_MAX",
    "NPI_MIN",
    "PROVIDER_COLUMNS",
    "ROUTINE_CODE",
    "all_billing_codes",
    "as_dataframe",
    "billing_codes_by_type",
    "compute_gip_features",
    "general_cohort",
    "general_rows",
    "generate_sample",
    "gip_features",
    "hcpcs_type_map",
    "hospice_cohort",
    "hospice_rows",
    "is_synthetic_npi",
    "list_fraud_types",
    "load_claims",
    "load_fraud_type_configs",
    "load_labels",
    "load_nppes",
    "load_providers",
    "load_sample",
    "medicaid_rows",
    "rows",
    "sample",
    "scan_billing_codes",
    "synthetic_general",
    "synthetic_hospice",
    "synthetic_medicaid",
    "training_matrix",
]


# Lane 3 CLI / test aliases
synthetic_medicaid = medicaid_rows
synthetic_general = general_rows
synthetic_hospice = hospice_rows
medicaid_sample = medicaid_rows
general_sample = general_rows
hospice_sample = hospice_rows
synthetic_rows = rows

