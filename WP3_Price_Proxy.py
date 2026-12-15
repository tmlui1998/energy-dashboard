""" Finnish single-zone marginal-cost model; no live data"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import WP3_Trajectories as wp3

OUT = Path(__file__).parent / "wp3_output"
SOURCE = OUT / "wp3_dashboard.json"
TARGET = OUT / "wp3_market_proxy.json"
VERSION = 1
TECH = ["onshore_wind", "offshore_wind", "solar", "hydro", "nuclear", "biomass_chp", "gas_chp", "other_thermal", "imports"]
SCARCITY = 1000.0  # assumed shortage penalty, not an exchange price cap

def dispatch(row, weather, fuels):
    h = wp3.hourly_inputs(row, weather)
    n = len(h)
    load = h.load_mw.to_numpy(copy=True)
    load *= row.demand_total_twh * 1e6 / load.sum()
    month = h.index.month.to_numpy() - 1
    f = fuels.loc[row.year].iloc[month]
    carbon = f.carbon_eur_tco2_p50.to_numpy()

    def cost(tech, fuel):
        eta, emissions, vom, *_ = wp3.PLANT[tech]
        return (f[fuel + "_eur_mwh_th_p50"].to_numpy() + emissions*carbon)/eta + vom

    flat     = lambda x: np.full(n, x)
    hydro    = min(row.capacity_hydro_gw*1000*.97, row.hydro_energy_budget_twh_proxy*1e6/n)
    chp      = row.capacity_chp_gw*1000
    import_cap = .7*sum(row[f"capacity_{link}_mw"] for link in wp3.LINKS)
    gas      = cost("gas_ccgt", "gas")
    cap      = np.column_stack([h.available_onshore_wind_mw, 
                                h.available_offshore_wind_mw,
                                h.available_solar_mw, 
                                flat(hydro), 
                                flat(row.capacity_nuclear_gw*1000*.92),
                                flat(chp*.65*.94), 
                                flat(chp*.35*.95), 
                                flat(row.capacity_other_thermal_gw*1000*.95), 
                                flat(import_cap)])
    bid      = np.column_stack([flat(2), 
                                flat(2), 
                                flat(1), 
                                flat(3), 
                                cost("nuclear","nuclear_fuel"),
                                cost("biomass","biomass"), 
                                gas, 
                                cost("gas_ocgt","gas"), .
                                5*gas+15])
    order      = np.argsort(bid, axis=1, kind="stable")
    sorted_cap = np.take_along_axis(cap, order, axis=1)
    sorted_bid = np.take_along_axis(bid, order, axis=1)
    before     = np.cumsum(sorted_cap, axis=1)-sorted_cap
    dispatched = np.minimum(sorted_cap, np.maximum(0, load[:,None]-before))
    shortage   = np.maximum(0, load-cap.sum(axis=1))
    price      = np.max(np.where(dispatched>1e-8, sorted_bid, 0), axis=1)
    price      = np.where(shortage>1e-6, np.maximum(price, SCARCITY), price)
    original   = np.empty_like(dispatched)
    np.put_along_axis(original, order, dispatched, axis=1)
    assert np.allclose(original.sum(axis=1)+shortage, load)
    values     = {k:float(v) for k,v in zip(TECH, original.sum(axis=0)/1e6)}
    values.update(price        = float(price.mean()), 
                  unserved_twh = float(shortage.sum()/1e6),
                  shortage_hours_pct = float((shortage>1e-6).mean()*100), 
                  demand_twh   = float(load.sum()/1e6))
    return values

def main():
    source = json.loads(SOURCE.read_text())
    if TARGET.exists():
        prev = json.loads(TARGET.read_text())
        if prev.get("version")==VERSION and prev.get("wp3_issued_at_utc")==source["issued_at_utc"]:
            print("WP3 price proxy is current.")
            return
    weather = wp3.load_weather()
    fuels = pd.DataFrame(source["monthly_fuels"])
    fuels["year"] = pd.to_datetime(fuels.month_utc, utc=True).dt.year
    fuels = fuels.set_index("year").sort_values("month_utc")
    rows = []
    for item in source["annual"]:
        base = {k[:-4]:v for k,v in item.items() if k.endswith("_p50")}
        base["year"] = item["year"]
        sims = [dispatch(pd.Series(dict(base,weather_year=y)), weather, fuels) for y in source["weather_years"]]
        result = {k:round(float(np.mean([s[k] for s in sims])),5) for k in sims[0]}
        result.update(year=item["year"],scenario=item["scenario"],
                      price_low=round(min(s["price"] for s in sims),5),
                      price_high=round(max(s["price"] for s in sims),5))
        rows.append(result)
    payload = {"version":VERSION,"wp3_issued_at_utc":source["issued_at_utc"],"annual":rows,
              "assumptions":["Five historical weather analogues; median annual demand/capacity and monthly commodity inputs from WP3. Annual mean of hourly marginal costs; shaded range is min/max of five weather years, not a confidence interval.",
              "Engineering assumptions: nuclear availability 92%; hydro flat annual energy budget, max 97% capacity; CHP 65% biomass and 35% gas, using biomass and CCGT costs; other thermal gas OCGT; availability 94–95%.",
              "Imports offered at 0.5 × gas CCGT cost + €15/MWh, capped at 70% of aggregate interconnector capacity. No export or network clearing, storage, flexible demand, heat constraints, unit commitment or negative bids. Surplus generation is curtailed.",
              "Insufficient supply uses an assumed €1,000/MWh shortage penalty (or higher if marginal generation costs more). Not an exchange price cap, a validated forecast or an investment-grade market simulation. Coal and oil are commodity series, not explicitly dispatched.",
              "Real 2026 EUR, provisional conversion. Sources: WP3 S2/S3/S6/S11–S18. Proxy coefficients and assumptions are illustrative, not sourced market estimates."]}
    TARGET.write_text(json.dumps(payload,allow_nan=False))
    print("WP3 indicative prices and production:", len(rows), "scenario-years.")

if __name__=="__main__":
    main()
