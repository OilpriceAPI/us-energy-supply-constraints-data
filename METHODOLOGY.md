# U.S. Energy Supply Constraints Index — Technical Methodology (v0.4)

**Version:** `v0.4` (effective `2026-11-19`; dataset snapshot built `2026-11-29`)  
**Publisher:** OilPriceAPI Research ([oilpriceapi.com/energy-constraints](https://www.oilpriceapi.com/energy-constraints))  
**License:** Methodology and documentation `CC-BY-4.0`; reference code `MIT`; underlying weekly observations are U.S. federal agency works published by the U.S. Energy Information Administration (public domain at the source under 17 U.S.C. § 105; see [NOTICE.md](NOTICE.md)).

---

## 1. Motivation and Design Goals

Physical petroleum and natural gas supply tightness cannot be read directly from raw inventory levels:

1. **Strong seasonality:** 120 million barrels of U.S. distillate in October has very different physical implications than 120 million barrels in April.
2. **Rank saturation:** Non-parametric rank/percentile scores (`0–100`) collapse extreme deficits — a stock reading `0.3%` below its five-year seasonal minimum receives the exact same maximum score (`100`) as a reading `20%` below that minimum.
3. **Directional ambiguity in refinery utilization:** Scoring refinery utilization two-sided penalizes *both* refinery outages (low runs) and refineries operating at peak output (high runs), even though high runs actively add refined-product supply.
4. **Policy vs. commercial stocks:** Strategic Petroleum Reserve (SPR) drawdowns reflect federal policy decisions rather than weekly commercial supply-demand friction; weighting SPR inside a weekly tightness score introduces a near-constant structural bias.
5. **Silent missing-value distortion:** Substituting zero pressure for missing or unaligned weekly series creates artificial drops in composite indices.

Methodology `v0.4` resolves all five issues using pure, deterministic functions over **26 official U.S. EIA weekly series**, reproducible from raw `eia.gov` archives with zero proprietary inputs.

---

## 2. Source Series (26 EIA-Authored Weekly Series)

All observations come directly from two U.S. Energy Information Administration (EIA) weekly statistical releases:

- **WPSR** — Weekly Petroleum Status Report (`petroleum/stoc/wstk`, `petroleum/pnp/wiup`)
- **NGSR** — Weekly Natural Gas Storage Report (`natural-gas/stor/wkly`)

Every series is EIA-authored (excluding third-party "Protected materials" hosted on `eia.gov`).

| Component | Units | Report | Regions Covered | EIA Series IDs |
| --- | --- | --- | --- | --- |
| **Distillate stocks** | `MBBL` | WPSR | US, PADD 1–5 | `WDISTUS1`, `WDISTP11`, `WDISTP21`, `WDISTP31`, `WDISTP41`, `WDISTP51` |
| **Total gasoline stocks** | `MBBL` | WPSR | US, PADD 1–5 | `WGTSTUS1`, `WGTSTP11`, `WGTSTP21`, `WGTSTP31`, `WGTSTP41`, `WGTSTP51` |
| **Commercial crude stocks (excl. SPR)** | `MBBL` | WPSR | US, PADD 1–5 | `WCESTUS1`, `WCESTP11`, `WCESTP21`, `WCESTP31`, `WCESTP41`, `WCESTP51` |
| **Refinery utilization** | `PERCENT` | WPSR | US, PADD 1–5 | `WPULEUS3`, `W_NA_YUP_R10_PER` … `W_NA_YUP_R50_PER` |
| **Lower-48 working gas in storage** | `BCF` | NGSR | US | `NW2_EPG0_SWO_R48_BCF` |
| **Strategic Petroleum Reserve (SPR)** | `MBBL` | WPSR | US *(weight = 0)* | `WCSSTUS1` |

Canonical EIA historical XLS download URLs and SHA-256 digests of the raw source files are recorded in [`data/series_catalog.json`](data/series_catalog.json).

---

## 3. Mathematical Specification (`v0.4`)

### 3.1 Five-Year Rolling Seasonal Reference Window

For an observation $x_t$ recorded for week-ending date $t$ (year $Y_t$, day-of-year $d_t \in [1, 366]$), the seasonal reference sample $S(t)$ collects all historical observations from the **five strictly preceding calendar years** within $\pm 2$ weeks of the same point in the calendar year:

$$
S(t) = \left\{ x_\tau \;\middle|\; Y_t - 5 \le Y_\tau \le Y_t - 1 \;\land\; \min\big(|d_\tau - d_t|,\; 365 - |d_\tau - d_t|\big) \le 17 \right\}
$$

- The $17$-day circular threshold ($2 \times 7 + 3$) accommodates Friday week-ending calendar drift and wraps smoothly across the December–January boundary.
- Excluding $Y_\tau = Y_t$ prevents current-year observations from entering their own reference baseline.
- A minimum sample size of $|S(t)| \ge 8$ (`MIN_SEASONAL_N = 8`) is required. If $|S(t)| < 8$, component pressure is `null` (unscored).

Let $m = \operatorname{median}(S(t))$, $b_{\min} = \min(S(t))$, and $b_{\max} = \max(S(t))$.

### 3.2 Half-Band Distance Pressure (`v0.4`)

Define asymmetric half-band spans around the seasonal median with a degenerate-side fallback:

$$
\sigma_{\text{low}} = \begin{cases} m - b_{\min} & \text{if } m - b_{\min} > 0 \\ \frac{b_{\max} - b_{\min}}{2} & \text{otherwise} \end{cases}, \qquad
\sigma_{\text{high}} = \begin{cases} b_{\max} - m & \text{if } b_{\max} - m > 0 \\ \frac{b_{\max} - b_{\min}}{2} & \text{otherwise} \end{cases}
$$

The signed distance below the seasonal median, measured in half-band widths, is:

$$
z(x_t) = \begin{cases}
\dfrac{m - x_t}{\sigma_{\text{low}}} & \text{if } x_t < m \text{ and } \sigma_{\text{low}} > 0 \\[8pt]
-\dfrac{x_t - m}{\sigma_{\text{high}}} & \text{if } x_t > m \text{ and } \sigma_{\text{high}} > 0 \\[8pt]
0 & \text{otherwise}
\end{cases}
$$

All six components in `v0.4` use `low_is_tight` orientation (lower stocks or lower refinery runs correspond to tighter physical supply). With band-edge anchor $B = 75$ (`BAND_EDGE_PRESSURE = 75`) and slope $B - 50 = 25$:

$$
P_{\text{v0.4}}(x_t) = \operatorname{round}_{0.1}\!\Big(\operatorname{clamp}_{[0, 100]}\big(50 + 25 \cdot z(x_t)\big)\Big)
$$

**Interpretation of key anchors:**
- **$x_t = m$ (seasonal median):** $P = 50.0$
- **$x_t = b_{\min}$ (5-year seasonal low):** $P = 75.0$ (inside the `tight` band)
- **$x_t = b_{\min} - \sigma_{\text{low}}$ (one full half-band below the 5-year low):** $P = 100.0$
- **$x_t = b_{\max}$ (5-year seasonal high):** $P = 25.0$ (`loose`)
- **$x_t = b_{\max} + \sigma_{\text{high}}$ (one full half-band above the 5-year high):** $P = 0.0$

Half-band scaling preserves sensitivity *beyond* the 5-year range: a reading `0.3%` below the 5-year low scores $\approx 75.8$, whereas a severe drawdown one full half-band below the 5-year low scores `100.0`.

### 3.3 Composite Regional Weights and Condition Bands

Regional composite scores $I_{r,t}$ are weighted sums of component pressures, published to one decimal place (JavaScript `Math.round(x * 10) / 10` half-up convention):

| Component | Base (`v0.2`) | National (`US`, `v0.3`/`v0.4`) | Regional (`PADD 1–5`) |
| --- | ---: | ---: | ---: |
| Distillate stocks | `0.30` | `0.3333` (`3/9`) | `0.3529` (`6/17`) |
| Refinery utilization | `0.25` | `0.2778` (`5/18`) | `0.2941` (`5/17`) |
| Gasoline stocks | `0.15` | `0.1667` (`3/18`) | `0.1765` (`3/17`) |
| Commercial crude stocks | `0.15` | `0.1667` (`3/18`) | `0.1765` (`3/17`) |
| Lower-48 natural gas storage | `0.05` | `0.0556` (`1/18`) | — |
| Strategic Petroleum Reserve (SPR) | `0.10` | `0.0000` *(structural buffer)* | — |
| **Sum** | **1.00** | **1.0000** | **1.0000** |

Condition bands are read directly from the rounded one-decimal score:

| Band | Score Range | Operational Interpretation |
| --- | --- | --- |
| `critical` | `85.0 – 100.0` | Severe multi-component supply deficit beyond 5-year seasonal bounds |
| `tight` | `70.0 – 84.9` | Broad or acute seasonal tightness across weighted physical indicators |
| `watch` | `60.0 – 69.9` | Elevated tightening pressure warranting monitoring |
| `normal` | `30.0 – 59.9` | Within typical 5-year seasonal operating bands |
| `loose` | `0.0 – 29.9` | Ample stocks and/or high seasonal operating buffers |

### 3.4 Missing-Data and Alignment Discipline

In both production serving (`oilpriceapi.com`) and this historical archive, a composite regional score is emitted **only when every required component for that region is present for the exact same EIA week-ending date $t$ and has $|S(t)| \ge 8$**. Missing inputs never default to zero pressure.

---

## 4. Methodology Version Lineage (`v0.2` → `v0.3` → `v0.4`)

| Version | Effective | Key Changes | Rationale |
| --- | --- | --- | --- |
| `v0.2` | 2026-08 | Integer score; SPR weighted at `0.10`; 4 bands (`loose`/`normal`/`tight`/`critical`); rank-based pressure; two-sided utilization | Initial baseline |
| `v0.3` | 2026-09 | SPR moved to `0.00` structural buffer (remaining 5 national weights renormalized by `0.9`); one-decimal precision; `watch` band (`60.0–69.9`) added | Prevented slow-moving SPR policy levels from pinning weekly tightness |
| **`v0.4`** | **2026-11-19** | **Half-band distance pressure** (`BAND_EDGE_PRESSURE = 75`) replaces rank pressure; **one-sided (`low_is_tight`) refinery utilization** replaces two-sided | Eliminated rank saturation beyond 5-year bounds and fixed high-utilization false positives |

Both `score_v04` and comparative `score_v03` are included in `data/constraint_index_weekly.*` so researchers can directly audit the methodological shift across the entire 2012–2026 record.

---

## 5. Empirical Validation and Historical Case Studies

Running [`scripts/build_dataset.py`](scripts/build_dataset.py) across all 26 official EIA weekly series (`44,776` observations, `1982-08-20` to `2026-11-20`) yields **`4,557` aligned regional composite weeks** (`US`: `777` weeks from `2012-01-06`; `PADD 1–5`: `756` weeks each from `2012-06-01`).

### 5.1 Live Production Parity (`2026-11-20`)

Every computed `v0.4` regional score and component pressure matches the live production endpoint (`https://www.oilpriceapi.com/api/energy-constraints/snapshot`) with **`0.0` absolute error** across all 6 regions:

| Region | EIA Week-Ending | Computed `v0.4` | Live Production `v0.4` | Abs. Error | Condition |
| --- | --- | ---: | ---: | ---: | --- |
| `us` | `2026-11-20` | `49.2` | `49.2` | `0.0` | `normal` |
| `padd1` | `2026-11-20` | `57.1` | `57.1` | `0.0` | `normal` |
| `padd2` | `2026-11-20` | `49.4` | `49.4` | `0.0` | `normal` |
| `padd3` | `2026-11-20` | `37.4` | `37.4` | `0.0` | `normal` |
| `padd4` | `2026-11-20` | `52.2` | `52.2` | `0.0` | `normal` |
| `padd5` | `2026-11-20` | `56.5` | `56.5` | `0.0` | `normal` |

### 5.2 Empirical Resolution of the `2026-11-13` Utilization Artifact (`v0.3` vs `v0.4`)

For the week ending **`2026-11-13`**, U.S. refinery utilization stood at **`95.7%`** — near seasonal highs, actively expanding refined product output:
- Under `v0.3` (two-sided rank scoring), utilization contributed maximum pressure, inflating the U.S. score to **`82.7` (`tight`)**.
- Under `v0.4` (one-sided half-band distance), utilization scored **`22.6` (loose)** and the U.S. composite stood at **`54.2` (`normal`)**.

### 5.3 Unsupervised Detection of Major Physical Supply Shocks (2012–2026)

Without any event-specific tuning, the top peaks of `score_v04` align directly with documented physical disruptions:

| Episode | Region | Peak Week | `score_v04` | Condition | Physical Context |
| --- | --- | --- | ---: | --- | --- |
| **PES Philadelphia Refinery Shutdown** | `padd1` | `2019-10-25` | **`86.7`** | `critical` | Post-fire closure of the East Coast's largest refinery |
| **Superstorm Sandy** | `padd1` | `2012-11-02` | **`82.1`** | `tight` | Northeast refinery & terminal flooding/outages |
| **2022 Distillate & Refined-Product Squeeze** | `us` | `2022-08-12` | **`76.9`** | `tight` | Multi-decade seasonal lows in U.S. distillate and gasoline inventories |
| **Hurricane Isaac** | `padd3` | `2012-09-07` | **`73.2`** | `tight` | Gulf Coast refinery & offshore production disruptions (`79.6%` utilization) |
| **Winter Storm Uri** | `padd3` | `2021-03-05` | **`62.4`** | `watch` | Gulf Coast utilization plunged `86.5% → 40.9%` (`100.0` utilization pressure for 3 consecutive weeks) from elevated pandemic stock buffers |

---

## 6. Limitations and Non-Claims

1. **Weekly publication cadence:** EIA weekly surveys reflect Friday week-ending stocks/runs published the following Wednesday (WPSR) or Thursday (NGSR) and are subject to subsequent EIA historical revisions. Because this archive rebuilds from current revised EIA historical XLS files, historical index values reflect revised EIA history rather than unrevised first-release vintages.
2. **Symptom, not root cause:** Low refinery utilization raises constraint pressure, but low runs alone do not distinguish planned turnarounds from unplanned outages or weak refining margins.
3. **No market-price prediction guarantee:** The index measures physical inventory and throughput tightness relative to five-year seasonal norms; it is not investment advice or a price forecast.
