"""Score Medicaid providers from the public HHS spending schema.

Loads claim-month rows, aggregates to NPI, and computes robust z-score signals.
No warehouse credentials, no private project identifiers, and no hardcoded
provider lists.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd

from detection.hospice_metrics import HOSPICE_CODES, _normalize_code

PathLike = Union[str, Path]

SIGNAL_WEIGHTS: dict[str, float] = {
    "z_paid": 0.20,
    "z_claims": 0.15,
    "z_claims_per_bene": 0.20,
    "z_paid_per_claim": 0.15,
    "z_hcpcs_breadth": 0.15,
    "z_spike": 0.15,
    "z_temporal": 0.10,
}

EXCLUDE_TAXONOMIES: frozenset[str] = frozenset({
    "General Acute Care Hospital",
    "Clinical Medical Laboratory",
})

PRIORITY_TAXONOMIES: frozenset[str] = frozenset({
    "Family Medicine",
    "Internal Medicine",
    "Pain Management",
    "Addiction Medicine",
    "Durable Medical Equipment",
    "Home Health",
    "Hospice",
})

HOSPICE_TAXONOMY_CODES: frozenset[str] = frozenset({"251G00000X"})

PUBLIC_CLAIM_COLUMNS = {
    "BILLING_PROVIDER_NPI_NUM": "npi",
    "SERVICING_PROVIDER_NPI_NUM": "servicing_npi",
    "HCPCS_CODE": "hcpcs_code",
    "CLAIM_FROM_MONTH": "claim_month",
    "TOTAL_PAID": "paid",
    "NPI": "npi",
    "HCPCS_Code": "hcpcs_code",
    "year_month": "claim_month",
}

# Live HHS files use TOTAL_PATIENTS / TOTAL_CLAIM_LINES. Older extracts use
# TOTAL_UNIQUE_BENEFICIARIES / TOTAL_CLAIMS. Prefer the live names when both exist.
LIVE_BENES_COLUMNS = ("TOTAL_PATIENTS",)
LEGACY_BENES_COLUMNS = ("TOTAL_UNIQUE_BENEFICIARIES",)
LIVE_CLAIMS_COLUMNS = ("TOTAL_CLAIM_LINES",)
LEGACY_CLAIMS_COLUMNS = ("TOTAL_CLAIMS",)


def _rename_if_absent(df: pd.DataFrame, source: str, dest: str) -> pd.DataFrame:
    if source in df.columns and dest not in df.columns:
        return df.rename(columns={source: dest})
    return df


def _map_count_column(
    df: pd.DataFrame,
    dest: str,
    live_names: tuple[str, ...],
    legacy_names: tuple[str, ...],
) -> pd.DataFrame:
    if dest in df.columns:
        return df
    for source in live_names + legacy_names:
        if source in df.columns:
            return df.rename(columns={source: dest})
    return df


def _robust_zscore(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").fillna(0.0)
    median = values.median()
    mad = (values - median).abs().median() * 1.4826
    if mad == 0:
        return pd.Series(0.0, index=series.index)
    return ((values - median) / mad).replace([np.inf, -np.inf], np.nan).fillna(0.0)


def normalize_claims(df: pd.DataFrame) -> pd.DataFrame:
    """Map public HHS or already-normalized columns onto the scanner schema."""
    out = df.copy()
    for source, dest in PUBLIC_CLAIM_COLUMNS.items():
        out = _rename_if_absent(out, source, dest)
    out = _map_count_column(out, "benes", LIVE_BENES_COLUMNS, LEGACY_BENES_COLUMNS)
    out = _map_count_column(out, "claims", LIVE_CLAIMS_COLUMNS, LEGACY_CLAIMS_COLUMNS)
    if "npi" not in out.columns:
        raise ValueError(
            "Claims table needs BILLING_PROVIDER_NPI_NUM or npi. "
            "See docs/DATA_DOWNLOAD.md for the public HHS schema."
        )
    out["npi"] = out["npi"].astype(str).str.strip()
    if "hcpcs_code" not in out.columns:
        out["hcpcs_code"] = "UNKNOWN"
    out["hcpcs_code"] = out["hcpcs_code"].map(_normalize_code)
    if "claim_month" not in out.columns:
        out["claim_month"] = "unknown"
    out["claim_month"] = out["claim_month"].astype(str)
    for col, default in (("benes", 0), ("claims", 0), ("paid", 0.0)):
        if col not in out.columns:
            out[col] = default
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(default)
    out["claims"] = out["claims"].astype(int)
    out["benes"] = out["benes"].astype(int)
    return out


def load_claims(path: PathLike) -> pd.DataFrame:
    """Read a CSV of public Medicaid spending rows and normalize columns."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Claims file not found: {csv_path}")
    raw = pd.read_csv(csv_path, dtype=str, low_memory=False)
    return normalize_claims(raw)


def load_nppes_specialty(path: PathLike) -> pd.DataFrame:
    """Read NPI and taxonomy from a public NPPES dissemination CSV."""
    nppes_path = Path(path)
    if not nppes_path.exists():
        raise FileNotFoundError(f"NPPES file not found: {nppes_path}")
    raw = pd.read_csv(nppes_path, dtype=str, low_memory=False)
    npi_col = "NPI" if "NPI" in raw.columns else "npi"
    if npi_col not in raw.columns:
        raise ValueError("NPPES file needs an NPI column")

    taxonomy_col = None
    for candidate in (
        "Healthcare Provider Taxonomy Code_1",
        "taxonomy_code",
        "specialty",
    ):
        if candidate in raw.columns:
            taxonomy_col = candidate
            break
    out = pd.DataFrame({"npi": raw[npi_col].astype(str).str.strip()})
    if taxonomy_col is None:
        out["taxonomy_code"] = ""
        out["specialty"] = "Unknown"
        return out.drop_duplicates("npi")

    out["taxonomy_code"] = raw[taxonomy_col].fillna("").astype(str).str.strip()
    out["specialty"] = out["taxonomy_code"].map(_taxonomy_to_specialty)
    return out.drop_duplicates("npi")


def _taxonomy_to_specialty(code: str) -> str:
    mapping = {
        "251G00000X": "Hospice",
        "251E00000X": "Home Health",
        "332B00000X": "Durable Medical Equipment",
        "207Q00000X": "Family Medicine",
        "207R00000X": "Internal Medicine",
        "208VP0014X": "Pain Management",
        "207RA0401X": "Addiction Medicine",
        "282N00000X": "General Acute Care Hospital",
        "291U00000X": "Clinical Medical Laboratory",
    }
    return mapping.get(str(code).strip().upper(), "Unknown")


def _spike_ratio(monthly_paid: pd.Series) -> float:
    if len(monthly_paid) < 4:
        return 1.0
    q1 = monthly_paid.quantile(0.25)
    q3 = monthly_paid.quantile(0.75)
    iqr = q3 - q1
    threshold = q3 + 1.5 * iqr
    max_paid = float(monthly_paid.max())
    if threshold == 0:
        return 1.0
    if max_paid > threshold:
        return float(min(max_paid / threshold, 100.0))
    return 1.0


def _ramp_then_vanish_score(monthly_paid: pd.Series) -> float:
    if len(monthly_paid) < 6:
        return 0.0
    values = monthly_paid.values.astype(float)
    peak_idx = int(np.argmax(values))
    if peak_idx < 3 or peak_idx >= len(values) - 2:
        return 0.0
    ramp = values[peak_idx - 3 : peak_idx + 1]
    ramp_increasing = all(ramp[i] < ramp[i + 1] for i in range(len(ramp) - 1))
    peak_val = values[peak_idx]
    if peak_val == 0:
        return 0.0
    tail = values[peak_idx + 1 : peak_idx + 3]
    tail_collapsed = all(t < 0.2 * peak_val for t in tail)
    if ramp_increasing and tail_collapsed:
        ramp_ratio = peak_val / max(ramp[0], 1.0)
        return min(ramp_ratio / 100.0, 1.0)
    return 0.0


def compute_temporal_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Month-over-month spike, ramp-vanish, and trend scores per NPI."""
    monthly = (
        df.groupby(["npi", "claim_month"], as_index=False)
        .agg(paid=("paid", "sum"), benes=("benes", "sum"), claims=("claims", "sum"))
        .sort_values(["npi", "claim_month"])
    )
    rows = []
    for npi, group in monthly.groupby("npi"):
        group = group.set_index("claim_month").sort_index()
        paid = group["paid"]
        spike_ratio = _spike_ratio(paid)
        if len(paid) >= 4:
            q1 = paid.quantile(0.25)
            q3 = paid.quantile(0.75)
            threshold = q3 + 1.5 * (q3 - q1)
            spike_count = int((paid > threshold).sum()) if threshold > 0 else 0
        else:
            spike_count = 0
        rolling_mean = paid.rolling(window=3, min_periods=1).mean().shift(1)
        rolling_ratio = paid / rolling_mean.replace(0, np.nan)
        rolling_spikes = int((rolling_ratio > 2.0).sum())
        spike_count = max(spike_count, rolling_spikes)
        max_spike_ratio = max(spike_ratio, float(rolling_ratio.max()) if rolling_spikes else 1.0)
        ramp_score = _ramp_then_vanish_score(paid)
        if len(paid) >= 3 and float(paid.std()) > 0:
            slope = float(np.polyfit(np.arange(len(paid), dtype=float), paid.values.astype(float), 1)[0])
            trend = "increasing" if slope > 0 else "decreasing"
        elif len(paid) >= 3:
            trend = "flat"
        else:
            trend = "insufficient_data"
        temporal_score = min(
            min(spike_count * 5.0, 30.0) + min(max_spike_ratio * 3.0, 40.0) + ramp_score * 30.0,
            100.0,
        )
        rows.append(
            {
                "npi": npi,
                "spike_count": spike_count,
                "max_spike_ratio": round(float(max_spike_ratio), 2),
                "ramp_vanish_score": round(float(ramp_score), 4),
                "trend_direction": trend,
                "temporal_score": round(float(temporal_score), 4),
            }
        )
    return pd.DataFrame(rows)


def _assign_fraud_type(claims: pd.DataFrame, agg: pd.DataFrame) -> pd.Series:
    hospice_npis = set(
        claims.loc[claims["hcpcs_code"].isin(HOSPICE_CODES), "npi"].astype(str)
    )
    if "specialty" in agg.columns:
        hospice_npis |= set(agg.loc[agg["specialty"] == "Hospice", "npi"].astype(str))
    if "taxonomy_code" in agg.columns:
        hospice_npis |= set(
            agg.loc[agg["taxonomy_code"].isin(HOSPICE_TAXONOMY_CODES), "npi"].astype(str)
        )
    types = []
    for npi, specialty in zip(agg["npi"].astype(str), agg.get("specialty", pd.Series("Unknown", index=agg.index))):
        if npi in hospice_npis or specialty == "Hospice":
            types.append("hospice")
        elif specialty == "Home Health":
            types.append("home_health")
        elif specialty == "Durable Medical Equipment":
            types.append("dme")
        else:
            types.append("general")
    return pd.Series(types, index=agg.index)


def compute_fraud_scores(
    df: pd.DataFrame,
    nppes: Optional[pd.DataFrame] = None,
    min_claims: int = 1,
    min_benes: int = 0,
) -> pd.DataFrame:
    """Aggregate claim rows to NPI and compute multi-signal fraud scores."""
    claims = normalize_claims(df)
    if claims.empty:
        return claims

    agg = (
        claims.groupby("npi", as_index=False)
        .agg(
            total_paid=("paid", "sum"),
            total_claims=("claims", "sum"),
            total_benes=("benes", "sum"),
            n_hcpcs=("hcpcs_code", "nunique"),
            n_months=("claim_month", "nunique"),
        )
    )
    if "specialty" in claims.columns:
        specialty = claims.groupby("npi")["specialty"].first()
        agg["specialty"] = agg["npi"].map(specialty).fillna("Unknown")
    else:
        agg["specialty"] = "Unknown"

    if nppes is not None and not nppes.empty:
        spec = nppes.copy()
        spec["npi"] = spec["npi"].astype(str)
        agg = agg.merge(spec, on="npi", how="left", suffixes=("", "_nppes"))
        if "specialty_nppes" in agg.columns:
            agg["specialty"] = agg["specialty_nppes"].fillna(agg["specialty"])
            agg = agg.drop(columns=["specialty_nppes"])
        if "taxonomy_code" not in agg.columns and "taxonomy_code_nppes" in agg.columns:
            agg["taxonomy_code"] = agg["taxonomy_code_nppes"]

    agg["claims_per_bene"] = agg["total_claims"] / agg["total_benes"].replace(0, np.nan)
    agg["paid_per_claim"] = agg["total_paid"] / agg["total_claims"].replace(0, np.nan)
    agg["claims_per_bene"] = agg["claims_per_bene"].fillna(0.0)
    agg["paid_per_claim"] = agg["paid_per_claim"].fillna(0.0)

    if min_benes > 0:
        agg = agg[agg["total_benes"] >= min_benes]
    if min_claims > 0:
        agg = agg[agg["total_claims"] >= min_claims]
    if agg.empty:
        return agg.reset_index(drop=True)

    monthly = claims.groupby(["npi", "claim_month"])["paid"].sum().reset_index()
    spike_rows = [
        {"npi": npi, "spike_ratio": _spike_ratio(group["paid"])}
        for npi, group in monthly.groupby("npi")
    ]
    agg = agg.merge(pd.DataFrame(spike_rows), on="npi", how="left")
    agg["spike_ratio"] = agg["spike_ratio"].fillna(1.0)

    agg["specialty_weight"] = 1.0
    agg.loc[agg["specialty"].isin(EXCLUDE_TAXONOMIES), "specialty_weight"] = 0.1
    agg.loc[agg["specialty"].isin(PRIORITY_TAXONOMIES), "specialty_weight"] = 1.5

    agg["z_paid"] = _robust_zscore(agg["total_paid"])
    agg["z_claims"] = _robust_zscore(agg["total_claims"])
    agg["z_claims_per_bene"] = _robust_zscore(agg["claims_per_bene"])
    agg["z_paid_per_claim"] = _robust_zscore(agg["paid_per_claim"])
    agg["z_hcpcs_breadth"] = _robust_zscore(agg["n_hcpcs"])
    log_paid = np.log10(agg["total_paid"].clip(lower=10))
    agg["z_code_concentration"] = _robust_zscore(log_paid / agg["n_hcpcs"].clip(lower=1))
    agg["z_spike"] = _robust_zscore(agg["spike_ratio"])

    temporal = compute_temporal_scores(claims)
    if not temporal.empty:
        agg = agg.merge(temporal, on="npi", how="left")
    for col, default in (
        ("temporal_score", 0.0),
        ("spike_count", 0),
        ("max_spike_ratio", 1.0),
        ("ramp_vanish_score", 0.0),
        ("trend_direction", "unknown"),
    ):
        if col not in agg.columns:
            agg[col] = default
        agg[col] = agg[col].fillna(default)
    agg["z_temporal"] = _robust_zscore(agg["temporal_score"])

    agg["fraud_type"] = _assign_fraud_type(claims, agg)
    agg["source"] = "medicaid"

    signal_cols = list(SIGNAL_WEIGHTS.keys()) + ["z_code_concentration"]
    weights = dict(SIGNAL_WEIGHTS)
    weights["z_code_concentration"] = 0.10
    total_w = sum(weights.values())
    clipped = pd.DataFrame({col: agg[col].clip(lower=0) for col in signal_cols}, index=agg.index)
    weighted = sum(clipped[col] * (weights[col] / total_w) for col in signal_cols)
    agg["fraud_score"] = (weighted * agg["specialty_weight"]).round(4)
    agg["pipeline_raw"] = agg["fraud_score"]

    agg = agg.sort_values("fraud_score", ascending=False).reset_index(drop=True)
    return agg


def score_claims(
    claims: pd.DataFrame,
    nppes: Optional[pd.DataFrame] = None,
    min_claims: int = 1,
    min_benes: int = 0,
) -> pd.DataFrame:
    """Normalize and score a claims table."""
    return compute_fraud_scores(
        claims, nppes=nppes, min_claims=min_claims, min_benes=min_benes
    )
