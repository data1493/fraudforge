"""Leak-safe feature engineering for General Medicaid and Hospice models.

Training features come from scored billing columns and derived ratios.
``enforcement_status`` is a label-source column (KI-001) and is excluded from
every training feature list. Labels come from public LEIE NPIs, an optional
labels table, or the synthetic sample. Working-file directories are not read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional, Union

import numpy as np
import pandas as pd

from detection.hospice_metrics import gip_feature_table

PathLike = Union[str, Path]

# KI-001: columns built from the same files as the labels. Report-only.
LABEL_SOURCE_DERIVED_FEATURES: frozenset[str] = frozenset({"enforcement_status"})

CORE_FEATURE_COLS = [
    "z_paid",
    "z_claims",
    "z_claims_per_bene",
    "z_paid_per_claim",
    "z_hcpcs_breadth",
    "z_spike",
    "z_code_concentration",
    "z_temporal",
    "temporal_score",
    "spike_count",
    "max_spike_ratio",
    "ramp_vanish_score",
    "total_paid",
    "total_claims",
    "total_benes",
    "claims_per_bene",
    "paid_per_claim",
    "n_hcpcs",
    "spike_ratio",
    "specialty_weight",
]

DERIVED_FEATURE_COLS = [
    "log_claims_per_bene",
    "paid_per_bene",
    "code_narrowness",
    "billing_intensity",
    "temporal_fraud_composite",
    "high_cost_per_claim_flag",
    "hospice_gip_pattern",
    "hh_density_pattern",
    "log_paid_per_bene",
    "hcpcs_concentration",
]

GIP_FEATURE_COLS = [
    "gip_ratio",
    "sustained_pure_gip_months",
    "gip_cap_breach_ratio",
    "gip_volume_fraud_signal",
    "hospice_density_boost",
    "hospice_claims_per_bene_boost",
    "sustained_pure_gip_sq",
    "gip_duration_fraud_signal",
]

GENERAL_FEATURE_COLS = CORE_FEATURE_COLS + DERIVED_FEATURE_COLS
HOSPICE_FEATURE_COLS = GENERAL_FEATURE_COLS + GIP_FEATURE_COLS

# Extra columns the v29 release boosters expect. Local trainers keep the
# 30-col general / 38-col hospice lists above and write those names to the sidecar.
V29_SPAN_FEATURE_COLS = [
    "n_months",
    "n_states",
    "log_total_paid",
    "paid_cv",
    "max_month_paid_ratio",
    "quarterly_growth",
    "max_quarterly_spike",
]
STATE_COLUMNS = (
    "state",
    "STATE",
    "provider_state",
    "billing_state",
    "BILLING_PROVIDER_STATE",
    "practice_state",
)


def buildable_feature_names() -> frozenset[str]:
    """Feature names this tree can materialize for scoring."""
    names = set(GENERAL_FEATURE_COLS) | set(HOSPICE_FEATURE_COLS) | set(GIP_FEATURE_COLS)
    names.update(V29_SPAN_FEATURE_COLS)
    names.discard("enforcement_status")
    return frozenset(names)

_SOURCE_WEIGHTS = {
    "leie": 1.00,
    "synthetic": 1.00,
    "labels": 1.00,
    "low_z_clean": 0.85,
    "verified_clean": 1.20,
}


def label_source_derived_feature_names() -> frozenset[str]:
    """Feature names populated from label-source files."""
    return LABEL_SOURCE_DERIVED_FEATURES


def assert_training_features_exclude_label_sources(feature_cols: Iterable[str]) -> None:
    """Refuse to train on any column built from label-source files.

    KI-001: ``enforcement_status`` is computed from the same files that
    become gold positives. It must stay out of FEATURE_COLS.
    """
    leaked = sorted(set(feature_cols) & label_source_derived_feature_names())
    if leaked:
        raise AssertionError(
            "Training features include columns derived from label source files "
            f"{leaked}. Those columns are report-only (KI-001). "
            "Remove them from FEATURE_COLS."
        )


assert_training_features_exclude_label_sources(GENERAL_FEATURE_COLS)
assert_training_features_exclude_label_sources(HOSPICE_FEATURE_COLS)
assert_training_features_exclude_label_sources(CORE_FEATURE_COLS)


def add_derived_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute derived signal features from base scanner columns."""
    out = df.copy()
    for col in (
        "paid_per_claim",
        "claims_per_bene",
        "total_paid",
        "total_benes",
        "total_claims",
        "n_hcpcs",
        "z_paid",
        "z_claims",
        "z_claims_per_bene",
        "z_paid_per_claim",
        "z_hcpcs_breadth",
        "spike_count",
        "max_spike_ratio",
        "ramp_vanish_score",
    ):
        if col not in out.columns:
            out[col] = 0.0
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)

    out["log_paid_per_claim"] = np.log1p(out["paid_per_claim"].clip(lower=0))
    out["log_claims_per_bene"] = np.log1p(out["claims_per_bene"].clip(lower=0))
    # Raw ratio: v29 boosters also carry a separate log_paid_per_bene column.
    out["paid_per_bene"] = (
        out["total_paid"] / out["total_benes"].clip(lower=1)
    ).clip(upper=1e8)
    out["log_total_paid"] = np.log1p(out["total_paid"].clip(lower=0))
    out["code_narrowness"] = 0.0
    out["billing_intensity"] = np.log1p(
        out["z_paid"].clip(lower=0) * out["z_claims_per_bene"].clip(lower=0)
    )
    out["temporal_fraud_composite"] = (
        out["spike_count"].clip(lower=0)
        * out["max_spike_ratio"].clip(lower=1)
        * (1.0 + out["ramp_vanish_score"].clip(lower=0))
    ).clip(upper=1e6)
    out["high_cost_per_claim_flag"] = (
        (out["z_paid_per_claim"] > 3.0)
        & (out["z_claims"] > 0.5)
        & (out["z_claims_per_bene"] > 0.0)
    ).astype(float)
    out["hospice_gip_pattern"] = (
        (out["z_paid_per_claim"] > 3.0) & (out["z_claims_per_bene"] > 10.0)
    ).astype(float)
    out["hh_density_pattern"] = (
        (out["z_claims_per_bene"] > 15.0) & (out["z_hcpcs_breadth"] < 0.0)
    ).astype(float)
    out["log_paid_per_bene"] = np.log1p(
        (out["total_paid"] / out["total_benes"].clip(lower=1)).clip(lower=0)
    )
    out["hcpcs_concentration"] = (
        np.log1p(out["n_hcpcs"]) / np.log1p(out["total_claims"].clip(lower=1))
    ).clip(0.0, 1.0)

    for col in ("gip_ratio", "sustained_pure_gip_months", "gip_cap_breach_ratio"):
        if col not in out.columns:
            out[col] = 0.0
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)

    gip = out["gip_ratio"].clip(lower=0.0, upper=1.0)
    out["gip_volume_fraud_signal"] = gip * out["z_paid"].clip(lower=0.0)
    out["hospice_density_boost"] = out["paid_per_bene"] * gip
    out["hospice_claims_per_bene_boost"] = out["z_claims_per_bene"].clip(lower=0.0) * gip
    out["sustained_pure_gip_sq"] = (
        (out["sustained_pure_gip_months"].clip(lower=0.0) ** 2).clip(upper=2000.0) / 100.0
    )
    out["gip_duration_fraud_signal"] = (
        out["sustained_pure_gip_months"].clip(lower=0.0)
        * out["gip_cap_breach_ratio"].clip(lower=0.0, upper=1.0)
    )
    if "n_months" in out.columns:
        out["n_months"] = pd.to_numeric(out["n_months"], errors="coerce").fillna(0.0)
    return out


def _quarter_key(month: object) -> str:
    text = str(month).strip()
    if len(text) >= 7 and text[4] == "-":
        try:
            month_num = int(text[5:7])
        except ValueError:
            return text
        if 1 <= month_num <= 12:
            quarter = (month_num - 1) // 3 + 1
            return f"{text[:4]}-Q{quarter}"
    return text


def add_claim_span_features(
    features: pd.DataFrame,
    claims: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Add month, state, and quarter span columns used by the v29 boosters."""
    out = features.copy()
    defaults = {
        "n_months": 0.0,
        "n_states": 1.0,
        "paid_cv": 0.0,
        "max_month_paid_ratio": 0.0,
        "quarterly_growth": 0.0,
        "max_quarterly_spike": 1.0,
    }
    if "n_months" in out.columns:
        out["n_months"] = pd.to_numeric(out["n_months"], errors="coerce").fillna(0.0)
    for col, default in defaults.items():
        if col not in out.columns:
            out[col] = default

    if claims is None or claims.empty or "npi" not in out.columns:
        return out

    from detection.fraud_scanner import normalize_claims

    try:
        view = normalize_claims(claims)
    except ValueError:
        view = claims.copy()
        if "npi" not in view.columns:
            return out
        view["npi"] = view["npi"].astype(str).str.strip()
        if "claim_month" not in view.columns:
            view["claim_month"] = "unknown"
        if "paid" not in view.columns:
            view["paid"] = 0.0
        view["paid"] = pd.to_numeric(view["paid"], errors="coerce").fillna(0.0)

    view["npi"] = view["npi"].astype(str)
    state_col = next((name for name in STATE_COLUMNS if name in view.columns), None)
    if state_col is None:
        for candidate in STATE_COLUMNS:
            if candidate in claims.columns:
                view[candidate] = claims[candidate].values
                state_col = candidate
                break

    monthly = (
        view.groupby(["npi", "claim_month"], as_index=False)["paid"]
        .sum()
        .sort_values(["npi", "claim_month"])
    )
    span_rows: list[dict] = []
    state_counts = (
        view.groupby("npi")[state_col].nunique()
        if state_col is not None
        else None
    )
    for npi, group in monthly.groupby("npi"):
        paid = pd.to_numeric(group["paid"], errors="coerce").fillna(0.0)
        total = float(paid.sum())
        mean = float(paid.mean()) if len(paid) else 0.0
        std = float(paid.std(ddof=0)) if len(paid) else 0.0
        paid_cv = (std / mean) if mean else 0.0
        max_ratio = (float(paid.max()) / total) if total else 0.0
        quarters = (
            group.assign(quarter=group["claim_month"].map(_quarter_key))
            .groupby("quarter")["paid"]
            .sum()
            .sort_index()
        )
        if len(quarters) >= 2:
            first = float(quarters.iloc[0])
            last = float(quarters.iloc[-1])
            quarterly_growth = (last - first) / max(abs(first), 1.0)
        else:
            quarterly_growth = 0.0
        if len(quarters):
            median_q = float(quarters.median())
            max_quarterly_spike = (
                float(quarters.max()) / median_q if median_q else 1.0
            )
        else:
            max_quarterly_spike = 1.0
        n_states = (
            float(state_counts.get(npi, 1.0))
            if state_counts is not None
            else 1.0
        )
        span_rows.append(
            {
                "npi": str(npi),
                "n_months": float(group["claim_month"].nunique()),
                "n_states": n_states if n_states else 1.0,
                "paid_cv": float(paid_cv),
                "max_month_paid_ratio": float(max_ratio),
                "quarterly_growth": float(quarterly_growth),
                "max_quarterly_spike": float(max_quarterly_spike),
            }
        )
    if not span_rows:
        return out
    span = pd.DataFrame(span_rows)
    out["npi"] = out["npi"].astype(str)
    merged = out.drop(
        columns=[col for col in defaults if col in out.columns],
        errors="ignore",
    ).merge(span, on="npi", how="left")
    for col, default in defaults.items():
        merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(default)
    return merged


def build_gip_features(claims: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """GIP features from claim rows. Empty when claims are absent."""
    empty = pd.DataFrame(
        columns=["npi", "gip_ratio", "sustained_pure_gip_months", "gip_cap_breach_ratio"]
    )
    if claims is None or claims.empty:
        return empty
    return gip_feature_table(claims)


def build_features(
    scored_df: pd.DataFrame,
    claims: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Build the ML feature matrix from scanner output.

    ``enforcement_status`` is never attached. Training lists exclude it.
    """
    if scored_df is None or scored_df.empty:
        raise ValueError("build_features needs a scored DataFrame from fraud_scanner")

    scored = scored_df.copy()
    scored["npi"] = scored["npi"].astype(str)

    z_cols = [
        "z_paid",
        "z_claims",
        "z_claims_per_bene",
        "z_paid_per_claim",
        "z_hcpcs_breadth",
        "z_spike",
        "z_code_concentration",
    ]
    temporal_cols = [
        "z_temporal",
        "temporal_score",
        "spike_count",
        "max_spike_ratio",
        "ramp_vanish_score",
    ]
    volume_cols = [
        "total_paid",
        "total_claims",
        "total_benes",
        "claims_per_bene",
        "paid_per_claim",
        "n_hcpcs",
        "n_months",
        "spike_ratio",
    ]
    cat_cols = ["specialty_weight"]
    all_feature_cols = z_cols + temporal_cols + volume_cols + cat_cols
    missing = [c for c in all_feature_cols if c not in scored.columns]
    metadata_cols = [c for c in ("npi", "source", "fraud_type", "pipeline_raw", "fraud_score") if c in scored.columns]
    available = [c for c in all_feature_cols if c in scored.columns]
    features = scored[metadata_cols + available].copy()
    for col in missing:
        features[col] = 0.0
    features = features.fillna(0.0)

    gip_df = build_gip_features(claims)
    if not gip_df.empty:
        features = features.merge(gip_df, on="npi", how="left")
    for col in ("gip_ratio", "sustained_pure_gip_months", "gip_cap_breach_ratio"):
        if col not in features.columns:
            features[col] = 0.0
        else:
            features[col] = features[col].fillna(0.0)

    features = add_derived_features(features)
    features = add_claim_span_features(features, claims=claims)
    return features


def load_leie_npis(path: PathLike) -> list[str]:
    """Read excluded NPIs from a public LEIE CSV. Does not download."""
    leie_path = Path(path)
    if not leie_path.exists():
        raise FileNotFoundError(f"LEIE file not found: {leie_path}")
    leie = pd.read_csv(leie_path, dtype=str)
    col = "NPI" if "NPI" in leie.columns else ("npi" if "npi" in leie.columns else None)
    if col is None:
        raise ValueError("LEIE CSV needs an NPI column")
    npis = (
        leie[col]
        .dropna()
        .astype(str)
        .str.strip()
        .pipe(lambda s: s[s.str.match(r"^\d{10}$") & (s != "0000000000")])
        .unique()
        .tolist()
    )
    return npis


def _sample_low_z_clean(
    scored_df: pd.DataFrame,
    exclude_npis: set[str],
    n: int,
    seed: int = 43,
    z_threshold: float = 0.0,
) -> pd.DataFrame:
    npi_str = scored_df["npi"].astype(str)
    if "pipeline_raw" in scored_df.columns:
        mask_low = scored_df["pipeline_raw"] <= z_threshold
    else:
        z_cols = [c for c in scored_df.columns if c.startswith("z_")]
        mask_low = (
            scored_df[z_cols].max(axis=1) <= z_threshold
            if z_cols
            else pd.Series(True, index=scored_df.index)
        )
    pool = scored_df[mask_low & ~npi_str.isin(exclude_npis)]
    actual_n = min(n, len(pool))
    if actual_n == 0:
        return pool.iloc[0:0]
    return pool.sample(n=actual_n, random_state=seed)


def build_labels(
    scored_df: pd.DataFrame,
    leie_path: Optional[PathLike] = None,
    labels_df: Optional[pd.DataFrame] = None,
    n_clean_negatives: int = 200,
) -> pd.DataFrame:
    """Build labels from public LEIE, an optional labels table, and low-z cleans.

    Returns columns ``npi``, ``label``, ``label_source``.
    """
    rows: list[dict] = []
    if labels_df is not None and not labels_df.empty:
        lab = labels_df.copy()
        lab["npi"] = lab["npi"].astype(str)
        if "label" not in lab.columns:
            raise ValueError("labels table needs a label column")
        if "label_source" not in lab.columns:
            lab["label_source"] = "labels"
        for rec in lab.itertuples(index=False):
            rows.append(
                {
                    "npi": str(rec.npi),
                    "label": float(rec.label),
                    "label_source": str(rec.label_source),
                }
            )

    if leie_path is not None:
        for npi in load_leie_npis(leie_path):
            rows.append({"npi": npi, "label": 1.0, "label_source": "leie"})

    df = pd.DataFrame(rows, columns=["npi", "label", "label_source"])
    if not df.empty:
        df = df.drop_duplicates(subset="npi", keep="first")

    if scored_df is not None and not scored_df.empty:
        labeled = set(df["npi"].astype(str)) if not df.empty else set()
        clean = _sample_low_z_clean(
            scored_df,
            exclude_npis=labeled,
            n=n_clean_negatives,
        )
        if not clean.empty:
            extra = pd.DataFrame(
                {
                    "npi": clean["npi"].astype(str),
                    "label": 0.0,
                    "label_source": "low_z_clean",
                }
            )
            df = pd.concat([df, extra], ignore_index=True) if not df.empty else extra

    if df.empty:
        return pd.DataFrame(columns=["npi", "label", "label_source"])
    return df.drop_duplicates(subset="npi", keep="first")


def feature_columns_for(model_kind: str) -> list[str]:
    kind = model_kind.strip().lower()
    if kind in {"hospice", "hospice-medicaid"}:
        cols = list(HOSPICE_FEATURE_COLS)
    elif kind in {"general", "general-medicaid", "medicaid"}:
        cols = list(GENERAL_FEATURE_COLS)
    else:
        raise ValueError(f"Unknown model kind {model_kind!r}. Use 'general' or 'hospice'.")
    assert_training_features_exclude_label_sources(cols)
    return cols


def build_training_set(
    scored_df: pd.DataFrame,
    claims: Optional[pd.DataFrame] = None,
    leie_path: Optional[PathLike] = None,
    labels_df: Optional[pd.DataFrame] = None,
    model_kind: str = "general",
    output_path: Optional[PathLike] = None,
    n_clean_negatives: int = 200,
) -> pd.DataFrame:
    """Join leak-safe features to labels and write an optional CSV."""
    features = build_features(scored_df, claims=claims)
    kind = model_kind.strip().lower()
    if kind.startswith("hospice") and "fraud_type" in features.columns:
        hospice = features[features["fraud_type"] == "hospice"]
        if not hospice.empty:
            features = hospice

    labels = build_labels(
        scored_df=features,
        leie_path=leie_path,
        labels_df=labels_df,
        n_clean_negatives=n_clean_negatives,
    )
    training = labels.merge(features, on="npi", how="inner")
    if training.empty:
        training = labels.merge(features, on="npi", how="left").fillna(0.0)

    training["label_binary"] = training["label"].apply(lambda x: 1 if float(x) >= 0.75 else 0)
    training["sample_weight"] = training["label_source"].map(_SOURCE_WEIGHTS).fillna(0.80)

    cols = feature_columns_for(model_kind)
    assert_training_features_exclude_label_sources(cols)
    if "enforcement_status" in training.columns:
        training = training.drop(columns=["enforcement_status"])

    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        training.to_csv(out, index=False)
    return training


def try_import_synthetic_sample():
    """Return detection.synthetic_sample when Lane 2 has added it."""
    try:
        from detection import synthetic_sample  # type: ignore
    except ImportError:
        return None
    return synthetic_sample


def _call_first(mod, names: tuple[str, ...]):
    for name in names:
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn()
        value = getattr(mod, name, None)
        if value is not None and not callable(value):
            return value
    return None


def load_synthetic_claims() -> pd.DataFrame:
    """Load claims from detection.synthetic_sample. Does not create that module."""
    mod = try_import_synthetic_sample()
    if mod is None:
        raise FileNotFoundError(
            "detection.synthetic_sample is not in this tree. "
            "Pass a public claims CSV, or add the synthetic sample module."
        )
    claims = _call_first(
        mod,
        ("load_claims", "load_synthetic_claims", "claims_frame", "build_claims", "CLAIMS"),
    )
    if claims is None:
        raise AttributeError(
            "detection.synthetic_sample must expose load_claims() or a CLAIMS table"
        )
    if isinstance(claims, (str, Path)):
        claims = pd.read_csv(claims, dtype=str)
    return claims if isinstance(claims, pd.DataFrame) else pd.DataFrame(claims)


def load_synthetic_labels() -> Optional[pd.DataFrame]:
    """Load labels from detection.synthetic_sample when the module provides them."""
    mod = try_import_synthetic_sample()
    if mod is None:
        return None
    labels = _call_first(
        mod,
        ("load_labels", "load_synthetic_labels", "labels_frame", "build_labels", "LABELS"),
    )
    if labels is None:
        return None
    if isinstance(labels, (str, Path)):
        labels = pd.read_csv(labels, dtype={"npi": str})
    frame = labels if isinstance(labels, pd.DataFrame) else pd.DataFrame(labels)
    if "npi" in frame.columns:
        frame["npi"] = frame["npi"].astype(str)
    return frame


def load_synthetic_nppes() -> Optional[pd.DataFrame]:
    """Load optional NPPES-like rows from the synthetic sample."""
    mod = try_import_synthetic_sample()
    if mod is None:
        return None
    nppes = _call_first(
        mod,
        ("load_nppes", "load_synthetic_nppes", "nppes_frame", "NPPES"),
    )
    if nppes is None:
        return None
    if isinstance(nppes, (str, Path)):
        nppes = pd.read_csv(nppes, dtype=str)
    frame = nppes if isinstance(nppes, pd.DataFrame) else pd.DataFrame(nppes)
    if "npi" not in frame.columns and "NPI" in frame.columns:
        frame = frame.rename(columns={"NPI": "npi"})
    if "npi" in frame.columns:
        frame["npi"] = frame["npi"].astype(str)
    return frame
