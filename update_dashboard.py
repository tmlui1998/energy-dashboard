"""Build only the public dashboard JSON; invoke the existing WP1/WP2 scripts."""
import os
import json
from pathlib import Path
import pandas as pd
import WP1_Hourly as wp1
import WP2_Simple as wp2

DATA = Path(__file__).parent / "dashboard" / "data"
DATA.mkdir(parents=True, exist_ok=True)
PRICES = os.getenv("ENABLE_PRICE_DATA", "").lower() == "true"

def write(name, payload):
    target = DATA / name
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, allow_nan=False, ensure_ascii=False))
    temp.replace(target)

def records(df):
    return json.loads(df.reset_index().to_json(orient="records", date_format="iso"))

def now():
    return pd.Timestamp.now(tz="UTC").isoformat()

def main():
    status = {"checked_at_utc": now(), "wp1": "pending", "wp2": "pending"}
    if not PRICES:
        (DATA / "wp2.json").unlink(missing_ok=True)
    if not os.getenv("FINGRID_API_KEY"):
        status.update(wp1="FINGRID_API_KEY missing", wp2="Waiting for live data")
        write("status.json", status)
        return
    if not PRICES:
        # Keep operational data running independently until price-data rights are confirmed.
        wp1.spot_price = lambda start, end: pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    try:
        # A restored file can have a fresh mtime even though its final observation is old.
        if wp1.DATA_FILE.exists():
            os.utime(wp1.DATA_FILE, (0, 0))
        df = wp1.load_data()
        # If switching pricing off, remove old public price outputs and cached raw price.
        if not PRICES:
            df["price_eur_mwh"] = float("nan")
            wp1.save_data(df)
        fields = [c for c in df.columns if c != "price_eur_mwh" or PRICES]
        latest = {}
        for c in fields:
            s = df[c].dropna()
            if len(s):
                latest[c] = {"value": float(s.iloc[-1]), "timestamp_utc": s.index[-1].isoformat()}
        write("wp1.json", {"issued_at_utc": now(), "zone": "FI", "latest": latest,
                           "history": records(df[fields].tail(168)),
                           "note": "Hourly averages. Net imports estimated from load minus generation; each observation has its own timestamp."})
        status["wp1"] = "Updated" if latest else "No observations"
        if not PRICES:
            (DATA / "wp2.json").unlink(missing_ok=True)
            status["wp2"] = "Disabled until price data publication rights are confirmed"
        else:
            # First enabled run may have an operational-only historical cache.
            if not df["price_eur_mwh"].notna().any():
                df["price_eur_mwh"] = wp1.spot_price(df.index.min(), df.index.max()+pd.Timedelta(hours=1))  # align to existing index
                wp1.save_data(df)
            predictions, _, _ = wp2.fit_with_more_history(df, include_var=False)
            history_index = pd.date_range(end=predictions.index[0]-pd.Timedelta(hours=1), periods=168, freq="h", name="timestamp_utc")
            history = df["price_eur_mwh"].reindex(history_index).to_frame()
            write("wp2.json", {"issued_at_utc": now(), "zone": "FI",
                               "forecast_origin_utc": (predictions.index[0]-pd.Timedelta(hours=1)).isoformat(),
                               "history": records(history),
                               "forecast": records(predictions[["sarimax","p05","p50","p95"]]),
                               "note": "P05–P95: conditional SARIMAX + EGARCH interval; future external predictors use weekly persistence."})
            status["wp2"] = "Updated"
    except Exception as exc:
        # Do not publish fake forecasts; retain the last successful cached JSON.
        print(type(exc).__name__, str(exc))
        if status["wp1"] == "pending":
            status["wp1"] = f"Update failed: {type(exc).__name__}"
        status["wp2"] = f"Update failed: {type(exc).__name__}"
    finally:
        if not PRICES:
            (DATA / "wp2.json").unlink(missing_ok=True)
        status["checked_at_utc"] = now()
        write("status.json", status)

if __name__ == "__main__":
    main()
