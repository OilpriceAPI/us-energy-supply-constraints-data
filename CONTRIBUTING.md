# Contributing & Feedback

We welcome methodological review, replication checks, and suggestions from energy economists, policy analysts, grid/market researchers, and developers.

## Open to Feedback

If you spot an edge case, want to propose a methodology refinement (`v0.5+`), or want additional federal public-agency series evaluated for future editions:

- **Methodological questions or critiques:** Open a [GitHub Issue](https://github.com/OilpriceAPI/us-energy-supply-constraints-data/issues/new) describing the series, time window, and empirical behavior you observed.
- **Replication or parity discrepancies:** Include the EIA week-ending date, region (`us` or `padd1`–`padd5`), and the output of `python scripts/build_dataset.py`.
- **Additional regional/global constraint series:** Note the originating agency and official public archive URL; we only include series whose upstream public-domain or open-data provenance is verified.

## Policy Guardrails

Per OilPriceAPI's data provenance policy (see [NOTICE.md](NOTICE.md)):
- Only verified public-agency authored series (e.g., U.S. EIA-authored surveys) are accepted into this archive.
- Do not submit commercial, exchange, or PRA price series or third-party "Protected materials" hosted on `.gov` pages.
- Run `pytest -q tests/test_scoring_parity.py` and `shasum -a 256 -c SHA256SUMS` before opening a pull request.
