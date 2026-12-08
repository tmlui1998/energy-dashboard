# Nordic Energy Intelligence
Independent portfolio project, Finland first. No affiliation with AFRY.

## Deploy on GitHub (one-time)
1. Create a new GitHub repository named `nordic-energy-dashboard`, public for free GitHub Pages on a personal free plan. Use `main` as the default branch.
2. Extract this ZIP and upload **the contents** of the `nordic_dashboard` folder, including the hidden `.github` folder. Git or GitHub Desktop is preferable. The ZIP is not meant to be uploaded as one file.
3. In repository Settings → Secrets and variables → Actions → New repository secret, create `FINGRID_API_KEY` with your own newly rotated key. Never paste the value into code, git, or the website.
4. In repository Settings → Pages, select GitHub Actions as the publishing source.
5. The public price-data switch is OFF by default. Sähkötin permits non-commercial API access but identifies Nord Pool as the price-data owner; confirm redistribution and caching rights before enabling this in a public repo. Once confirmed, go to Settings → Secrets and variables → Actions → Variables, create `ENABLE_PRICE_DATA` with value `true`. This authorizes both public observed price display and price-derived forecasts, and caches historical spot data as repository-readable state. Never enable it for restricted data. If a separate private data pipeline is required, use a private backend and publish only permitted results.
6. Actions → Update and publish dashboard → Run workflow (main). Wait for the run and deployment to succeed; the Pages URL appears under Settings → Pages. Typical URL is `https://YOUR-USERNAME.github.io/nordic-energy-dashboard/`.
7. The workflow schedules at minute 17 each hour (UTC). Execution may be delayed or dropped by GitHub; the page refreshes its JSON every five minutes and displays source timestamps. Public scheduled workflows can be disabled after 60 days without repo activity. Check Actions periodically.
8. The WP3 baseline is already generated from 1,000 trajectories per scenario. The fixed 2021–2025 ERA5 weather cache is bundled (20 compressed files). You can manually select `rebuild_trajectories` in Actions if assumptions change. For permanent revised WP3 results, run locally and commit the two updated WP3 JSON summaries and any changed assumptions; the optional GitHub cache is not permanent storage.

## Local preview
From the extracted folder:
```bash
python -m http.server 8000 --directory dashboard
```
Open http://localhost:8000. WP3 works immediately; WP1 and WP2 need successful data runs. The Plotly JS bundle is loaded from its pinned CDN URL.

To run the pipeline locally:
```bash
python -m pip install -r requirements.txt
python update_dashboard.py
```
Set your FINGRID_API_KEY in the shell environment first (not in a source file). Set ENABLE_PRICE_DATA=true only when you have appropriate rights. No secrets are added to any JSON.

## Data flow and limits
- WP1: existing script downloads incremental hourly data from Fingrid and weather archive; adds spot prices only if enabled.
- WP2: same SARIMAX + EGARCH + LASSO-VAR approach; existing seven-day backfill on SARIMAX non-convergence, no fallback forecast. If failures occur, the last successful JSON remains cached, with the old issue timestamp and an error status.
- WP3: scenario/fuel trajectories, not electricity-price forecasts. Weather is downloaded once per fixed set of dates and re-used.
- WP4/WP5: placeholders only, no fictitious model outputs.
- GitHub Actions cache restores the history from previous runs; caches may expire or be evicted, in which case historical data will be downloaded again. Do not store credentials or data without redistribution rights in cache. It is not a permanent archive. For a permanent incremental history, choose a private database or authorized data storage.
- The existing WP1 loader advances the latest saved hour and does not automatically repair older missing observations; source delays and data quality may affect completeness. Individual observations carry timestamps.
- Current WP2 uses last-week persistence for future exogenous inputs; intervals describe the SARIMAX conditional uncertainty, not the ensemble. WP3's uncertainty is conditional on scenarios, and the scenarios have no probabilities.
- GitHub Pages is static; browser controls filter/view published simulations, not arbitrary new Python computations. Interactive server-side model runs would need a separate backend.

## Sources
* GitHub Pages publishing: https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site
* GitHub scheduled workflows: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule
* GitHub secrets: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
* GitHub Pages limits: https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits
* Plotly.js: https://plotly.com/javascript/getting-started/
* Fingrid open data: https://data.fingrid.fi/en/about — CC BY 4.0 for Fingrid-generated data; hourly means and derived net imports are modifications. Dataset-specific conditions can differ.
* Sähkötin API: https://sahkotin.fi/api — non-commercial API, price data owned by Nord Pool; confirm rights before enabling public output.
* ERA5 via Open-Meteo: https://open-meteo.com/en/docs/historical-weather-api
* Detailed WP3 sources and assumptions: `WP3_README.md`, `wp3_output/wp3_sources_and_assumptions.json`; source links are also displayed in the dashboard.
