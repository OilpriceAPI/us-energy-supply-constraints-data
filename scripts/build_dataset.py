#!/usr/bin/env python3
"""
Build the U.S. Energy Supply Constraints historical dataset (Methodology v0.4).

Fetches the 26 official weekly U.S. Energy Information Administration (EIA)
series (Weekly Petroleum Status Report + Weekly Natural Gas Storage Report)
directly from public eia.gov historical XLS endpoints, computes the weekly
component pressures and composite constraint scores for US and PADD 1-5 under
both v0.4 (production) and v0.3 (comparative reference), validates exact parity
against the live OilPriceAPI snapshot, and emits Parquet, CSV, JSON metadata,
and SHA256SUMS suitable for Zenodo archival.

Source notice:
  Underlying weekly observations are published by the U.S. Energy Information
  Administration (EIA), a U.S. federal agency (public domain at the source
  under 17 U.S.C. 105). OilPriceAPI grants no rights in upstream agency data.
  This script, schema, and methodology are released under MIT / CC-BY-4.0.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import pathlib
import sys
import urllib.request
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
import xlrd

METHODOLOGY_VERSION = "v0.4"
METHODOLOGY_CHANGED_ON = "2026-11-19"
SEASONAL_YEARS = 5
SEASONAL_WINDOW_WEEKS = 2
MIN_SEASONAL_N = 8
BAND_EDGE_PRESSURE = 75.0
LIVE_SNAPSHOT_URL = "https://www.oilpriceapi.com/api/energy-constraints/snapshot"
USER_AGENT = "OilPriceAPI-EnergyConstraints-Archiver/0.4 (+https://www.oilpriceapi.com/energy-constraints)"

V02_WEIGHTS: Dict[str, float] = {
    "distillate": 0.30,
    "gasoline": 0.15,
    "crude": 0.15,
    "utilization": 0.25,
    "spr": 0.10,
    "gas_storage": 0.05,
}
UNSCORED_COMPONENTS = {"spr"}
SCORED_V02_TOTAL = sum(w for c, w in V02_WEIGHTS.items() if c not in UNSCORED_COMPONENTS)
WEIGHTS_V04: Dict[str, float] = {
    c: (0.0 if c in UNSCORED_COMPONENTS else w / SCORED_V02_TOTAL)
    for c, w in V02_WEIGHTS.items()
}

PADD_COMPONENTS = ("distillate", "gasoline", "crude", "utilization")
NATIONAL_COMPONENTS = ("distillate", "gasoline", "crude", "utilization", "spr", "gas_storage")

DIRECTION_V04: Dict[str, str] = {
    "distillate": "low_is_tight",
    "gasoline": "low_is_tight",
    "crude": "low_is_tight",
    "utilization": "low_is_tight",
    "spr": "low_is_tight",
    "gas_storage": "low_is_tight",
}
DIRECTION_V03: Dict[str, str] = {
    **DIRECTION_V04,
    "utilization": "two_sided",
}


@dataclass(frozen=True)
class SeriesSpec:
    series_id: str
    dataset: str  # "pet" or "ng"
    route: str
    region: str
    component: str
    label: str
    units: str
    report: str  # "wpsr" or "ngsr"

    @property
    def xls_url(self) -> str:
        return f"https://www.eia.gov/dnav/{self.dataset}/hist_xls/{self.series_id}w.xls"


SERIES: Tuple[SeriesSpec, ...] = (
    # Commercial crude stocks (excluding SPR), thousand barrels
    SeriesSpec("WCESTUS1", "pet", "petroleum/stoc/wstk", "us", "crude", "U.S. commercial crude stocks", "MBBL", "wpsr"),
    SeriesSpec("WCESTP11", "pet", "petroleum/stoc/wstk", "padd1", "crude", "PADD 1 crude stocks", "MBBL", "wpsr"),
    SeriesSpec("WCESTP21", "pet", "petroleum/stoc/wstk", "padd2", "crude", "PADD 2 crude stocks", "MBBL", "wpsr"),
    SeriesSpec("WCESTP31", "pet", "petroleum/stoc/wstk", "padd3", "crude", "PADD 3 crude stocks", "MBBL", "wpsr"),
    SeriesSpec("WCESTP41", "pet", "petroleum/stoc/wstk", "padd4", "crude", "PADD 4 crude stocks", "MBBL", "wpsr"),
    SeriesSpec("WCESTP51", "pet", "petroleum/stoc/wstk", "padd5", "crude", "PADD 5 crude stocks", "MBBL", "wpsr"),
    # Total motor gasoline stocks, thousand barrels
    SeriesSpec("WGTSTUS1", "pet", "petroleum/stoc/wstk", "us", "gasoline", "U.S. total gasoline stocks", "MBBL", "wpsr"),
    SeriesSpec("WGTSTP11", "pet", "petroleum/stoc/wstk", "padd1", "gasoline", "PADD 1 gasoline stocks", "MBBL", "wpsr"),
    SeriesSpec("WGTSTP21", "pet", "petroleum/stoc/wstk", "padd2", "gasoline", "PADD 2 gasoline stocks", "MBBL", "wpsr"),
    SeriesSpec("WGTSTP31", "pet", "petroleum/stoc/wstk", "padd3", "gasoline", "PADD 3 gasoline stocks", "MBBL", "wpsr"),
    SeriesSpec("WGTSTP41", "pet", "petroleum/stoc/wstk", "padd4", "gasoline", "PADD 4 gasoline stocks", "MBBL", "wpsr"),
    SeriesSpec("WGTSTP51", "pet", "petroleum/stoc/wstk", "padd5", "gasoline", "PADD 5 gasoline stocks", "MBBL", "wpsr"),
    # Distillate fuel oil stocks, thousand barrels
    SeriesSpec("WDISTUS1", "pet", "petroleum/stoc/wstk", "us", "distillate", "U.S. distillate stocks", "MBBL", "wpsr"),
    SeriesSpec("WDISTP11", "pet", "petroleum/stoc/wstk", "padd1", "distillate", "PADD 1 distillate stocks", "MBBL", "wpsr"),
    SeriesSpec("WDISTP21", "pet", "petroleum/stoc/wstk", "padd2", "distillate", "PADD 2 distillate stocks", "MBBL", "wpsr"),
    SeriesSpec("WDISTP31", "pet", "petroleum/stoc/wstk", "padd3", "distillate", "PADD 3 distillate stocks", "MBBL", "wpsr"),
    SeriesSpec("WDISTP41", "pet", "petroleum/stoc/wstk", "padd4", "distillate", "PADD 4 distillate stocks", "MBBL", "wpsr"),
    SeriesSpec("WDISTP51", "pet", "petroleum/stoc/wstk", "padd5", "distillate", "PADD 5 distillate stocks", "MBBL", "wpsr"),
    # Strategic Petroleum Reserve (national only, structural buffer, weight 0)
    SeriesSpec("WCSSTUS1", "pet", "petroleum/stoc/wstk", "us", "spr", "Strategic Petroleum Reserve", "MBBL", "wpsr"),
    # Refinery utilization, percent of operable capacity
    SeriesSpec("WPULEUS3", "pet", "petroleum/pnp/wiup", "us", "utilization", "U.S. refinery utilization", "PERCENT", "wpsr"),
    SeriesSpec("W_NA_YUP_R10_PER", "pet", "petroleum/pnp/wiup", "padd1", "utilization", "PADD 1 refinery utilization", "PERCENT", "wpsr"),
    SeriesSpec("W_NA_YUP_R20_PER", "pet", "petroleum/pnp/wiup", "padd2", "utilization", "PADD 2 refinery utilization", "PERCENT", "wpsr"),
    SeriesSpec("W_NA_YUP_R30_PER", "pet", "petroleum/pnp/wiup", "padd3", "utilization", "PADD 3 refinery utilization", "PERCENT", "wpsr"),
    SeriesSpec("W_NA_YUP_R40_PER", "pet", "petroleum/pnp/wiup", "padd4", "utilization", "PADD 4 refinery utilization", "PERCENT", "wpsr"),
    SeriesSpec("W_NA_YUP_R50_PER", "pet", "petroleum/pnp/wiup", "padd5", "utilization", "PADD 5 refinery utilization", "PERCENT", "wpsr"),
    # Lower-48 working gas in underground storage, Bcf
    SeriesSpec("NW2_EPG0_SWO_R48_BCF", "ng", "natural-gas/stor/wkly", "us", "gas_storage", "Lower-48 working gas in storage", "BCF", "ngsr"),
)


def js_round(value: float) -> int:
    """Match JavaScript Math.round() (round half toward +infinity)."""
    return int(math.floor(value + 0.5))


def round_one_decimal(value: float) -> float:
    """Match score.ts: Math.round(value * 10) / 10."""
    return js_round(value * 10.0) / 10.0


def condition_for(score: float) -> str:
    if score >= 85.0:
        return "critical"
    if score >= 70.0:
        return "tight"
    if score >= 60.0:
        return "watch"
    if score >= 30.0:
        return "normal"
    return "loose"


def day_of_year(iso_date: str) -> int:
    d = dt.date.fromisoformat(iso_date)
    return (d - dt.date(d.year, 1, 1)).days + 1


def doy_distance(a: int, b: int) -> int:
    diff = abs(a - b)
    return min(diff, 365 - diff)


def seasonal_window(
    observations: Sequence[Tuple[str, float]],
    target_period: str,
    years: int = SEASONAL_YEARS,
    window_weeks: int = SEASONAL_WINDOW_WEEKS,
) -> List[float]:
    """Observations from prior `years` within ±window_weeks of target_period's day-of-year."""
    target_year = int(target_period[:4])
    target_doy = day_of_year(target_period)
    max_days = window_weeks * 7 + 3
    out: List[float] = []
    for period, val in observations:
        y = int(period[:4])
        if y >= target_year or y < target_year - years:
            continue
        if doy_distance(day_of_year(period), target_doy) <= max_days:
            out.append(val)
    return out


def percentile_rank(value: float, sample: Sequence[float]) -> float:
    if not sample:
        return 50.0
    below = sum(1 for v in sample if v < value)
    equal = sum(1 for v in sample if v == value)
    return ((below + equal / 2.0) / len(sample)) * 100.0


def median(values: Sequence[float]) -> float:
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2 == 1:
        return float(s[mid])
    return (s[mid - 1] + s[mid]) / 2.0


def pressure_from_band(value: float, band_min: float, band_max: float, band_median: float, direction: str) -> float:
    """Methodology v0.4 half-band distance pressure (matches score.ts pressureFromBand)."""
    low_span = band_median - band_min
    high_span = band_max - band_median
    fallback = (band_max - band_min) / 2.0

    def span(side: float) -> float:
        return side if side > 0 else fallback

    below = 0.0
    if value < band_median:
        s = span(low_span)
        below = (band_median - value) / s if s > 0 else 0.0
    elif value > band_median:
        s = span(high_span)
        below = -(value - band_median) / s if s > 0 else 0.0

    slope = BAND_EDGE_PRESSURE - 50.0
    if direction == "two_sided":
        raw = abs(below) * BAND_EDGE_PRESSURE
    else:
        raw = 50.0 + slope * (below if direction == "low_is_tight" else -below)
    clamped = max(0.0, min(100.0, raw))
    return round_one_decimal(clamped)


def pressure_from_percentile(percentile: float, direction: str) -> float:
    """Methodology v0.3 rank-based pressure (retained for historical comparison)."""
    p = max(0.0, min(100.0, percentile))
    if direction == "two_sided":
        return abs(p - 50.0) * 2.0
    return 100.0 - p if direction == "low_is_tight" else p


def region_weight(region: str, component: str) -> float:
    expected = NATIONAL_COMPONENTS if region == "us" else PADD_COMPONENTS
    total = sum(WEIGHTS_V04[c] for c in expected)
    return WEIGHTS_V04[component] / total


def download_xls(spec: SeriesSpec, cache_dir: pathlib.Path, refresh: bool = False) -> pathlib.Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{spec.series_id}w.xls"
    if target.exists() and not refresh:
        return target
    req = urllib.request.Request(spec.xls_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    target.write_bytes(data)
    return target


def parse_eia_xls(path: pathlib.Path) -> List[Tuple[str, float]]:
    """Parse EIA dnav weekly XLS ('Data 1' sheet) into sorted (YYYY-MM-DD, float) tuples."""
    wb = xlrd.open_workbook(str(path))
    sheet = wb.sheet_by_name("Data 1")
    rows: Dict[str, float] = {}
    for r in range(sheet.nrows):
        c0 = sheet.cell(r, 0)
        c1 = sheet.cell(r, 1)
        if c0.ctype != xlrd.XL_CELL_DATE or c1.ctype != xlrd.XL_CELL_NUMBER:
            continue
        val = float(c1.value)
        if not math.isfinite(val):
            continue
        date_tuple = xlrd.xldate_as_tuple(c0.value, wb.datemode)
        iso = dt.date(date_tuple[0], date_tuple[1], date_tuple[2]).isoformat()
        rows[iso] = val
    return sorted(rows.items(), key=lambda x: x[0])


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_tables(
    series_obs: Dict[Tuple[str, str], List[Tuple[str, float]]],
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    raw_records: List[Dict[str, object]] = []
    comp_records: List[Dict[str, object]] = []

    spec_by_key = {(s.region, s.component): s for s in SERIES}

    for spec in SERIES:
        obs = series_obs[(spec.region, spec.component)]
        obs_by_period = dict(obs)
        for idx, (period, value) in enumerate(obs):
            raw_records.append(
                {
                    "period": period,
                    "region": spec.region,
                    "component": spec.component,
                    "series_id": spec.series_id,
                    "value": value,
                    "units": spec.units,
                    "report": spec.report,
                    "eia_route": spec.route,
                }
            )
            # Strict 7-day prior week match (mirrors score.ts)
            prev_date = (dt.date.fromisoformat(period) - dt.timedelta(days=7)).isoformat()
            prev_val = obs_by_period.get(prev_date)
            wow_change = (value - prev_val) if prev_val is not None else None
            wow_change_pct = ((value - prev_val) / prev_val * 100.0) if (prev_val not in (None, 0.0)) else None

            # Only historical observations strictly prior to target year enter seasonal_window
            sample = seasonal_window(obs[:idx], period)
            if len(sample) >= MIN_SEASONAL_N:
                b_min = min(sample)
                b_max = max(sample)
                b_med = median(sample)
                pct = percentile_rank(value, sample)
                p_v04 = pressure_from_band(value, b_min, b_max, b_med, DIRECTION_V04[spec.component])
                p_v03 = round_one_decimal(pressure_from_percentile(pct, DIRECTION_V03[spec.component]))
                w = region_weight(spec.region, spec.component)
                contrib_v04 = w * p_v04
                contrib_v03 = w * p_v03
            else:
                b_min = b_max = b_med = pct = p_v04 = p_v03 = contrib_v04 = contrib_v03 = None
                w = region_weight(spec.region, spec.component)

            comp_records.append(
                {
                    "period": period,
                    "region": spec.region,
                    "component": spec.component,
                    "series_id": spec.series_id,
                    "value": value,
                    "units": spec.units,
                    "week_change": wow_change,
                    "week_change_pct": wow_change_pct,
                    "seasonal_n": len(sample),
                    "seasonal_min": b_min,
                    "seasonal_median": b_med,
                    "seasonal_max": b_max,
                    "seasonal_percentile": pct,
                    "weight": w,
                    "pressure_v04": p_v04,
                    "index_contribution_v04": contrib_v04,
                    "pressure_v03": p_v03,
                    "index_contribution_v03": contrib_v03,
                }
            )

    raw_df = pd.DataFrame(raw_records).sort_values(["period", "region", "component"]).reset_index(drop=True)
    comp_df = pd.DataFrame(comp_records).sort_values(["period", "region", "component"]).reset_index(drop=True)

    # Composite weekly index across all aligned weeks where every required component has a valid pressure
    index_records: List[Dict[str, object]] = []
    for (period, region), grp in comp_df.groupby(["period", "region"], sort=True):
        expected = NATIONAL_COMPONENTS if region == "us" else PADD_COMPONENTS
        by_c = {row["component"]: row for _, row in grp.iterrows()}
        if not all(c in by_c and pd.notna(by_c[c]["pressure_v04"]) for c in expected):
            continue
        score_v04 = round_one_decimal(sum(float(by_c[c]["index_contribution_v04"]) for c in expected))
        score_v03 = round_one_decimal(sum(float(by_c[c]["index_contribution_v03"]) for c in expected))
        rec: Dict[str, object] = {
            "period": period,
            "region": region,
            "methodology": METHODOLOGY_VERSION,
            "score_v04": score_v04,
            "condition_v04": condition_for(score_v04),
            "score_v03": score_v03,
            "condition_v03": condition_for(score_v03),
            "score_delta_v04_minus_v03": round(score_v04 - score_v03, 1),
        }
        for c in NATIONAL_COMPONENTS:
            if c in by_c:
                rec[f"{c}_value"] = float(by_c[c]["value"])
                rec[f"{c}_pressure_v04"] = float(by_c[c]["pressure_v04"])
            else:
                rec[f"{c}_value"] = None
                rec[f"{c}_pressure_v04"] = None
        index_records.append(rec)

    index_df = pd.DataFrame(index_records).sort_values(["period", "region"]).reset_index(drop=True)
    return raw_df, comp_df, index_df


def verify_live_parity(index_df: pd.DataFrame, comp_df: pd.DataFrame) -> Dict[str, object]:
    """Compare latest computed v0.4 scores & component pressures against live production snapshot."""
    req = urllib.request.Request(LIVE_SNAPSHOT_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        snap = json.loads(resp.read().decode("utf-8"))

    checks = []
    mismatches = []
    for region_id in ("us", "padd1", "padd2", "padd3", "padd4", "padd5"):
        live_region = snap["regions"][region_id]
        period = live_region["data_as_of"]
        live_score = live_region["score"]
        live_cond = live_region["condition"]

        row_match = index_df[(index_df["region"] == region_id) & (index_df["period"] == period)]
        if row_match.empty:
            mismatches.append(f"{region_id}@{period}: missing in computed index_df")
            continue
        calc_score = float(row_match.iloc[0]["score_v04"])
        calc_cond = str(row_match.iloc[0]["condition_v04"])
        delta = round(abs(calc_score - live_score), 4)
        checks.append(
            {
                "region": region_id,
                "period": period,
                "live_score": live_score,
                "computed_score": calc_score,
                "abs_diff": delta,
                "live_condition": live_cond,
                "computed_condition": calc_cond,
            }
        )
        if delta > 0.1 or calc_cond != live_cond:
            mismatches.append(
                f"{region_id}@{period}: live={live_score} ({live_cond}) vs computed={calc_score} ({calc_cond})"
            )

        # Component-level pressure check
        for comp_name, live_comp in live_region["components"].items():
            c_match = comp_df[
                (comp_df["region"] == region_id)
                & (comp_df["component"] == comp_name)
                & (comp_df["period"] == period)
            ]
            if c_match.empty:
                mismatches.append(f"{region_id}.{comp_name}@{period}: missing")
                continue
            calc_p = float(c_match.iloc[0]["pressure_v04"])
            live_p = float(live_comp["pressure"])
            if abs(calc_p - live_p) > 0.15:
                mismatches.append(f"{region_id}.{comp_name}@{period}: live pressure={live_p} vs computed={calc_p}")

    return {
        "live_snapshot_url": LIVE_SNAPSHOT_URL,
        "live_generated_at": snap.get("generated_at"),
        "live_methodology": snap.get("methodology"),
        "checked_regions": checks,
        "mismatches": mismatches,
        "parity_passed": len(mismatches) == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build U.S. Energy Supply Constraints Zenodo dataset.")
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    parser.add_argument("--refresh", action="store_true", help="Re-download raw EIA XLS files even if cached.")
    parser.add_argument("--skip-live-parity", action="store_true", help="Skip live production snapshot comparison.")
    args = parser.parse_args()

    root = args.root
    cache_dir = root / ".cache" / "eia_xls"
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    series_obs: Dict[Tuple[str, str], List[Tuple[str, float]]] = {}
    source_manifest = []
    for spec in SERIES:
        xls_path = download_xls(spec, cache_dir, refresh=args.refresh)
        obs = parse_eia_xls(xls_path)
        series_obs[(spec.region, spec.component)] = obs
        source_manifest.append(
            {
                "series_id": spec.series_id,
                "region": spec.region,
                "component": spec.component,
                "label": spec.label,
                "units": spec.units,
                "report": spec.report,
                "eia_route": spec.route,
                "source_url": spec.xls_url,
                "observations": len(obs),
                "first_period": obs[0][0] if obs else None,
                "last_period": obs[-1][0] if obs else None,
                "raw_xls_sha256": sha256_file(xls_path),
            }
        )

    raw_df, comp_df, index_df = compute_tables(series_obs)

    artifacts = [
        ("eia_weekly_observations", raw_df),
        ("constraint_components_weekly", comp_df),
        ("constraint_index_weekly", index_df),
    ]
    artifact_files: List[pathlib.Path] = []
    artifact_stats = {}
    for stem, df in artifacts:
        pq_path = data_dir / f"{stem}.parquet"
        csv_path = data_dir / f"{stem}.csv"
        df.to_parquet(pq_path, index=False, compression="snappy")
        df.to_csv(csv_path, index=False, quoting=csv.QUOTE_MINIMAL)
        artifact_files.extend([pq_path, csv_path])
        artifact_stats[stem] = {
            "rows": int(len(df)),
            "first_period": str(df["period"].min()),
            "last_period": str(df["period"].max()),
            "parquet_bytes": pq_path.stat().st_size,
            "csv_bytes": csv_path.stat().st_size,
        }

    catalog_path = data_dir / "series_catalog.json"
    catalog_path.write_text(json.dumps({"methodology": METHODOLOGY_VERSION, "series": source_manifest}, indent=2) + "\n")
    artifact_files.append(catalog_path)

    parity = None if args.skip_live_parity else verify_live_parity(index_df, comp_df)

    # Empirical highlights for README / METHODOLOGY verification
    us_idx = index_df[index_df["region"] == "us"]
    top_us = us_idx.nlargest(5, "score_v04")[["period", "score_v04", "condition_v04", "score_v03"]].to_dict(orient="records")
    padd1_idx = index_df[index_df["region"] == "padd1"]
    top_padd1 = padd1_idx.nlargest(3, "score_v04")[["period", "score_v04", "condition_v04"]].to_dict(orient="records")

    metadata = {
        "dataset": "U.S. Energy Supply Constraints — Weekly Historical Index & EIA Source Series",
        "methodology_version": METHODOLOGY_VERSION,
        "methodology_changed_on": METHODOLOGY_CHANGED_ON,
        "built_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_agency": "U.S. Energy Information Administration (EIA)",
        "source_rights_notice": (
            "Underlying weekly observations are published by the U.S. Energy Information Administration (EIA), "
            "a U.S. federal agency (public domain at the source under 17 U.S.C. 105). OilPriceAPI grants no rights "
            "in upstream agency data. OilPriceAPI's methodology, derived index schema, documentation, and reference "
            "code are released under CC-BY-4.0 and MIT."
        ),
        "tables": artifact_stats,
        "empirical_highlights": {
            "us_peak_v04_weeks": top_us,
            "padd1_peak_v04_weeks": top_padd1,
        },
        "live_parity_check": parity,
    }
    meta_path = data_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2) + "\n")
    artifact_files.append(meta_path)

    # Write SHA256SUMS for every file in data/
    sums_lines = []
    for p in sorted(artifact_files, key=lambda x: x.relative_to(root).as_posix()):
        rel = p.relative_to(root).as_posix()
        sums_lines.append(f"{sha256_file(p)}  {rel}")
    (root / "SHA256SUMS").write_text("\n".join(sums_lines) + "\n")

    print(json.dumps(metadata, indent=2))
    if parity and not parity["parity_passed"]:
        print("LIVE PARITY FAILED:", parity["mismatches"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
