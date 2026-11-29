# Data Provenance and Licensing Scope Notice

## Upstream Agency Data

All raw weekly observations packaged in `data/eia_weekly_observations.*` and used as inputs to `data/constraint_components_weekly.*` and `data/constraint_index_weekly.*` are **EIA-authored weekly statistical series** published directly by the U.S. Energy Information Administration (EIA) via its public `eia.gov/dnav/` historical archive (Weekly Petroleum Status Report and Weekly Natural Gas Storage Report).

- Works authored by the U.S. federal government are in the public domain in the United States at the source (17 U.S.C. § 105).
- **OilPriceAPI grants no rights, permissions, or licenses in upstream agency data.** That public-domain status comes from the U.S. Energy Information Administration as the originating agency, not from OilPriceAPI.
- This package deliberately excludes third-party "Protected materials" hosted on `eia.gov` (such as exchange/PRA spot price tables sourced from CME, Refinitiv, SNL Energy, or AAA). Every included series is a federal EIA-authored stock, storage, or refinery-utilization survey series listed in `data/series_catalog.json`.

## First-Party Authored Materials

The following materials are authored by OilPriceAPI and released under open licenses:

- **Methodology, documentation, schema, and derived index definitions** (`METHODOLOGY.md`, `README.md`, `CITATION.cff`, `.zenodo.json`, `data/series_catalog.json`, `data/metadata.json`): licensed under **Creative Commons Attribution 4.0 International (CC-BY-4.0)**.
- **Reference build scripts and verification tests** (`scripts/build_dataset.py`, `tests/test_scoring_parity.py`): licensed under the **MIT License**.

## Non-Affiliation and Verification

OilPriceAPI is an independent energy data infrastructure provider and is not affiliated with, endorsed by, or sponsored by the U.S. Energy Information Administration or the U.S. Department of Energy. Every downloaded upstream XLS file's URL and SHA-256 hash is recorded in `data/series_catalog.json` so any third party can independently re-fetch and reproduce every number in this archive.
