# Nordic Energy Forecast

An independent energy market modelling project focused on Finland. The interactive dashboard combines short-term electricity price prediction with long-term energy transition scenarios, examining how demand, generation, electricity imports, fuel costs and carbon prices influence wholesale electricity prices.

## Methodology

The project follows two complementary approaches. Short-term prediction uses statistical models fitted to observed electricity market data. Long-term prediction uses engineering, economic and scenario modelling to explore possible market outcomes under different energy system developments.

| | Short-term prediction model | Long-term prediction model |
| --- | --- | --- |
| Time horizon | Next 168 hours (7 days) | 2027–2050 |
| Approach | SARIMAX + EGARCH | Monte Carlo trajectories + merit-order dispatch |
| Main inputs | Historical prices and power system observations | Demand, generation capacity, commodities, weather and interconnector capacity |
| Main outputs | Hourly price forecast and 90% prediction interval | Annual electricity price, commodity prices, demand and generation mix |
| Updating | Hourly, subject to data availability | Rebuilt on request using cached weather data |

### Data acquisition

Hourly electricity consumption, generation and cross-border power flows are collected from [Fingrid Open Data](https://data.fingrid.fi/en/about). Finnish day-ahead prices are sourced from [Sähkötin](https://sahkotin.fi/api), subject to applicable data publication and caching rights. Historical weather observations are obtained from [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api).

Observations are aligned to an hourly UTC time series and saved as a CSV. Sub-hourly observations are averaged to hourly values. The first download requests 90 days of history; subsequent updates retrieve only new timestamps. Any missing values are retained rather than treated as zero. Net electricity imports are estimated from the power balance:

$$
I_t = D_t - G_t
$$

where $D_t$ is electricity consumption and $G_t$ is domestic generation (MW). Positive $I_t$ indicates estimated net imports; negative values indicate net exports. This is a balance-derived indicator, not independently measured cross-border trade.

### Short-term prediction model

The model forecasts Finnish day-ahead electricity prices in EUR/MWh at hourly resolution. It combines a conditional mean model (SARIMAX) with a conditional volatility model (EGARCH). The dashboard shows the previous 168 hours of observed prices and the next 168 hours of predicted prices.

#### 1. Conditional mean: SARIMAX

The Seasonal Autoregressive Integrated Moving Average with Exogenous Variables (SARIMAX) model captures persistence and daily seasonality in electricity prices while accounting for the physical state of the energy system.

The implemented specification is $\mathrm{SARIMAX}(1,0,1)(1,0,0)_{24}$:

$$
P_t = \boldsymbol{\beta}^{\mathsf{T}} X_t + u_t
$$

$$
(1-\phi B)(1-\Phi B^{24})u_t=c+(1+\theta B)\varepsilon_t
$$

where $P_t$ is the electricity price, $X_t$ is the vector of external predictors, $u_t$ is the regression-adjusted price, $B$ is the lag operator, $c$ is the intercept and $\varepsilon_t$ is the price innovation. The autoregressive, seasonal autoregressive and moving-average coefficients are $\phi$, $\Phi$ and $\theta$, respectively.

**External predictors**

| Predictor | Unit | Relevance to electricity price formation |
| --- | --- | --- |
| Electricity demand | MW | Demand relative to available generation affects the marginal cost of supply. |
| Wind generation | MW | Low marginal-cost renewable output can displace more expensive generation. |
| Hydro generation | MW | Dispatchable renewable generation influences the available supply mix. |
| Nuclear generation | MW | Baseload availability and outages affect residual demand. |
| Industrial combined heat and power (CHP) | MW | Heat-related generation contributes to the domestic supply balance. |
| Estimated net electricity imports | MW | Represents the balance between Finnish consumption and domestic production. |

Only complete, nonconstant predictors are retained after limited forward-filling (up to three hours). Each retained predictor is standardised using its training-period mean and standard deviation:

$$
X_{j,t}^{*} = \frac{X_{j,t}-\mu_j}{s_j}
$$

Future predictor values are approximated by repeating the corresponding hours of the latest available week. This is a persistence assumption, not a future weather, generation or import forecast.

**Choice of model order**

| Component | Selected order | Interpretation |
| --- | --- | --- |
| $p$ | 1 | Dependence on the previous hour's regression-adjusted price. |
| $d$ | 0 | No non-seasonal differencing; the regression errors are assumed stationary. |
| $q$ | 1 | Effect of the previous hour's price innovation. |
| $P$ | 1 | Dependence on the same hour of the previous day. |
| $D$ | 0 | No seasonal differencing. |
| $Q$ | 0 | No seasonal moving-average term. |
| $s$ | 24 | Daily seasonality for hourly observations. |

Expanding the seasonal AR terms shows that the model also contains an interaction at lag 25. The order is deliberately parsimonious to limit estimation complexity and improve practicality for repeated fitting. Daily cycles are modelled explicitly; weekly cycles are not represented by a separate seasonal ARMA term. The order is an initial specification, not an empirically established optimum for Finland. Alternative orders, including weekly seasonal terms or calendar regressors, should be compared through walk-forward validation.

#### 2. Conditional volatility: EGARCH

The Exponential Generalised Autoregressive Conditional Heteroskedasticity model estimates how the uncertainty of price innovations changes over time. Electricity price volatility can increase after outages, unexpected demand or renewable generation changes; positive and negative shocks need not have equal effects.

The SARIMAX residuals are scaled by their sample standard deviation before fitting $\mathrm{EGARCH}(1,1,1)$ with standardised Student-t innovations:

$$
\varepsilon_t = \sigma_t z_t
$$

$$
\log \sigma_t^2 = \omega + \alpha\left(|z_{t-1}|-\sqrt{2/\pi}\right)
+\gamma z_{t-1}+\beta_g\log \sigma_{t-1}^2
$$

Here $\varepsilon_t$ denotes the innovation on the scale used to fit the volatility model, $\sigma_t$ is its conditional standard deviation and $z_t$ has a standardised Student-t distribution with fitted degrees of freedom $\nu$. The centering constant follows the Python `arch` EGARCH implementation.

| Parameter | Meaning |
| --- | --- |
| $\omega$ | Baseline log variance. |
| $\alpha$ | Response to the magnitude of the previous price innovation. |
| $\gamma$ | Asymmetric response to the sign of the innovation. Positive values imply a stronger volatility response to positive price shocks of equal magnitude. |
| $\beta_g$ | Persistence of conditional log variance. |
| $\nu$ | Tail thickness of the Student-t innovation distribution. |

The three orders $(p,o,q)=(1,1,1)$ represent one symmetric innovation lag, one asymmetric innovation lag and one conditional log-variance lag. Many publications denote the same asymmetric specification as EGARCH(1,1). The logarithmic variance formulation ensures positive conditional variance. Student-t innovations allow heavier tails than Gaussian innovations.

EGARCH was introduced by [Nelson (1991)](https://doi.org/10.2307/2938260). [Bowden and Payne (2008)](https://doi.org/10.1016/j.eneco.2008.06.003) found asymmetric volatility in hourly electricity prices. [Stathakis et al. (2021)](https://doi.org/10.15353/rea.v13i1.1822) used a first-order asymmetric EGARCH model with Student-t innovations for German hourly electricity prices. [Dutta (2022)](https://doi.org/10.1007/978-981-19-4266-2_6) used first-order EGARCH as a Nordic volatility benchmark, while finding better forecasting performance for jump models. These studies motivate the specification but do not establish its optimality for Finnish hourly prices.

#### 3. Forecast uncertainty and Monte Carlo simulation

SARIMAX produces the point forecast conditional on the assumed future predictors. EGARCH generates 1,000 simulated innovation trajectories over the next 168 hours. The simulated residuals are converted back to EUR/MWh and propagated through the fitted SARIMAX impulse-response coefficients $\psi_j$:

$$
P_{T+h}^{(m)}=\widehat P_{T+h}+\sum_{j=0}^{h-1}\psi_j\varepsilon_{T+h-j}^{(m)}
$$

where $T$ is the forecast origin, $h$ is the forecast horizon and $m$ indexes a simulated path. Empirical quantiles across the paths form the lower and upper prediction limits:

$$
L_h=Q_{0.05}\left(P_{T+h}^{(m)}\right),\qquad
U_h=Q_{0.95}\left(P_{T+h}^{(m)}\right)
$$

The resulting P05–P95 band is a nominal 90% **pointwise conditional prediction interval**, not a simultaneous confidence band for the entire week. It accounts for simulated innovation uncertainty but not uncertainty in future predictor trajectories or parameter estimates. Actual interval coverage requires out-of-sample validation.

#### 4. Fitting and forecast evaluation

- Training uses the latest uninterrupted sequence of hourly electricity prices, with at least 14 complete days required.
- SARIMAX is fitted by maximum likelihood with stationarity and invertibility constraints enabled. Initialization warnings about nonstationary AR or noninvertible MA starting values do not alone indicate a failed fit.
- If SARIMAX does not converge, the data acquisition process appends seven older days and retries the same model, up to 12 backfills (84 additional days). Existing observations are retained. The EGARCH implementation reports a warning if its optimization fails to converge; its output should then be treated cautiously.
- The suggested validation procedure is rolling-origin (walk-forward) testing: fit on data available at each historical forecast origin and assess subsequent observations without using future information. Compare point forecast MAE and RMSE, residual autocorrelation, AIC/BIC, volatility loss (e.g. QLIKE) and empirical prediction interval coverage. These diagnostics are recommended evaluation criteria, not claims of achieved performance.

### Long-term prediction model

The long-term model explores the Finnish electricity market from 2027 to 2050. Unlike the short-term statistical forecast, it constructs conditional energy-system trajectories and estimates indicative wholesale prices using an engineering-based merit-order model.

#### 1. Structural scenarios

Four scenarios are adapted from [Fingrid's Electricity System Vision 2040](https://www.fingrid.fi/globalassets/dokumentit/fi/kantaverkko/kantaverkon-kehittaminen/sahkojarjestelmavisio-2025/fingrid-sahkojarjestelmavisio-2040.-loppuraportti-10_2025.pdf). They examine alternative demand growth, electrification and capacity expansion pathways.

| Scenario | Main structural assumptions | Demand 2040 (TWh) | Demand 2050 (TWh) |
| --- | --- | ---: | ---: |
| Stable Supply | Moderate demand growth with greater emphasis on firm nuclear generation, alongside wind and solar expansion. | 138 | 165 |
| Flexibly Forward | Electrification, hydrogen production and significant offshore wind expansion; flexibility is a scenario driver, not explicitly dispatched. | 173 | 210 |
| Power to Data | Rapid data centre and industrial electricity demand growth, supported by renewable and firm capacity additions. | 213 | 255 |
| Highway to H₂ | Large-scale hydrogen production through electrolysis, driving substantial additional electricity demand and wind/solar capacity. | 267 | 315 |

The 2040 anchors are adapted from Fingrid's scenarios. The 2050 values are project-specific extrapolations, not official Fingrid projections. Intermediate demand and capacity anchors combine published estimates, including [Fingrid's production and consumption prospects](https://www.fingrid.fi/globalassets/dokumentit/fi/kantaverkko/kantaverkon-kehittaminen/best-estimate-q3-2026/fingrid_prospects-q3-2026-eng.pdf), with explicit modelling assumptions. No probability is assigned to any scenario.

#### 2. Demand and generation capacity trajectories

Electricity demand is separated into industry, data centres, hydrogen production, household heating, district heating, transport and other consumption. Baseline sector demand paths are interpolated between scenario anchors for 2026, 2030, 2035, 2040 and 2050.

Monte Carlo simulation introduces correlated annual growth uncertainty around each sector's baseline:

$$
D_{s,y}^{(m)}=\bar D_{s,y}\exp\!\left[\sum_{k=2027}^{y}
\left(\sigma_s Z_{s,k}^{(m)}-\frac{\sigma_s^2}{2}\right)\right]
$$

$$
Z_{s,k}=0.5Z_{0,k}+\sqrt{0.75}Z_{s,k}^{\mathrm{id}},
\qquad D_y=\sum_s D_{s,y}
$$

$\bar D_{s,y}$ is baseline demand in sector $s$ and year $y$, $\sigma_s$ is its assumed annual log-growth uncertainty, and the shocks combine a common economic component and a sector-specific component. This construction keeps demand positive and allows related sectors to grow together.

Installed capacity is modelled for onshore/offshore wind, solar, nuclear, hydro, CHP, other thermal generation and storage. Each technology's change from 2026 capacity is subject to a path-specific deployment multiplier, with assumed log standard deviation of 15% for the technologies to which the multiplier applies:

$$
K_{i,y}^{(m)}=\max\!\left(0,K_{i,2026}+(\bar K_{i,y}-K_{i,2026})M_i^{(m)}\right)
$$

Nuclear capacity is instead added in discrete project blocks with assumed timing variations; hydro nameplate capacity remains fixed. Interconnector additions also have assumed commissioning-date uncertainty. The resulting 1,000 paths per scenario describe scenario-conditional demand and capacity uncertainty, summarised using P05, P50 and P95.

#### 3. Weather, hourly demand and renewable availability

The model uses five complete historical weather years (2021–2025) from ERA5 via Open-Meteo, sampled at Tampere, Vaasa, Oulu and a Bothnian Sea offshore proxy. The twenty site-year files are downloaded once and retained as compressed CSV files. A common weather year preserves correlations between temperature, wind and solar radiation across locations.

Weather-dependent inputs include 2 m air temperature, 100 m wind speed, solar irradiance and precipitation. Wind availability uses a simplified cubic turbine power curve with cut-in, rated and cut-out wind speeds. Solar availability uses irradiance and a temperature efficiency adjustment. Capacity factor profiles are scaled to assumed fleet-average targets of 34% (onshore wind), 44% (offshore wind) and 11% (solar).

Annual sector demand is distributed over hourly consumption profiles. Heating uses heating-degree demand, $\max(0,18-T_t)$; industry varies with weekdays, transport with evening charging, and data centres and hydrogen use flat profiles. These are engineering assumptions, rather than measured end-use load shapes.

$$
L_{s,t}=\frac{D_{s,y}\,10^6w_{s,t}}{\sum_{t=1}^{H_y}w_{s,t}},
\qquad L_t=\sum_s L_{s,t}
$$

$$
A_{i,t}=1000K_{i,y}CF_{i,t}
$$

$w_{s,t}$ is the hourly load weight, $L_{s,t}$ the sector load in MW, $H_y$ the number of hours in the target year, $K_{i,y}$ installed capacity in GW, and $CF_{i,t}$ the weather-dependent availability factor. The hourly profile preserves annual demand in TWh. Hydro uses a bounded precipitation-based proxy around a 14 TWh annual reference, not a reservoir or inflow model.

#### 4. Commodity and carbon price trajectories

Commodity prices are modelled monthly from 2027 to 2050 for natural gas, coal, light fuel oil, biomass and nuclear fuel (EUR/MWh thermal). Long-term price anchors draw on [ENTSO-E/ENTSOG TYNDP 2024 scenario methodology](https://2024.entsos-tyndp-scenarios.eu/wp-content/uploads/2024/07/TYNDP_2024_Scenarios_Methodology_Report_240708.pdf); starting values and several parameters are estimated. Fuel prices are converted to a provisional constant 2026 EUR basis.

A log-price Ornstein–Uhlenbeck process with compound Poisson jumps captures mean reversion, correlated commodity movements and occasional price shocks:

$$
x_{t+\Delta t}=\mu_t+(x_t-\mu_t)e^{-\kappa\Delta t}
+\sigma\sqrt{\frac{1-e^{-2\kappa\Delta t}}{2\kappa}} Z_t+J_t
$$

$$
F_t=e^{x_t},\qquad N_t\sim\mathrm{Poisson}(\lambda\Delta t)
$$

Here $x_t=\log F_t$, $\mu_t$ is the log equilibrium price anchor, $\kappa$ is the mean-reversion rate, $\sigma$ is diffusion volatility, $Z_t$ represents correlated normal shocks, and $J_t$ is the compound jump term with Poisson intensity $\lambda$. Monthly steps use $\Delta t=1/12$ year. Gas, coal, oil, biomass and carbon innovations are correlated using an assumed correlation matrix; nuclear-fuel innovations are independent.

Carbon prices in EUR/tCO₂ use a separate mean-reverting AR(1) deviation from the long-term trend:

$$
r_t=0.93r_{t-1}+\frac{0.25}{\sqrt{12}}Z_t,\qquad C_t=\bar C_t e^{r_t}
$$

$\bar C_t$ is the carbon-price anchor. The commodity and carbon trajectories are shared across the four structural scenarios so that differences in scenario outcomes primarily reflect energy-system development. The stochastic parameters are assumptions rather than estimates fitted to historical commodity data.

#### 5. Wholesale electricity price and merit-order dispatch

The market model approximates Finnish hourly wholesale electricity prices through single-zone merit-order dispatch. For each scenario-year, median annual demand, generation capacities and link capacities, and median monthly fuel and carbon prices are evaluated against the five historical weather analogues.

For thermal power plants, short-run marginal cost is calculated as:

$$
MC_{i,t}=\frac{F_{i,t}+e_i C_t}{\eta_i}+VOM_i
$$

| Variable | Unit | Meaning |
| --- | --- | --- |
| $F_{i,t}$ | EUR/MWh thermal | Fuel input cost |
| $e_i$ | tCO₂/MWh thermal | Emission factor on a fuel-energy basis |
| $C_t$ | EUR/tCO₂ | EU ETS carbon price assumption |
| $\eta_i$ | — | Electrical generation efficiency |
| $VOM_i$ | EUR/MWh electricity | Variable operation and maintenance cost |
| $MC_{i,t}$ | EUR/MWh electricity | Marginal generation cost |

Wind, solar and hydro use fixed illustrative marginal bids of €2, €1 and €3/MWh respectively. Nuclear is available at 92% of nameplate capacity; CHP is split into estimated biomass and gas shares (65% and 35%), and other thermal capacity uses an illustrative gas OCGT cost. Hydro output is constrained by its annual precipitation-based energy budget, spread uniformly across hours, and by available capacity. All plant availability and bidding simplifications are engineering assumptions.

Imports are represented as an additional supply offer at an assumed cost and capacity, rather than as the result of neighbouring market clearing:

$$
MC_{\mathrm{imp},t}=0.5MC_{\mathrm{CCGT},t}+15,
\qquad I_t^{\max}=0.7\sum_\ell K_{\ell,y}^{\mathrm{link}}
$$

The dispatch algorithm sorts all available offers in ascending marginal cost and allocates output until demand is met. For the $i$-th resource in merit order:

$$
g_{i,t}=\min\left(A_{i,t},\max\left(0,L_t-\sum_{j=1}^{i-1}A_{j,t}\right)\right)
$$

$$
\sum_i g_{i,t}+I_t+U_t=L_t,
\qquad U_t\geq 0
$$

In the power balance, the sum is over domestic generators, $I_t$ is dispatched imports and $U_t$ is unmet demand. The price is approximated by the marginal accepted offer. If available supply is insufficient, an assumed scarcity penalty of at least €1,000/MWh is used; this is not an exchange price cap.

Annual average electricity price and technology-specific domestic production are calculated from the hourly results:

$$
\bar P_y=\frac{1}{H_y}\sum_{t=1}^{H_y}P_t,
\qquad G_{i,y}=\frac{\sum_{t=1}^{H_y}g_{i,t}\Delta t}{10^6}
$$

where $\Delta t=1$ hour and $G_{i,y}$ is in TWh for generation in MW. The dashboard's indicative annual electricity price and generation mix are averaged across the five weather analogues. The price range is the **minimum and maximum of the five annual average prices**, not a Monte Carlo confidence or prediction interval. The full simulated fuel, investment and demand uncertainty is not propagated through this simplified price model.
