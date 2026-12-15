"""WP1: download and save Finnish energy data; refresh hourly.
"""
import os
import json
import time
from getpass import getpass
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import pandas as pd

# Change the dates for a longer history (UTC).
DATA_FILE = Path(__file__).with_name("wp1_hourly.csv")
HISTORY_DAYS = 90  # only used when no CSV exists
BACKFILL_DAYS = 7
_api_key = None
DATASETS = {
    "load_mw"        : 124,
    "generation_mw"  : 74,
    "wind_mw"        : 75,
    "nuclear_mw"     : 188,
    "hydro_mw"       : 191,
    "industrial_chp_mw": 202,
    "flow_fi_se1_mw" : 60,  # signed flow, positive = export from FI
    "flow_fi_se3_mw" : 61,
    "flow_fi_ee_mw"  : 55,
}


def get_json(url, params, headers=None):
    request = Request(url + "?" + urlencode(params), headers = headers or {})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fingrid(dataset, key, start, end):
    """Download one dataset, in seven-day chunks."""
    parts = []
    while start < end:
        stop = min(start + pd.Timedelta(days=7), end)
        time.sleep(2.1)  # Fingrid permits one request every two seconds.
        try:
            data = get_json(
                f"https://data.fingrid.fi/api/datasets/{dataset}/data",
                {"startTime": start.isoformat(), 
                 "endTime"  : stop.isoformat(),
                 "pageSize": 10000},
                {"x-api-key": key},
            )
            rows = data["data"] if isinstance(data, dict) else data
            if rows:
                df = pd.DataFrame(rows)
                df["startTime"] = pd.to_datetime(df["startTime"], utc=True)
                df = df[(df.startTime >= start) & (df.startTime < stop)]
                parts.append(df.set_index("startTime")["value"])
        except Exception as error:
            print(f"  Dataset {dataset} unavailable {start.date()}–{stop.date()}: {type(error).__name__}")
        start = stop
    if not parts:
        return pd.Series(dtype = float, index = pd.DatetimeIndex([], tz = "UTC"))
    series = pd.to_numeric(pd.concat(parts), errors="coerce")
    series = series[~series.index.duplicated(keep="last")].sort_index()
    return series.resample("h").mean()

def spot_price(start, end):
    """Finnish day-ahead prices (EUR/MWh, no VAT).
    Download in monthly chunks for a full year's history.
    """
    parts = []
    while start < end:
        stop = min(start + pd.Timedelta(days=30), end)
        try:
            data = get_json("https://sahkotin.fi/prices", 
                            {"start": start.isoformat(), 
                             "end"  : stop.isoformat(), 
                             "quarter": ""})
            df = pd.DataFrame(data["prices"])
            if not df.empty:
                df["date"] = pd.to_datetime(df["date"], utc=True)
                df = df[(df.date >= start) & (df.date < stop)]
                parts.append(pd.to_numeric(df.set_index("date")["value"]))
        except Exception as error:
            print(f"  Price data unavailable {start.date()}–{stop.date()}: {type(error).__name__}")
        start = stop
    if not parts:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    prices = pd.concat(parts).sort_index()
    return prices[~prices.index.duplicated(keep="last")].resample("h").mean()

def weather(start, end):
    """Historical weather reanalysis at Tampere, a representative point.
    Archive has a delay; recent unavailable hours remain missing.
    """
    archive_end = min(end, pd.Timestamp.now(tz="UTC").normalize()
                      - pd.Timedelta(days=6))
    if archive_end <= start:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    data = get_json("https://archive-api.open-meteo.com/v1/archive", 
                    {"latitude" : 61.50, 
                     "longitude": 23.76, 
                     "timezone" : "GMT",
                     "start_date": start.date().isoformat(),
                     "end_date" : (archive_end - pd.Timedelta(seconds=1)).date().isoformat(),
                     "hourly"   : "temperature_2m,wind_speed_10m,shortwave_radiation",
                     "wind_speed_unit": "ms",})
    df = pd.DataFrame(data["hourly"]).set_index("time")
    df.index = pd.to_datetime(df.index, utc=True)
    return df.rename(columns={"temperature_2m": "temperature_c",
                              "wind_speed_10m": "wind_speed_ms",
                              "shortwave_radiation": "solar_radiation_wm2"})


def download_data(start, end, key=None):
    """Return one hourly pandas DataFrame. No forecasting or imputation.
    """
    key = key or os.getenv("FINGRID_API_KEY") or getpass("Fingrid API key: ")
    df = pd.DataFrame(index=pd.date_range(start, end, freq="h", inclusive="left"))
    df.index.name = "timestamp_utc"

    for name, dataset in DATASETS.items():
        print(f"Downloading {name} ...")
        try:
            df[name] = fingrid(dataset, key, start, end)
        except Exception as error:
            print(f"  {name} unavailable: {type(error).__name__}")
            df[name] = float("nan")

    try:
        df["price_eur_mwh"] = spot_price(start, end)
    except Exception as error:
        print(f"Spot price unavailable: {type(error).__name__}")
        df["price_eur_mwh"] = float("nan")

    try:
        df = df.join(weather(start, end))
    except Exception as error:
        print(f"Weather unavailable: {type(error).__name__}")

    for column in ["temperature_c", "wind_speed_ms", "solar_radiation_wm2"]:
        if column not in df:
            df[column] = float("nan")

    # Net import > 0; net export < 0, derived from power balance.
    df["net_import_mw"] = df["load_mw"] - df["generation_mw"]
    return df


def api_key():
    """Ask for the key once per Python process, never save it to disk."""
    global _api_key
    if not _api_key:
        _api_key = os.getenv("FINGRID_API_KEY") or getpass("Fingrid API key: ")
    return _api_key

def save_data(df):
    df = df.sort_index()
    df.index.name = "timestamp_utc"
    temporary = DATA_FILE.with_suffix(".tmp")
    df.to_csv(temporary)
    temporary.replace(DATA_FILE)
    return df

def load_data():
    """Read existing CSV; at most hourly, download only new timestamps."""
    end = pd.Timestamp.now(tz="UTC").floor("h")
    if DATA_FILE.exists():
        df = pd.read_csv(DATA_FILE, index_col="timestamp_utc", parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        if not df.empty:
            start = df.index.max() + pd.Timedelta(hours=1)
            if time.time() - DATA_FILE.stat().st_mtime < 3600 or start >= end:
                print("WP1: using saved CSV.")
                return df
            print(f"WP1: downloading missing new hours {start} to {end}.")
            new = download_data(start, end, key=api_key())
            if not new.notna().any().any():
                print("WP1: no new data; retaining CSV.")
                DATA_FILE.touch()
                return df
            return save_data(new.combine_first(df))

    # No CSV exists: initial download only.
    start = end - pd.Timedelta(days=HISTORY_DAYS)
    print(f"WP1: initial download {start} to {end}.")
    df = download_data(start, end, key=api_key())
    if not df.notna().any().any():
        raise RuntimeError("No data downloaded; check API access.")
    return save_data(df)


def extend_history(df, days=BACKFILL_DAYS):
    """Download only the seven days immediately before the existing CSV."""
    stop = df.index.min()
    start = stop - pd.Timedelta(days=days)
    print(f"WP1: backfill {start} to {stop} (end exclusive).")
    new = download_data(start, stop, key=api_key())
    if "price_eur_mwh" not in new or new["price_eur_mwh"].notna().sum() == 0:
        raise RuntimeError("Backfill returned no new electricity prices; CSV unchanged.")
    # Never replace already stored data when extending the past.
    result = save_data(df.combine_first(new))
    print(f"WP1: added {new['price_eur_mwh'].count()} hourly price observations.")
    return result


if __name__ == "__main__":
    df = load_data()
    print(df.tail(10))
    print("Saved:", DATA_FILE)
