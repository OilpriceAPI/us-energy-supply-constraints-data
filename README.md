# U.S. Energy Supply Constraints — Weekly Historical Index & EIA Source Series (v0.4)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24665044.svg)](https://doi.org/10.5281/zenodo.24665044)

Reproducible multi-year dataset and technical methodology (`v0.4`) for the [OilPriceAPI U.S. Energy Supply Constraints Index](https://www.oilpriceapi.com/energy-constraints) covering the United States (`us`) and Petroleum Administration for Defense Districts (`padd1`–`padd5`).

## Dataset Summary (`2026-11-29` Build)

| File | Format | Rows | Coverage | Description |
| --- | --- | ---: | --- | --- |
| [`data/eia_weekly_observations.parquet`](data/eia_weekly_observations.parquet) (`.csv`) | Parquet & CSV | `44,776` | `1982-08-20` – `2026-11-20` | Normalized weekly observations for all 26 official EIA WPSR & NGSR series |
| [`data/constraint_components_weekly.parquet`](data/constraint_components_weekly.parquet) (`.csv`) | Parquet & CSV | `44,776` | `1982-08-20` – `2026-11-20` | Component-level 5-year seasonal band stats, WoW deltas, and `v0.4` + `v0.3` pressures |
| [`data/constraint_index_weekly.parquet`](data/constraint_index_weekly.parquet) (`.csv`) | Parquet & CSV | `4,557` | `2012-01-06` – `2026-11-20` | Aligned weekly composite scores (`v0.4` and `v0.3`) and condition bands for US + PADD 1–5 |
| [`data/series_catalog.json`](data/series_catalog.json) | JSON | `26` series | — | Official EIA series IDs, routes, XLS URLs, date ranges, and raw XLS SHA-256 hashes |
| [`data/metadata.json`](data/metadata.json) | JSON | — | — | Build receipt, table stats, empirical highlights, and live production parity check (`0.0` max error) |
| [`METHODOLOGY.md`](METHODOLOGY.md) | Markdown | — | — | Full mathematical specification (`v0.4`), version lineage (`v0.2`→`v0.4`), and historical case studies |
| [`SHA256SUMS`](SHA256SUMS) | Text | — | — | SHA-256 integrity manifest for all files in `data/` |

## Quick Start

### Python (pandas / pyarrow)
```python
import pandas as pd

idx = pd.read_parquet("data/constraint_index_weekly.parquet")
us = idx[idx["region"] == "us"].tail(5)
print(us[["period", "score_v04", "condition_v04", "distillate_pressure_v04", "utilization_pressure_v04"]])
```

### DuckDB
```sql
SELECT region, period, score_v04, condition_v04, score_v03
FROM 'data/constraint_index_weekly.parquet'
WHERE period = (SELECT MAX(period) FROM 'data/constraint_index_weekly.parquet')
ORDER BY region;
```

### Reproduce from Official EIA Archives
```bash
uv run --with xlrd --with pandas --with pyarrow python scripts/build_dataset.py --refresh
uv run --with xlrd --with pandas --with pyarrow --with pytest pytest -q tests/test_scoring_parity.py
shasum -a 256 -c SHA256SUMS
```

## Live Weekly Updates & Companion Tools

This Zenodo archive provides immutable, citable historical snapshots. For live weekly constraint scores, source-timestamped energy prices, and AI-agent tooling:
- **Interactive Dashboard:** [oilpriceapi.com/energy-constraints](https://www.oilpriceapi.com/energy-constraints)
- **REST API:** `/v1/constraints/us`, `/v1/constraints/padd/{1..5}`, `/v1/constraints/monitors`
- **Python SDK:** [`oilpriceapi`](https://pypi.org/project/oilpriceapi/) (`pip install oilpriceapi`)
- **Hosted MCP Server:** `https://mcp.oilpriceapi.com/mcp`

## Data Provenance & Licensing

Underlying weekly observations are published by the **U.S. Energy Information Administration (EIA)**, a U.S. federal agency (public domain at the source under 17 U.S.C. § 105). **OilPriceAPI grants no rights in upstream agency data.** OilPriceAPI's methodology, schema, and documentation are licensed under **CC-BY-4.0**, and the reference build/test scripts are licensed under **MIT**. See [NOTICE.md](NOTICE.md) and [LICENSE](LICENSE).

## Citation & Feedback

Machine-readable citation metadata is provided in [`CITATION.cff`](CITATION.cff) and [`.zenodo.json`](.zenodo.json).

**Open to feedback:** This methodology (`v0.4`) and historical archive are actively maintained and open to peer critique, edge-case reports, and suggestions for future editions (`v0.5+`). Please open an issue or discussion — see [CONTRIBUTING.md](CONTRIBUTING.md).
