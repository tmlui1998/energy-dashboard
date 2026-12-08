# WP3 — Long-term trajectories (Finland, 2027–2050)

## Run

Put `WP3_Trajectories.py` in the same project folder as WP1/WP2. WP3 is independent of the live WP1 updater: its five-year historical weather archive and structural inputs are not downloaded each hour.

```bash
python -m pip install numpy pandas
python WP3_Trajectories.py --weather-only   # optional; initial download only
python WP3_Trajectories.py --paths 100       # quick initial run
python WP3_Trajectories.py                  # 1,000 paths/scenario, seed 42
```

Weather uses the **five most recent complete calendar years (2021–2025)** as of December 2026, using ERA5 through Open-Meteo's historical endpoint. Four representative sites are sampled (Tampere, Vaasa, Oulu and a Bothnian Sea proxy). 20 compressed site/year files are cached in `wp3_weather_cache/`. Successful files are reused and not redownloaded, and interrupted initial downloads resume with absent files. Keep this folder between runs; if deploying to GitHub Actions, persist the folder using a cache or artifact keyed by the fixed year range and site configuration. The free Open-Meteo endpoint is intended for noncommercial use; review its terms before publishing or commercialising data. No credentials in the script.

If using only the standalone script, the initial dataset is downloaded on your computer; a live API connection is needed on that first run. If using the complete WP3 bundle, retain its included `wp3_weather_cache/` folder and skip the initial download. Subsequent runs with the complete cache require no internet. Since 2026 is incomplete, it is not sampled as a partial weather year. To deliberately change the weather window later, change `WEATHER_YEARS`; existing site/year cache files still work.

## Outputs (`wp3_output/`)

| File | Meaning |
|---|---|
| `wp3_annual_paths.csv.gz` | Each scenario, path and year: sector demand TWh, capacity GW, expected weather-year CFs, renewable energy availability, proxy hydro budget, link limits MW, storage GWh. 96,000 rows at default settings. |
| `wp3_monthly_fuel_paths.csv.gz` | 288 monthly rows per path, gas/coal/light fuel oil/biomass/nuclear fuel in EUR/MWh thermal, carbon in EUR/tCO2. Shared across the four structural scenarios using matching path IDs. |
| `wp3_weather_profiles.csv.gz` | Five historical hourly profile years, UTC; processed weather-derived availability fractions. |
| `wp3_annual_summary.csv` | P05/P50/P95 by scenario/year. |
| `wp3_fuel_summary.csv` | Monthly P05/P50/P95 commodity prices. |
| `wp3_plant_parameters.csv` | Engineering and forced outage parameters for WP4. |
| `wp3_dashboard.json` | Compact summary and citations for a static dashboard. |
| `wp3_sources_and_assumptions.json` | Complete source register, scenario anchors, estimated parameters and limitations. |

For WP4:

```python
from WP3_Trajectories import load_saved, hourly_inputs, plant_availability
import numpy as np
import pandas as pd
annual, fuels, weather = load_saved()
row = annual.query("scenario == 'stable_supply' and year == 2035 and path_id == 0").iloc[0]
hourly = hourly_inputs(row, weather)
# Monthly fuel prices for the selected path/year (join by month in WP4).
monthly = fuels.query("path_id == 0")[lambda d: d.month_utc.dt.year == int(row.year)]
# Optional illustrative single-unit availability simulation:
available = plant_availability('nuclear', len(hourly), np.random.default_rng(42))
print(hourly.head())
```

`hourly_inputs` preserves annual electrical demand exactly; MW × 1 h / 1e6 = TWh. Monthly fuel paths are linked by `path_id`. The separate weather archive and sampled weather-year IDs avoid materialising hundreds of millions of hourly rows. The estimated load profiles are preliminary; flexible charging/electrolysis/heating should become optimisation variables in WP4. Actual imports, exports, dispatch and wholesale price are **outputs of WP4**, not fabricated predictions from WP3. Hourly annual renewable availability can differ very slightly from the annual summary due to leap-day mapping.

## Model and source traceability

Every source ID below is defined with the full title and URL in `SOURCES` in the Python file and saved to the JSON. `EST` means an author assumption **not** an observed or calibrated value. All sources were researched in December 2026.

| Input | Source IDs | Status / caveat |
|---|---|---|
| 2025 baseline 85 TWh | S1 | Historical rounded datum; 2026 total of 87 TWh and sector split are EST. |
| 2026 wind ~10 GW, solar ~2 GW, storage 1.6 GW | S2 | Approximate summer-2026 reference; hydro 3.22 GW from S5, nuclear 4.4 GW from S3; remaining thermal capacity estimate. |
| 2030/2035 demand totals | S2 | Moderate/high anchors 106/110 and 123/162 TWh; Flexibly Forward 112/140 estimated. Sector mix interpolation estimated. |
| 2040 scenario demand and generation capacity | S3 tables 2–15 | Direct scenario values, rounded totals harmonised; hydro kept at existing 3.22 GW and small offshore retained in Stable Supply. |
| 2030/2035 capacity anchors | S2/S3 | Mixed source-informed estimates. S2 and S3 are separate studies, not a single scenario. Stable wind and Flex storage adjusted for internal consistency. Nuclear project dates/deviations are EST. |
| 2050 scenarios | S3 + EST | Author extrapolation; no claim that Fingrid published these 2050 figures. |
| Long-term fuel/carbon | S6 tables 7/8 | Published 2022-price-base anchors; 1.12 rebasing factor is EST, replace with actual HICP ratio (S23). Biomass is estimated separately (S10). |
| Starting commodity prices | S7/S9/S10 | Illustrative near-2026 estimates except carbon 82.75 EUR/t (Jun–Nov 2026 reference mean). No fitted historical price series; FX source S21, EUA history S22. |
| Stochastic trajectories | EST | Sector shocks, deployment multipliers, log-OU speeds/volatilities, jump parameters and correlations, carbon AR(1) parameters are explicit, not empirically fitted. |
| Weather | S11/S12 | ERA5 data downloaded once. Coordinates and equal weights EST. Hourly wind curve and solar parameters, mean fleet CF targets 34%/44%/11%, load shapes EST (S4 historical context). |
| Hydro | S3, S20 (future data) | 14 TWh reference; five-year precipitation-based energy-budget **proxy**, no actual reservoir/inflow data. Use PECD/NVE actual inflow and reservoir data in WP4. |
| Grid | S13–S16 | Reference link capacities and planned dates; proposed Aurora 2 capacity, EstLink 3 midpoint and date delays EST. Symmetric NTC approximation; not actual flow-based constraints. |
| Power plants | S17/S18 | IPCC default fossil combustion factors; efficiency, O&M and outage assumptions EST. Biomass zero factor only for eligible sustainable fuels under appropriate accounting, not physical emissions. |
| Coal ban | S19 | Apply Finnish coal restriction from May 2029 in WP4 (subject to exceptions); coal prices remain relevant to external markets. |
| Nordic expansion | S20 | Future zone-level inputs; current WP3 is Finland-only. |

## Limitations

The four structural scenarios are conditional, not equally likely forecasts. No scenario probabilities are assigned. P05/P50/P95 describe assumed stochastic uncertainty within a scenario, not empirically calibrated prediction intervals. Weather has only five years of analogues, so long-run extreme climate risk is not robust. The project is purposely simplified: no capacity-expansion optimisation, actual market dispatch, plant-specific CHP fuel allocations, or measured hydro inflow. These are WP4 tasks. Fuel and carbon assumptions can be recalibrated from monthly prices later (S7, S10, S21, S22). The script uses a provisional 2026 real EUR basis, and fuel price/efficiency inputs must be consistently converted to LHV before dispatch.
