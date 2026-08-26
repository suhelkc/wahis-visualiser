# -*- coding: utf-8 -*-
"""
wahis_data.py
=============
Bundled data loader and filter engine for the WAHIS Outbreak Visualiser.

Reads the gzip-compressed WAHIS dataset shipped inside the plugin's
data/ directory (wahis_bundled.csv.gz — 223,773 rows, 25 columns, ~6 MB).
The DataFrame is cached in memory on first use so subsequent filter queries
are fast without repeated disk I/O.

Security notes
--------------
* Data path is resolved relative to this file's directory only — no user
  input influences which file is opened.
* All filter values are used as equality predicates on a pandas Series,
  never interpolated into SQL or shell commands.
* Numeric coercion uses pd.to_numeric(errors="coerce") so malformed values
  become NaN rather than raising or injecting unexpected data.

Repository : https://github.com/suhelkc/wahis-visualiser
Author     : Suhel KC <suhel.kc@yahoo.com>
Licence    : MIT
"""

import gzip
import io
import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

log = logging.getLogger("WAHISPlugin")

# ---------------------------------------------------------------------------
# Paths — resolved once at import time; never derived from user input.
# ---------------------------------------------------------------------------
_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA_FILE  = os.path.join(_PLUGIN_DIR, "data", "wahis_bundled.csv.gz")

# ---------------------------------------------------------------------------
# Column groups
# ---------------------------------------------------------------------------
_NUM_COLS = [
    "susceptible", "cases", "dead",
    "killed_disposed", "slaughtered", "vaccinated",
]

_META_COLS = [
    "Longitude", "Latitude",
    "Outbreak_start_date", "Outbreak_end_date",
    "Epi_unit", "level1_name", "Location_name",
    "Report_id", "N_outbreaks_cluster",
    "disease_eng", "country", "region",
    "Terra_Aqua", "is_wild", "Is_cluster",
    "reason_for_notification", "reporting_level",
]

# Rename bundled CSV columns → QGIS layer attribute names
RENAME_MAP: Dict[str, str] = {
    "Longitude":               "longitude",
    "Latitude":                "latitude",
    "Outbreak_start_date":     "startDate",
    "Outbreak_end_date":       "endDate",
    "Epi_unit":                "epiUnitType",
    "level1_name":             "adminDivision",
    "Location_name":           "location",
    "Report_id":               "reportId",
    "N_outbreaks_cluster":     "clusterCount",
    "disease_eng":             "disease",
    "country":                 "country",
    "region":                  "region",
    "Terra_Aqua":              "terraAqua",
    "is_wild":                 "isWild",
    "Is_cluster":              "isCluster",
    "reason_for_notification": "notificationReason",
    "reporting_level":         "reportingLevel",
    "Species":                 "speciesCount",
    "dead":                    "deaths",
    "killed_disposed":         "killed",
    "Outbreak_id":             "outbreakId",
}

# Module-level DataFrame cache — populated on first call to _load_df()
_CACHE_DF: Optional[pd.DataFrame] = None


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _load_df() -> pd.DataFrame:
    """
    Load (and cache) the bundled gzip-compressed CSV.
    Raises FileNotFoundError if the data file is missing.
    """
    global _CACHE_DF
    if _CACHE_DF is not None:
        return _CACHE_DF

    if not os.path.isfile(_DATA_FILE):
        raise FileNotFoundError(
            f"Bundled data file not found:\n  {_DATA_FILE}\n\n"
            "The plugin installation appears incomplete. "
            "Please re-install from the official ZIP at:\n"
            "  https://github.com/suhelkc/wahis-visualiser/releases"
        )

    with gzip.open(_DATA_FILE, "rb") as gz:
        raw = gz.read()

    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8", low_memory=False)

    # Parse dates once — cheaper than repeated per-query parsing
    for col in ("Outbreak_start_date", "Outbreak_end_date"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    # Coerce numeric columns; malformed values → 0
    for col in _NUM_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Normalise boolean-stored-as-Python-bool columns to actual bool dtype
    for col in ("is_wild", "Is_cluster"):
        if col in df.columns:
            df[col] = df[col].astype(str).str.lower().map(
                {"true": True, "false": False, "1": True, "0": False}
            )

    _CACHE_DF = df
    log.info("WAHIS bundled dataset loaded: %d rows.", len(df))
    return df


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def flush_cache() -> None:
    """Discard the cached DataFrame so the next query reloads from disk."""
    global _CACHE_DF
    _CACHE_DF = None
    log.info("WAHIS data cache flushed.")


def get_bundled_data_info() -> Dict:
    """Return file-level stats without loading the full DataFrame."""
    exists  = os.path.isfile(_DATA_FILE)
    size_mb = round(os.path.getsize(_DATA_FILE) / 1_048_576, 1) if exists else 0.0
    return {"path": _DATA_FILE, "size_mb": size_mb, "exists": exists}


def load_metadata() -> Dict[str, List[str]]:
    """
    Return sorted unique values for every filter dropdown column.
    Result is derived from the cached DataFrame — fast after first load.
    """
    df = _load_df()
    columns = {
        "disease_eng":             "disease_eng",
        "country":                 "country",
        "region":                  "region",
        "Terra_Aqua":              "Terra_Aqua",
        "Epi_unit":                "Epi_unit",
        "reason_for_notification": "reason_for_notification",
        "reporting_level":         "reporting_level",
        "Species":                 "Species",
    }
    result: Dict[str, List[str]] = {}
    for key, col in columns.items():
        if col in df.columns:
            result[key] = sorted(
                str(v) for v in df[col].dropna().unique() if str(v).strip()
            )
    return result


def extract_outbreaks(
    *,
    disease:             Optional[str] = None,
    country:             Optional[str] = None,
    region:              Optional[str] = None,
    terra_aqua:          Optional[str] = None,
    epi_unit:            Optional[str] = None,
    is_wild:             Optional[bool] = None,   # True / False / None
    is_cluster:          Optional[bool] = None,   # True / False / None
    notification_reason: Optional[str] = None,
    reporting_level:     Optional[str] = None,
    species:             Optional[str] = None,
    date_from:           Optional[str] = None,    # "YYYY-MM-DD"
    date_to:             Optional[str] = None,    # "YYYY-MM-DD"
    progress_cb=None,
) -> Tuple[List[Dict], int]:
    """
    Filter the bundled dataset, aggregate by Outbreak_id, and return
    (list_of_outbreak_dicts, raw_row_count_before_aggregation).

    All filter parameters are optional; passing None means "no filter".
    Boolean filters (is_wild, is_cluster) accept True, False, or None.
    """

    def _prog(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    _prog(5, "Loading bundled dataset …")
    df = _load_df()           # returns cached copy — no disk I/O after first call
    raw_count = len(df)
    _prog(25, f"Dataset ready — {raw_count:,} rows. Applying filters …")

    # Work on a view; only copy when a filter actually reduces rows
    mask = pd.Series(True, index=df.index)

    def _eq(col: str, val: Optional[str]) -> None:
        nonlocal mask
        if val is not None and col in df.columns:
            mask &= df[col].astype(str) == str(val)

    _eq("disease_eng",              disease)
    _eq("country",                  country)
    _eq("region",                   region)
    _eq("Terra_Aqua",               terra_aqua)
    _eq("Epi_unit",                 epi_unit)
    _eq("reason_for_notification",  notification_reason)
    _eq("reporting_level",          reporting_level)
    _eq("Species",                  species)

    # Boolean filters — stored as actual bool after _load_df normalisation
    if is_wild is not None and "is_wild" in df.columns:
        mask &= df["is_wild"] == is_wild
    if is_cluster is not None and "Is_cluster" in df.columns:
        mask &= df["Is_cluster"] == is_cluster

    # Apply all masks at once (one copy)
    filtered = df.loc[mask]

    # Date range
    if date_from and "Outbreak_start_date" in filtered.columns:
        try:
            filtered = filtered[
                filtered["Outbreak_start_date"] >= pd.Timestamp(date_from)
            ]
        except Exception as exc:
            log.warning("date_from parse error: %s", exc)

    if date_to and "Outbreak_end_date" in filtered.columns:
        try:
            filtered = filtered[
                filtered["Outbreak_end_date"] <= pd.Timestamp(date_to)
            ]
        except Exception as exc:
            log.warning("date_to parse error: %s", exc)

    if filtered.empty:
        _prog(100, "No outbreaks match the current filters.")
        return [], raw_count

    _prog(55, f"{len(filtered):,} rows matched — aggregating by outbreak …")

    # Aggregate by Outbreak_id
    agg: Dict = {c: "first" for c in _META_COLS if c in filtered.columns}
    for c in _NUM_COLS:
        if c in filtered.columns:
            agg[c] = "sum"
    if "Species" in filtered.columns:
        agg["Species"] = "count"

    grouped = filtered.groupby("Outbreak_id", as_index=False).agg(agg)
    _prog(80, f"Aggregated → {len(grouped):,} unique outbreaks.")

    # Rename columns
    grouped.rename(columns=RENAME_MAP, inplace=True)
    if "Outbreak_id" in grouped.columns:
        grouped.rename(columns={"Outbreak_id": "outbreakId"}, inplace=True)

    # Serialise dates to strings; replace NaN / NaT with None
    for col in grouped.columns:
        if pd.api.types.is_datetime64_any_dtype(grouped[col]):
            grouped[col] = grouped[col].dt.strftime("%Y-%m-%d").where(
                grouped[col].notna(), other=None
            )
    grouped = grouped.where(pd.notna(grouped), other=None)

    _prog(95, "Building records …")
    return grouped.to_dict("records"), raw_count
