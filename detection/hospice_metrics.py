"""Hospice provider comparison metrics from public claim rows.

Computes per-NPI General Inpatient (GIP, revenue code 0659) and Routine Home
Care (RHC, revenue code 0650) statistics from a claims table. Inputs are the
public HHS Medicaid schema or the already-normalized scanner columns. There is
no database connection and no private snapshot path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd

GIP_CODE = "0659"
RHC_CODE = "0650"
HOSPICE_CODES = frozenset({GIP_CODE, RHC_CODE})

PathLike = Union[str, Path]

_CACHE: dict[str, pd.DataFrame] = {}


def _normalize_code(value: object) -> str:
    text = str(value).strip().upper()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text.zfill(4) if text.isdigit() and len(text) <= 4 else text


def _claims_view(claims: pd.DataFrame) -> pd.DataFrame:
    """Return a frame with npi, hcpcs_code, claim_month, paid, claims, benes."""
    df = claims.copy()
    rename = {
        "BILLING_PROVIDER_NPI_NUM": "npi",
        "SERVICING_PROVIDER_NPI_NUM": "servicing_npi",
        "NPI": "npi",
        "HCPCS_CODE": "hcpcs_code",
        "HCPCS_Code": "hcpcs_code",
        "CLAIM_FROM_MONTH": "claim_month",
        "year_month": "claim_month",
        "TOTAL_PAID": "paid",
        "Total_Paid": "paid",
        "Total_Claims": "claims",
        "Total_Benes": "benes",
    }
    for source, dest in rename.items():
        if source in df.columns and dest not in df.columns:
            df = df.rename(columns={source: dest})
    if "benes" not in df.columns:
        for source in ("TOTAL_PATIENTS", "TOTAL_UNIQUE_BENEFICIARIES"):
            if source in df.columns:
                df = df.rename(columns={source: "benes"})
                break
    if "claims" not in df.columns:
        for source in ("TOTAL_CLAIM_LINES", "TOTAL_CLAIMS"):
            if source in df.columns:
                df = df.rename(columns={source: "claims"})
                break
    required = ("npi", "hcpcs_code")
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Hospice metrics need columns {missing} on the claims table")
    df["npi"] = df["npi"].astype(str).str.strip()
    df["hcpcs_code"] = df["hcpcs_code"].map(_normalize_code)
    if "claim_month" not in df.columns:
        df["claim_month"] = "unknown"
    df["claim_month"] = df["claim_month"].astype(str)
    for col, default in (("paid", 0.0), ("claims", 0.0), ("benes", 0.0)):
        if col not in df.columns:
            df[col] = default
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(default)
    return df


def compute_hospice_metrics(claims: pd.DataFrame) -> pd.DataFrame:
    """Build per-NPI hospice comparison metrics from claim rows.

    Returns one row per NPI that billed 0650 or 0659, with:
    mean_pct_0659, gip_ratio, sustained_pure_gip_months, gip_cap_breach_ratio,
    total_paid, total_claims, total_benes, paid_per_bene, claims_per_bene,
    n_months, anomaly_score.
    """
    df = _claims_view(claims)
    hospice = df[df["hcpcs_code"].isin(HOSPICE_CODES)].copy()
    columns = [
        "NPI",
        "n_months",
        "total_paid",
        "total_claims",
        "total_benes",
        "gip_paid",
        "rhc_paid",
        "gip_claims",
        "rhc_claims",
        "mean_pct_0659",
        "gip_ratio",
        "sustained_pure_gip_months",
        "gip_cap_breach_ratio",
        "paid_per_bene",
        "claims_per_bene",
        "anomaly_score",
    ]
    if hospice.empty:
        return pd.DataFrame(columns=columns)

    rows = []
    for npi, sub in hospice.groupby("npi"):
        gip = sub[sub["hcpcs_code"] == GIP_CODE]
        rhc = sub[sub["hcpcs_code"] == RHC_CODE]
        gip_paid = float(gip["paid"].sum())
        rhc_paid = float(rhc["paid"].sum())
        hospice_paid = gip_paid + rhc_paid
        gip_ratio = gip_paid / hospice_paid if hospice_paid > 0 else 0.0

        gip_months = set(gip["claim_month"].unique())
        rhc_months = set(rhc["claim_month"].unique())
        pure_gip_months = len(gip_months - rhc_months)

        breach_months = pure_gip_months
        for month in gip_months & rhc_months:
            g_c = float(gip.loc[gip["claim_month"] == month, "claims"].sum())
            r_c = float(rhc.loc[rhc["claim_month"] == month, "claims"].sum())
            if g_c > r_c:
                breach_months += 1
        gip_cap_breach_ratio = breach_months / max(len(gip_months), 1)

        total_paid = float(sub["paid"].sum())
        total_claims = float(sub["claims"].sum())
        total_benes = float(sub["benes"].sum())
        paid_per_bene = total_paid / max(total_benes, 1.0)
        claims_per_bene = total_claims / max(total_benes, 1.0)
        n_months = int(sub["claim_month"].nunique())

        rows.append(
            {
                "NPI": str(npi),
                "n_months": n_months,
                "total_paid": total_paid,
                "total_claims": total_claims,
                "total_benes": total_benes,
                "gip_paid": gip_paid,
                "rhc_paid": rhc_paid,
                "gip_claims": float(gip["claims"].sum()),
                "rhc_claims": float(rhc["claims"].sum()),
                "mean_pct_0659": round(100.0 * gip_ratio, 4),
                "gip_ratio": float(gip_ratio),
                "sustained_pure_gip_months": float(pure_gip_months),
                "gip_cap_breach_ratio": float(gip_cap_breach_ratio),
                "paid_per_bene": float(paid_per_bene),
                "claims_per_bene": float(claims_per_bene),
            }
        )

    result = pd.DataFrame(rows)
    gip_z = _robust_z(result["mean_pct_0659"])
    paid_z = _robust_z(result["paid_per_bene"])
    duration_z = _robust_z(result["sustained_pure_gip_months"])
    result["anomaly_score"] = (
        0.50 * gip_z.clip(lower=0)
        + 0.25 * paid_z.clip(lower=0)
        + 0.25 * duration_z.clip(lower=0)
    ).round(4)
    result["NPI"] = result["NPI"].astype(str)
    return result[columns]


def _robust_z(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").fillna(0.0)
    median = values.median()
    mad = (values - median).abs().median() * 1.4826
    if mad == 0:
        return pd.Series(0.0, index=series.index)
    return ((values - median) / mad).replace([np.inf, -np.inf], np.nan).fillna(0.0)


def load_hospice_metrics(
    claims: Optional[pd.DataFrame] = None,
    csv_path: Optional[PathLike] = None,
) -> pd.DataFrame:
    """Load hospice metrics from a claims frame or a CSV snapshot.

    ``csv_path`` may point at a previously written metrics CSV (``NPI`` column)
    or at a claims CSV in the public HHS schema.
    """
    cache_key = f"claims:{id(claims)}_path:{csv_path}"
    if cache_key in _CACHE:
        return _CACHE[cache_key]

    if claims is not None:
        metrics = compute_hospice_metrics(claims)
        _CACHE[cache_key] = metrics
        return metrics

    if csv_path is None:
        raise FileNotFoundError(
            "No hospice metrics source given. Pass a claims DataFrame or a CSV path."
        )

    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Hospice metrics source not found: {path}")

    raw = pd.read_csv(path, dtype=str)
    if "mean_pct_0659" in raw.columns and ("NPI" in raw.columns or "npi" in raw.columns):
        if "NPI" not in raw.columns:
            raw = raw.rename(columns={"npi": "NPI"})
        raw["NPI"] = raw["NPI"].astype(str)
        _CACHE[cache_key] = raw
        return raw

    metrics = compute_hospice_metrics(raw)
    _CACHE[cache_key] = metrics
    return metrics


def get_high_gip_providers(
    threshold: float = 75.0,
    claims: Optional[pd.DataFrame] = None,
    csv_path: Optional[PathLike] = None,
) -> pd.DataFrame:
    """Providers whose GIP share of hospice paid is at least ``threshold`` percent."""
    df = load_hospice_metrics(claims=claims, csv_path=csv_path)
    return df[pd.to_numeric(df["mean_pct_0659"], errors="coerce") >= threshold].copy()


def get_provider(
    npi: str,
    claims: Optional[pd.DataFrame] = None,
    csv_path: Optional[PathLike] = None,
) -> Optional[pd.Series]:
    """Single provider metrics row, or None."""
    df = load_hospice_metrics(claims=claims, csv_path=csv_path)
    match = df[df["NPI"].astype(str) == str(npi)]
    if match.empty:
        return None
    return match.iloc[0]


def gip_feature_table(claims: pd.DataFrame) -> pd.DataFrame:
    """GIP training features keyed by ``npi`` for the feature builder."""
    metrics = compute_hospice_metrics(claims)
    if metrics.empty:
        return pd.DataFrame(
            columns=["npi", "gip_ratio", "sustained_pure_gip_months", "gip_cap_breach_ratio"]
        )
    out = metrics.rename(columns={"NPI": "npi"})[
        ["npi", "gip_ratio", "sustained_pure_gip_months", "gip_cap_breach_ratio"]
    ].copy()
    out["npi"] = out["npi"].astype(str)
    return out
