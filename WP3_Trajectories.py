"""WP3 — Finland long-term energy-system and commodity trajectories (2027–2050).
Install: python -m pip install numpy pandas
Run: python WP3_Trajectories.py [--paths 1000] [--seed 42]
Weather: five complete historical calendar years (2021–2025), cached once.
Outputs are inputs to WP4, NOT electricity spot-price predictions.
Source IDs and assumptions are included below and exported as JSON.
"""
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
import argparse
import json
import time
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "wp3_output"
CACHE = ROOT / "wp3_weather_cache"
WEATHER_YEARS = tuple(range(2021, 2026))  # latest 5 full years as of Dec 2026; intentionally fixed
YEARS = np.arange(2027, 2051)
BASE_YEAR = 2026
N_PATHS = 1000

# Each source is an actual publication or dataset, not a fictional citation.

# EST = our explicit modelling assumption, not a citation or calibrated estimate.
# 2026 starting estimates from S1/S2/S3/S4/S5. Demand sectors and aggregate are EST.
SECTORS = ["industry", "data_centres", "hydrogen", "household_heat", "district_heat", "transport", "other"]
BASE_DEMAND = np.array([34, 3, 0.2, 16, 3.5, 2.3, 28])  # total 87 TWh (EST)
DEMAND_SIGMA = np.array([.03, .10, .15, .015, .05, .05, .02])  # annual log innovations, EST
TECH = ["onshore_wind", "offshore_wind", "solar", "nuclear", "hydro", "chp", "other_thermal", "storage"]
BASE_CAP = np.array([10.0, .04, 2.0, 4.4, 3.22, 4.5, .5, 1.6])  # GW: S2/S3/S5 + EST
# 2040 demand sector and capacity anchors from S3; 2050 extensions EST.
# Demand values 2030/2035 use S2 range except Flexibly Forward (EST).
# 2040 offshore zero in Stable Supply rounded; retain small existing 0.04 GW.
SCENARIOS = {
    "stable_supply": {"demand_total": [106, 110, 138, 165], "demand2040": [44,21,9,16,10,10,28], "cap2030": [13,.04,4,4.6,3.22,4,.5,4], "cap2035": [14,.04,10,4.6,3.22,3.5,.25,6], "cap2040": [15,.04,18,7.2,3.22,3,0,7], "cap2050": [20,.04,25,7.2,3.22,2.5,.5,10]},
    "flexibly_forward": {"demand_total": [112,140,173,210], "demand2040": [48,8,46,16,16,10,29], "cap2030": [13,1,5,4.6,3.22,3.5,.5,1.8], "cap2035": [17,5,12,4.6,3.22,2.5,.25,2], "cap2040": [20,12,19,4.6,3.22,2,0,2], "cap2050": [25,20,28,4.6,3.22,1.8,1,8]},
    "power_to_data": {"demand_total": [123,162,213,255], "demand2040": [57,71,15,16,12,10,32], "cap2030": [15,.1,6,4.6,3.22,4,1,5.2], "cap2035": [33,1,15,4.6,3.22,3.5,3,9], "cap2040": [42,2,43,5.4,3.22,3,5,31], "cap2050": [52,5,55,5.4,3.22,2.5,5,40]},
    "highway_h2": {"demand_total": [123,162,267,315], "demand2040": [59,27,106,16,18,10,31], "cap2030": [15,.1,6,4.6,3.22,3.5,.5,5.2], "cap2035": [33,1,15,4.6,3.22,2.5,.75,9], "cap2040": [52,3,40,4.6,3.22,2,1,11], "cap2050": [64,8,52,4.6,3.22,1.8,2,18]},
}
# Note: S3 hydro is rounded to 3 GW; we keep the 3.22 GW existing estimate.
# Intermediate sector allocations are interpolated then normalised to total demand.
# 2050 sector mix held at 2040 shares (EST). No official joint scenario implied.
# S2/S3 independent studies: stable wind and Flex storage intermediate anchors are
# deliberately EST to avoid a spurious capacity drop from mismatched scenarios.
# Fuel prices in 2026 real EUR: multiply S6 constant-2022 values by 1.12 (EST).
# Replace this with actual HICP index ratio after choosing a definitive 2026 base.
INFLATION_FACTOR = 1.12
FUELS = ["gas", "coal", "oil", "biomass", "nuclear_fuel", "carbon"]
# Starting 2026 levels are illustrative estimates except carbon recent mean S9.
# Oil/coal: approximate delivered benchmarks; not exact spot observations. S7/S10.
FUEL_START = np.array([80, 19, 60, 40, 6.12*INFLATION_FACTOR, 82.75])
FUEL_ANCHORS = np.array([[6.3,5.7,5], [1.8,1.6,1.6], [11.7,11.4,11],
                         [40/3.6/INFLATION_FACTOR,42/3.6/INFLATION_FACTOR,45/3.6/INFLATION_FACTOR],
                         [1.7,1.7,1.7], [113.4/3.6,147/3.6,168/3.6]]) * 3.6 * INFLATION_FACTOR
# Oil = light fuel oil. Biomass central 40/42/45 EUR2026/MWh (EST). Carbon EUR/t.
KAPPA = np.array([.8,.5,.6,.35,.2])  # yr^-1, EST
SIGMA = np.array([.45,.30,.30,.18,.08])  # annual log diffusion, EST
JUMP_RATE = np.array([.20,.15,.15,.05,0])  # per year, EST
CORR = np.array([[1,.60,.45,.20,.25],[.60,1,.50,.15,.25],[.45,.50,1,.15,.15],
                 [.20,.15,.15,1,.10],[.25,.25,.15,.10,1]])  # gas coal oil biomass carbon, EST
CARBON_PHI, CARBON_SIGMA = .93, .25  # monthly AR(1) persistence; annualised innovation scale EST
# Reference generation efficiencies, O&M and forced outage assumptions (S17/S18 + EST).
# Reserve capacity and CHP heat constraints will be handled in WP4.
PLANT = {
    "gas_ccgt": [.55,.202,3,.05,48], "gas_ocgt": [.38,.202,5,.05,48],
    "coal": [.38,.341,5,.08,72], "oil": [.35,.279,6,.08,72],
    "biomass": [.32,0,7,.06,48], "nuclear": [.33,0,3,.04,168],
    "hydro": [1,0,3,.03,24], "wind": [1,0,2,0,0], "solar": [1,0,1,0,0],
}
# Emissions factors tCO2/MWh fuel on LHV basis; sustainable biomass accounting only.
# Wind/solar/hydro efficiency=1 is bookkeeping, not physical thermal efficiency.
# Transmission base MW (S13/S14/S16); projects S13/S15 + EST capacity/delay.
LINKS = {"fi_se1": (2000,800,2034), "fi_se3": (1200,400,2038),
         "fi_ee": (1000,850,2038), "fi_no4": (100,0,2051)}
# Aurora Line 2 +800 EST, EstLink 3 +850 midpoint EST, Fenno-Skan +400 net.
# Symmetric limits simplification; WP4 actual market constraints are flow-based.
# Representative points and equal-weight spatial aggregation are EST, not plant-level GIS.
SITES = {"tampere": (61.50,23.76), "vaasa": (63.10,21.60), "oulu": (65.01,25.47),
         "offshore_proxy": (62.85,20.80)}
WEATHER_COLS = ["temperature_2m", "wind_speed_100m", "shortwave_radiation", "precipitation"]


def expected_hours(year):
    return pd.date_range(f"{year}-01-01", f"{year+1}-01-01", freq="h", inclusive="left", tz="UTC", name="timestamp_utc")


def validate_weather(df, year):
    if not df.index.equals(expected_hours(year)) or df[WEATHER_COLS].isna().any().any():
        raise ValueError(f"Incomplete or invalid hourly weather for {year}; cache not accepted")
    if not np.isfinite(df[WEATHER_COLS].to_numpy(dtype=float)).all():
        raise ValueError(f"Non-finite weather for {year}")
    if (df[WEATHER_COLS[1:]] < 0).any().any():
        raise ValueError(f"Negative weather input for {year}")
    return df


def download_weather(site, year):
    """Download each site/year once. Atomic file writes, resume after interruption."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"era5_{site}_{year}.csv.gz"
    if path.exists():
        df = pd.read_csv(path, index_col="timestamp_utc", parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        return validate_weather(df, year)
    lat, lon = SITES[site]
    query = urlencode({"latitude":lat,"longitude":lon,"start_date":f"{year}-01-01",
                       "end_date":f"{year}-12-31","hourly":",".join(WEATHER_COLS),
                       "models":"era5","timezone":"GMT","wind_speed_unit":"ms",
                       "cell_selection":"sea" if site == "offshore_proxy" else "land"})
    url = "https://archive-api.open-meteo.com/v1/archive?" + query
    print(f"Downloading ERA5: {site} {year}")
    for attempt in range(3):
        try:
            with urlopen(url, timeout=90) as response:
                payload = json.load(response)
            if payload.get("error"):
                raise RuntimeError(payload.get("reason"))
            df = pd.DataFrame(payload["hourly"]).set_index("time")
            df.index = pd.to_datetime(df.index, utc=True).rename("timestamp_utc")
            df = validate_weather(df, year)
            break
        except Exception as exc:
            if attempt == 2:
                raise RuntimeError(f"Weather download failed for {site} {year}. Existing caches retained.") from exc
            time.sleep(5 * (attempt+1))
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, compression="gzip")
    tmp.replace(path)
    return df


def wind_cf(speed, rated=12):
    return np.where((speed>=3)&(speed<25), np.clip((speed**3-3**3)/(rated**3-3**3),0,1), 0)


def load_weather():
    """One common weather-year profile across all Finnish sites; no resampling downloads."""
    profiles = {}
    for year in WEATHER_YEARS:
        data = {site:download_weather(site,year) for site in SITES}
        land = [data[k] for k in ("tampere","vaasa","oulu")]
        temp = sum(d.temperature_2m for d in land)/3
        wind = (wind_cf(data["vaasa"].wind_speed_100m)+wind_cf(data["oulu"].wind_speed_100m))/2
        offshore   = wind_cf(data["offshore_proxy"].wind_speed_100m, rated=11)
        irradiance = sum(d.shortwave_radiation for d in land)/3
        cell_temp  = temp + .03*irradiance  # simplified cell warming EST
        solar      = (irradiance/1000 * (1-.004*(cell_temp-25))*.85).clip(0,1)
        precipitation  = sum(d.precipitation for d in land)/3  # not actual catchment inflow
        profiles[year] = pd.DataFrame({"temperature_c":temp,"onshore_cf":wind,
                                        "offshore_cf":offshore,"solar_cf":solar,
                                        "precipitation_mm":precipitation})
    # Modelled site profiles are not fleet CFs. Calibrate to engineering annual targets
    # across five years, preserving hourly variation and weather-year differences.
    for col, target in [("onshore_cf",.34),("offshore_cf",.44),("solar_cf",.11)]:
        all_values = np.concatenate([p[col].to_numpy() for p in profiles.values()])
        if all_values.mean() <= 0:
            raise ValueError(f"No usable weather variation for {col}")
        if np.mean(all_values>0) < target:
            raise ValueError(f"Target capacity factor impossible for {col}")
        lo, hi = 0., 1.
        while np.minimum(all_values*hi,1).mean() < target:
            hi *= 2
        for _ in range(35):
            mid = (lo+hi)/2
            if np.minimum(all_values*mid,1).mean() < target: lo=mid
            else: hi=mid
        for p in profiles.values():
            p[col] = (p[col]*hi).clip(0,1)
    return pd.concat(profiles.values()).rename_axis("timestamp_utc")


def anchors(scenario):
    s = SCENARIOS[scenario]
    # Normalise published rounded sector entries to their reported total (S3).
    d40 = np.array(s["demand2040"],float)
    d40 *= s["demand_total"][2]/d40.sum()
    demand = [BASE_DEMAND]
    for yr, total in zip([2030,2035,2040,2050],s["demand_total"]):
        mix = BASE_DEMAND+(d40-BASE_DEMAND)*min((yr-2026)/14,1)
        demand.append(mix*total/mix.sum())
    cap = np.array([BASE_CAP,s["cap2030"],s["cap2035"],s["cap2040"],s["cap2050"]])
    years = [2026,2030,2035,2040,2050]
    demand = np.array(demand)
    return (np.column_stack([np.interp(YEARS,years,demand[:,i]) for i in range(len(SECTORS))]),
            np.column_stack([np.interp(YEARS,years,cap[:,i]) for i in range(len(TECH))]))


def simulate_fuels(n, rng):
    """Monthly exact OU diffusion step + compound Poisson jump approximation; estimates.
    Mean anchors are log equilibrium levels, not exact expected arithmetic prices.
    Carbon uses a log trend plus AR(1) residual. Same EU market for each scenario.
    """
    dates = pd.date_range("2027-01-01", "2050-12-01",freq="MS",tz="UTC")
    t     = dates.year.to_numpy()+(dates.month.to_numpy()-1)/12
    trend = np.column_stack([np.interp(t,[2026,2030,2040,2050],np.r_[FUEL_START[i],FUEL_ANCHORS[i]]) for i in range(len(FUELS))])
    x     = np.broadcast_to(np.log(FUEL_START[:5]),(n,5)).copy()
    residual = np.zeros(n)
    levels   = np.empty((n,len(dates),6))
    chol     = np.linalg.cholesky(CORR)
    dt = 1/12
    decay = np.exp(-KAPPA*dt)
    sd = SIGMA*np.sqrt((1-decay**2)/(2*KAPPA))
    for j in range(len(dates)):
        z      = rng.normal(size=(n,5)) @ chol.T  # gas, coal, oil, biomass, carbon
        shock  = np.column_stack([z[:,:4],rng.normal(size=n)])
        counts = rng.poisson(JUMP_RATE*dt,size=(n,5))
        jump   = counts*np.log(1.5)+np.sqrt(counts)*.2*rng.normal(size=(n,5))
        x      = np.log(trend[j,:5])+(x-np.log(trend[j,:5]))*decay+sd*shock+jump
        residual = CARBON_PHI*residual+CARBON_SIGMA/np.sqrt(12)*z[:,4]
        levels[:,j,:5] = np.exp(x)
        levels[:,j,5]  = trend[j,5]*np.exp(residual)
    cols   = [f"{f}_eur_mwh_th" if f!="carbon" else "carbon_eur_tco2" for f in FUELS]
    result = pd.DataFrame(levels.reshape(-1,6),columns=cols)
    result.insert(0,"month_utc",np.tile(dates,n))
    result.insert(0,"path_id",np.repeat(np.arange(n),len(dates)))
    return result


def simulate_annual(n, rng, weather):
    """Return 4 x paths x years; path IDs link to common monthly commodity paths."""
    tables = []
    hours  = np.array([len(expected_hours(y)) for y in YEARS])
    stats  = weather.groupby(weather.index.year).agg({"onshore_cf":"mean","offshore_cf":"mean","solar_cf":"mean","precipitation_mm":"sum"})
    precip_ref = stats.precipitation_mm.mean()
    # Common weather years, preserving cross-variable dependence; one year per path/year.
    weather_ids = rng.choice(WEATHER_YEARS,size=(n,len(YEARS)))
    for name in SCENARIOS:
        d0,c0 = anchors(name)
        # Cross-sector correlated growth shocks (common economic factor + idiosyncratic).
        shocks = .5*rng.normal(size=(n,len(YEARS),1))+np.sqrt(.75)*rng.normal(size=(n,len(YEARS),len(SECTORS)))
        d      = d0[None,:,:]*np.exp(np.cumsum(DEMAND_SIGMA*shocks-.5*DEMAND_SIGMA**2,axis=1))
        # Path-specific deployment multiplier, non-negative capacity; EST 15% log SD.
        scale = np.exp(.15*rng.normal(size=(n,1,len(TECH)))-.5*.15**2)
        scale[:,:,3:5] = 1  # nuclear & hydro use explicit project/constant capacities instead
        c = np.maximum(0,BASE_CAP+(c0[None,:,:]-BASE_CAP)*scale)
        # Nuclear additions happen in discrete blocks instead of linear interpolation.
        # Timing of assumed uprate/new plants is EST; delays shared across reactor projects.
        delay = rng.integers(-2,3,size=(n,1))
        c[:,:,3] = 4.4 + .2*(YEARS[None,:]>=2030+delay)
        if name == "stable_supply":
            c[:,:,3] += 1.3*(YEARS[None,:]>=2037+delay)+1.3*(YEARS[None,:]>=2040+delay)
        elif name == "power_to_data":
            c[:,:,3] += .8*(YEARS[None,:]>=2039+delay)
        # Keep terminal 2050 nuclear anchors; dates are uncertain, capacity isn't forced to annual ramp.
        flat = pd.DataFrame(d.reshape(-1,len(SECTORS)),columns=[f"demand_{s}_twh" for s in SECTORS])
        flat["demand_total_twh"] = d.sum(axis=2).ravel()
        for i,k in enumerate(TECH): 
            flat[f"capacity_{k}_gw"] = c[:,:,i].ravel()
        flat["storage_energy_gwh"] = (c[:,:,7]*np.interp(YEARS,[2026,2035,2050],[2,5,6])).ravel()
        flat["weather_year"]       = weather_ids.ravel()
        wt = stats.loc[weather_ids.ravel()].reset_index(drop=True)
        for k in ("onshore","offshore","solar"):
            flat[f"{k}_cf"] = wt[f"{k}_cf"].to_numpy()
            tech = "solar" if k=="solar" else k+"_wind"
            flat[f"{tech}_available_twh"] = flat[f"capacity_{tech}_gw"]*flat[f"{k}_cf"]*np.tile(hours,n)/1000
        # 14 TWh historical-normal hydro reference S3. Precipitation proxy only, not inflow data.
        ratio = wt.precipitation_mm.to_numpy()/max(precip_ref,1e-9)
        flat["hydro_energy_budget_twh_proxy"] = 14*np.clip(ratio,.65,1.35)
        for link,(base,addition,when) in LINKS.items():
            date = when+rng.integers(-2,3,size=(n,1))
            flat[f"capacity_{link}_mw"] = (base+addition*(YEARS[None,:]>=date)).ravel()
        flat.insert(0,"year",np.tile(YEARS,n))
        flat.insert(0,"path_id",np.repeat(np.arange(n),len(YEARS)))
        flat.insert(0,"scenario",name)
        flat.insert(0,"zone","FI")
        tables.append(flat)
    return pd.concat(tables,ignore_index=True)


def hourly_inputs(annual_row, weather):
    """Expand ONE scenario/path/year for WP4; deterministic weather mapping, no downloads.
    Returns UTC-hourly MW demand and available renewable MW; no dispatch or spot price.
    Leap-day from a nonleap analogue uses Feb 28. Hourly load weights are estimates.
    """
    year,wy = int(annual_row.year),int(annual_row.weather_year)
    target  = expected_hours(year)
    profile = weather.loc[weather.index.year==wy].copy()
    key     = profile.index.strftime("%m-%d %H:%M")
    profile.index = key
    target_key = target.strftime("%m-%d %H:%M")
    if not pd.Timestamp(f"{wy}-01-01").is_leap_year:
        target_key = target_key.str.replace("02-29", "02-28", regex=False)
    h = profile.loc[target_key].copy()
    h.index = target
    hdd = (18-h.temperature_c).clip(lower=0).to_numpy()
    weekday = (target.dayofweek<5).astype(float)
    hour = target.hour.to_numpy()
    weights = {"industry"       : .85+.15*weekday, 
               "data_centres"   :np.ones(len(h)),
               "hydrogen"       :np.ones(len(h)), 
               "household_heat" :.2+hdd,
               "district_heat"  :.2+hdd, 
               "transport"      :1+.4*((hour>=16)&(hour<=21)),
               "other"          :.7+.3*((hour>=7)&(hour<=22))}
    for sector in SECTORS:
        w = weights[sector]
        h[f"load_{sector}_mw"] = annual_row[f"demand_{sector}_twh"]*1e6*w/w.sum()
    h["load_mw"] = h[[f"load_{s}_mw" for s in SECTORS]].sum(axis=1)
    for tech, col in [("onshore_wind","onshore_cf"),("offshore_wind","offshore_cf"),("solar","solar_cf")]:
        h[f"available_{tech}_mw"] = annual_row[f"capacity_{tech}_gw"]*1000*h[col]
    for link in LINKS: 
        h[f"capacity_{link}_mw"] = annual_row[f"capacity_{link}_mw"]
    h["nuclear_nameplate_mw"]   = annual_row.capacity_nuclear_gw*1000
    h["hydro_nameplate_mw"]     = annual_row.capacity_hydro_gw*1000
    h["chp_nameplate_mw"]       = annual_row.capacity_chp_gw*1000
    h["other_thermal_nameplate_mw"] = annual_row.capacity_other_thermal_gw*1000
    h["storage_power_mw"]       = annual_row.capacity_storage_gw*1000
    h["storage_energy_mwh"]     = annual_row.storage_energy_gwh*1000
    return h


def plant_availability(technology, hours, rng):
    """Simulate ONE unit's availability for WP4 using a two-state Markov chain.
    Forced outage rate q and repair-hours R are EST (PLANT). Planned outages
    and generator fleet aggregation must be handled separately by WP4.
    """
    q, repair = PLANT[technology][3:5]
    if q == 0:
        return np.ones(hours, dtype=bool)
    p_repair = min(1., 1/repair)
    p_fail = min(1., q*p_repair/(1-q))
    available = np.empty(hours,dtype=bool)
    if hours == 0: 
        return available
    available[0] = rng.random() >= q
    r = rng.random(hours-1)
    for i, u in enumerate(r,1):
        available[i] = u >= p_fail if available[i-1] else u < p_repair
    return available


def load_saved():
    """WP4: read saved tables without rerunning the simulation or fetching weather."""
    annual = pd.read_csv(OUT/"wp3_annual_paths.csv.gz")
    monthly = pd.read_csv(OUT/"wp3_monthly_fuel_paths.csv.gz",parse_dates=["month_utc"])
    weather = pd.read_csv(OUT/"wp3_weather_profiles.csv.gz",index_col="timestamp_utc",parse_dates=True)
    weather.index = pd.to_datetime(weather.index,utc=True)
    return annual, monthly, weather


def quantiles(df, by, cols):
    result = df.groupby(by)[cols].quantile([.05,.5,.95]).unstack(-1)
    result.columns = [f"{var}_p{int(round(q*100)):02d}" for var,q in result.columns]
    return result.reset_index()


def run(n=N_PATHS, seed=42):
    """Generate and save data; returns annual, monthly fuel, weather and dashboard tables."""
    if n < 1: raise ValueError("paths must be positive")
    OUT.mkdir(parents=True,exist_ok=True)
    rng     = np.random.default_rng(seed)
    weather = load_weather()
    annual  = simulate_annual(n,rng,weather)
    monthly = simulate_fuels(n,rng)
    a_cols  = [c for c in annual if c.endswith(("_twh","_gw","_gwh","_mw","_proxy","_cf"))]
    m_cols  = [c for c in monthly if c.startswith(tuple(FUELS))]
    summary = quantiles(annual,["zone","scenario","year"],a_cols)
    fuel_summary = quantiles(monthly,["month_utc"],m_cols)
    annual.to_csv(OUT/"wp3_annual_paths.csv.gz",index=False)
    monthly.to_csv(OUT/"wp3_monthly_fuel_paths.csv.gz",index=False)
    weather.to_csv(OUT/"wp3_weather_profiles.csv.gz")
    summary.to_csv(OUT/"wp3_annual_summary.csv",index=False)
    fuel_summary.to_csv(OUT/"wp3_fuel_summary.csv",index=False)
    # WP4 may read these as pandas tables. No forced import or electricity price forecast.
    pd.DataFrame.from_dict(PLANT,orient="index",columns=["efficiency_lhv","co2_t_mwh_th","vom_eur_mwh","forced_outage_rate","repair_hours"]).rename_axis("technology").to_csv(OUT/"wp3_plant_parameters.csv")
    metadata = {"model":"WP3 scenario trajectories; Finland first", "scenario_weights":None,
                "weather_years":list(WEATHER_YEARS),"weather_sites":SITES,"seed":seed,"paths_per_scenario":n,
                "price_basis":"constant 2026 EUR (provisional 2022-to-2026 conversion factor)",
                "inflation_factor_estimate":INFLATION_FACTOR,"sources":SOURCES,
                "assumptions": {"base_2026_demand_twh_est":dict(zip(SECTORS,BASE_DEMAND.tolist())),
                 "base_capacity_gw_mixed_published_est":dict(zip(TECH,BASE_CAP.tolist())),"scenario_anchors":SCENARIOS,
                 "demand_sigma_est":dict(zip(SECTORS,DEMAND_SIGMA.tolist())),"fuel_start_mixed_est":dict(zip(FUELS,FUEL_START.tolist())),
                 "fuel_anchor_years":[2030,2040,2050],"fuel_anchors_rebased":dict(zip(FUELS,FUEL_ANCHORS.tolist())),
                 "ou_kappa_est":KAPPA.tolist(),"ou_sigma_est":SIGMA.tolist(),"jump_rate_est":JUMP_RATE.tolist(),
                 "correlation_order":["gas","coal","oil","biomass","carbon"],"correlation_est":CORR.tolist(),
                 "carbon_phi_est":CARBON_PHI,"carbon_sigma_est":CARBON_SIGMA,"grid_links":LINKS,
                 "capacity_factor_targets_est":[.34,.44,.11],"storage_charge_discharge_efficiency_est":.95,
                 "coal_phaseout":"2029-05-01 (S19); apply in WP4; coal trajectory kept for external regions",
                 "disclaimers":["2040 is S3; 2030/2035 total demand S2 or estimated; other intermediate capacities mixed/estimated; 2050 estimated.",
                  "No historical statistical calibration of stochastic parameters. Weather uses 5 years only, point proxies rather than fleet/catchment measurements.",
                  "Hydro budget is precipitation proxy; do not treat as calibrated inflow or reservoir volume.",
                  "CHP fuel split and heat constraints, storage dispatch, outages, cross-border flow and clearing price belong to WP4.",
                  "All paths conditional on structural scenario; no scenario probabilities; shared European monthly fuel path IDs."]}}
    (OUT/"wp3_sources_and_assumptions.json").write_text(json.dumps(metadata,indent=2,ensure_ascii=False),encoding="utf-8")
    dashboard = {"issued_at_utc":pd.Timestamp.now(tz="UTC").isoformat(),"zone":"FI", "price_basis":metadata["price_basis"],
                 "weather_years":list(WEATHER_YEARS),"paths_per_scenario":n,"annual":json.loads(summary.to_json(orient="records")),
                 "monthly_fuels":json.loads(fuel_summary.to_json(orient="records",date_format="iso")),
                 "sources":SOURCES,"limitations":metadata["assumptions"]["disclaimers"],"electricity_price_available":False}
    (OUT/"wp3_dashboard.json").write_text(json.dumps(dashboard,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    print(summary[["scenario","year","demand_total_twh_p05","demand_total_twh_p50","demand_total_twh_p95"]].query("year in [2030, 2035, 2040, 2050]").round(2).to_string(index=False))
    print(f"Saved WP3 results in {OUT}; weather cached in {CACHE}.")
    return annual, monthly, weather, summary, fuel_summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths",type=int,default=N_PATHS)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--weather-only",action="store_true",help="Download/validate the fixed five-year cache, then stop")
    args = parser.parse_args()
    if args.weather_only:
        print(load_weather().describe().round(3))
    else:
        run(args.paths,args.seed)
"""
SOURCES = {
    "S1": {"title": "Finnish Energy, Electricity Year 2025, p.10 (preliminary)", "url": "https://energia.fi/wp-content/uploads/2026/01/Electricity-Year-2025-1.pdf", "use": "2025 demand 85 TWh and generation mix"},
    "S2": {"title": "Fingrid, Prospects for electricity production and consumption, Q3 2026", "url": "https://www.fingrid.fi/globalassets/dokumentit/fi/kantaverkko/kantaverkon-kehittaminen/best-estimate-q3-2026/fingrid_prospects-q3-2026-eng.pdf", "use": "2030/2035 demand, wind, solar and storage ranges; 2026 storage, wind and solar"},
    "S3": {"title": "Fingrid, Electricity System Vision 2040, final report, Oct 2025, tables 2–15", "url": "https://www.fingrid.fi/globalassets/dokumentit/fi/kantaverkko/kantaverkon-kehittaminen/sahkojarjestelmavisio-2025/fingrid-sahkojarjestelmavisio-2040.-loppuraportti-10_2025.pdf", "use": "2040 demand sectors and capacity by scenario; 14 TWh hydro reference"},
    "S4": {"title": "IEA Wind TCP, Finland annual report 2025", "url": "https://iea-wind.org/annual-report-2025-finland/", "use": "2025 wind capacity and 28.1% reported capacity factor"},
    "S5": {"title": "IRENA, Renewable Capacity Statistics 2026", "url": "https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2026/Mar/IRENA_DAT_RE_Capacity_Statistics_2026.pdf", "use": "2025 solar and hydro installed capacity"},
    "S6": {"title": "ENTSO-E/ENTSOG, TYNDP 2024 Scenarios Methodology Report, tables 7/8 and section 14", "url": "https://2024.entsos-tyndp-scenarios.eu/wp-content/uploads/2024/07/TYNDP_2024_Scenarios_Methodology_Report_240708.pdf", "use": "2030/2040/2050 fuels (EUR2022/GJ), carbon (EUR2022/tCO2)"},
    "S7": {"title": "World Bank, Pink Sheet, December 2026", "url": "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Pink-Sheet-December-2026.pdf", "use": "2025 and Nov 2026 commodity benchmark prices; not fitted history"},
    "S8": {"title": "European Commission, Carbon Market Report 2026", "url": "https://climate.ec.europa.eu/document/download/55aa1fb6-55a5-4ba7-b375-77ab6423980c_en?filename=com_2026_596_en.pdf", "use": "2025 EUA auction mean 73.43 EUR/tCO2"},
    "S9": {"title": "European Commission, Auctioning of allowances", "url": "https://climate.ec.europa.eu/areas-action/carbon-markets/eu-emissions-trading-system-eu-ets/auctioning-allowances_en", "use": "June–November 2026 EUA reference mean 82.75 EUR/tCO2"},
    "S10": {"title": "Statistics Finland, domestic fuels, table 12gb", "url": "https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/StatFin__ehi/12gb.px/", "use": "Forest chip price data source; initial 40 EUR/MWh is an estimate"},
    "S11": {"title": "Open-Meteo Historical Weather API (ERA5 reanalysis)", "url": "https://open-meteo.com/en/docs/historical-weather-api", "use": "hourly temperature, 100 m wind, irradiance, precipitation; free endpoint for noncommercial use"},
    "S12": {"title": "Copernicus Climate Data Store, ERA5 hourly time series", "url": "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries", "use": "underlying reanalysis, DOI 10.24381/1cf1ad76"},
    "S13": {"title": "Fingrid, Main Grid Development Plan 2026–2035, pp.45–47", "url": "https://www.fingrid.fi/globalassets/dokumentit/en/publications/main-grid-development-plan/fingrid_main-grid-development-plan-2026-2035.pdf", "use": "Aurora Line 2 in 2034, EstLink 3 and Fenno-Skan 3 in 2038; latter replaces 400 MW"},
    "S14": {"title": "Fingrid, commercial transfer capacity after Aurora Line", "url": "https://www.fingrid.fi/en/news/news/2024/the-transmission-capacity-between-finland-and-northern-sweden-will-increase-when-the-aurora-line-transmission-link-is-completed/", "use": "FI–SE1 reference 2000 MW both directions"},
    "S15": {"title": "Fingrid/Elering, EstLink 3 planning", "url": "https://www.fingrid.fi/en/news/news/2022/elering-and-fingrid-begin-planning-of-third-submarine-cable-connection-between-estonia-and-finland/", "use": "initial EstLink 3 capacity range 700–1000 MW"},
    "S16": {"title": "Fingrid, FI–NO4 trading capacity", "url": "https://www.fingrid.fi/en/news/news/2023/change-in-the-handling-of-transmission-capacity-between-finland-and-norway-from-early-2024/", "use": "approx. ±100 MW reference"},
    "S17": {"title": "World Bank, Guidebook for Economic and Financial Analysis of Regional Electricity Projects, table 6 (IPCC defaults)", "url": "https://ppp.worldbank.org/public-private-partnership/sites/ppp.worldbank.org/files/2022-04/Guidebook_for_Economic_and_Financial_Analysis_of_Regional_Electricity_Projects.pdf", "use": "CO2 emission factors, net calorific basis"},
    "S18": {"title": "Danish Energy Agency, Technology Data for Generation of Electricity and District Heating", "url": "https://ens.dk/en/analyses-and-statistics/technology-data-generation-electricity-and-district-heating", "use": "reference catalogue for future calibration; efficiencies/O&M below are engineering estimates"},
    "S19": {"title": "Finland, updated National Energy and Climate Plan 2024", "url": "https://webgate.ec.europa.eu/circabc-ewpp/d/d/workspace/SpacesStore/7c1d97c5-9a21-47b0-8f87-dc4a6d470a52/details", "use": "coal phase-out from May 2029, subject to exceptions"},
    "S20": {"title": "ENTSO-E TYNDP 2024 input datasets", "url": "https://2024.entsos-tyndp-scenarios.eu/download/", "use": "future improvements: PECD weather, hydro inflows, other Nordic zones, grid and capacities"},
    "S21": {"title": "ECB historical exchange rates", "url": "https://data.ecb.europa.eu/data/concepts/united-states-dollar", "use": "FX source for commodity price calibration; no actual FX conversion executed here"},
    "S22": {"title": "EEX EUA primary auction reports", "url": "https://www.eex.com/en/markets/environmentals/eu-ets1-eu-ets2-auctions/eu-ets1-auctions", "use": "future historical carbon parameter fitting"},
    "S23": {"title": "Eurostat HICP annual data", "url": "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_aind/default/table", "use": "reference for future inflation rebasing; factor below is provisional"},
}
"""
