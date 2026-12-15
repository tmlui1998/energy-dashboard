"""WP2: read WP1 and forecast Finnish electricity prices.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from WP1_Hourly import load_data, extend_history

HORIZON = 168                  # 7 days, hourly
MAX_BACKFILLS = 12  # safety limit: at most 84 additional days per run
SIMULATIONS = 1000
PRICE = "price_eur_mwh"
FEATURES = ["load_mw", "wind_mw", "hydro_mw", "nuclear_mw",
            "industrial_chp_mw", "net_import_mw"]
LAGS = [1, 2, 3, 24, 48, 168]

class MoreHistoryNeeded(RuntimeError):
    """The existing training data are too short or SARIMAX did not converge."""

def training_data(df):
    df = df.sort_index().asfreq("h")
    if PRICE not in df or df[PRICE].notna().sum() == 0:
        raise ValueError("No electricity prices available from WP1.")
    df = df.loc[:df[PRICE].last_valid_index()]
    missing = np.flatnonzero(df[PRICE].isna().to_numpy())
    if len(missing):
        df = df.iloc[missing[-1] + 1:]
    return df

def forecast(df, horizon=HORIZON, include_var=True):
    """Return hourly price forecasts and simulated price trajectories."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    from arch import arch_model
    from sklearn.linear_model import Lasso
    from sklearn.preprocessing import StandardScaler

    # Use ALL available contiguous hourly history, so each backfill enlarges training.
    df = training_data(df)
    if len(df) < 14 * 24:
        raise MoreHistoryNeeded("At least 14 complete days of price data required.")

    # Optional predictors: keep complete, nonconstant series only.
    x = df.reindex(columns=FEATURES).ffill(limit=3).dropna(axis=1)
    x = x.loc[:, x.std() > 1e-8]
    if x.empty:
        raise ValueError("SARIMAX requires at least one complete energy predictor.")
    y = df[PRICE]
    index = pd.date_range(df.index[-1] + pd.Timedelta(hours=1),
                          periods=horizon, freq="h", name="timestamp_utc")
    result = pd.DataFrame(index=index)

    print(f"Training SARIMAX on {len(df):,} hourly observations ({len(df) / 24:.1f} days).")

    # 1. Seasonal naive: repeat last week's prices.
    result["naive"] = np.resize(y.iloc[-168:].to_numpy(), horizon)

    # 2. SARIMAX: price level, daily seasonality, and external variables.
    # Future inputs use last-week persistence, not future actual observations.
    scaler = StandardScaler()
    x_train = scaler.fit_transform(x)
    x_future = np.resize(x_train[-168:], (horizon, x_train.shape[1]))
    sarimax = SARIMAX(y, 
                      exog  = x_train, 
                      order = (1, 0, 1),
                      seasonal_order = (1, 0, 0, 24), 
                      trend = "c").fit(disp = False, maxiter = 300)
    if not sarimax.mle_retvals.get("converged", False):
        raise MoreHistoryNeeded(f"SARIMAX did not converge: {sarimax.mle_retvals}")
    print("SARIMAX converged:", sarimax.mle_retvals.get("converged"))
    result["sarimax"] = np.asarray(sarimax.forecast(horizon, exog=x_future))

    # 3. EGARCH: uncertainty from SARIMAX residuals.
    errors = sarimax.resid.iloc[24:].dropna()
    scale = errors.std()
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("EGARCH requires variable price residuals.")
    egarch = arch_model(errors / scale, 
                        mean = "Zero", 
                        vol = "EGARCH",
                        p = 1, 
                        o = 1, 
                        q = 1, 
                        dist = "t", rescale = False).fit(disp = "off")
    if egarch.convergence_flag != 0:
        print("Warning: EGARCH fit did not converge.")
    rng = np.random.default_rng(42)
    nu = egarch.params["nu"]
    shocks_rng = lambda size: rng.standard_t(nu, size=size) * np.sqrt((nu-2)/nu)
    simulation = egarch.forecast(horizon = horizon, 
                                 method  = "simulation",
                                 simulations = SIMULATIONS, 
                                 rng     = shocks_rng)
    shocks = simulation.simulations.residuals[-1] * scale
    impulse = np.asarray(sarimax.impulse_responses(steps=horizon-1)).ravel()[:horizon]
    # Propagate each simulated innovation through the SARIMAX dynamics.
    paths = result.sarimax.to_numpy() + np.array([
        np.convolve(s, impulse)[:horizon] for s in shocks
    ])
    if not np.isfinite(paths).all():
        raise ValueError("EGARCH generated non-finite paths; inspect the fit.")
    result[["p05", "p50", "p95"]] = np.quantile(paths, [0.05, 0.5, 0.95], axis=0).T
    result["volatility"] = np.sqrt(simulation.residual_variance.iloc[-1].to_numpy()) * scale
    result["prob_negative"] = (paths < 0).mean(axis=0)

    if not include_var:
        return result.drop(columns="naive"), None, paths

    # 4. LASSO-VAR: jointly predict price and energy-system variables.
    z = pd.concat([y, x], axis=1)
    scaler = StandardScaler()
    values = scaler.fit_transform(z)
    lag = max(LAGS)
    X = np.column_stack([values[lag-k:len(values)-k] for k in LAGS])
    models = [Lasso(alpha=0.02, max_iter=10000).fit(X, values[lag:, i])
              for i in range(values.shape[1])]
    history = list(values)
    future = []
    for _ in range(horizon):
        row = np.concatenate([history[-k] for k in LAGS]).reshape(1, -1)
        prediction = np.array([m.predict(row)[0] for m in models])
        history.append(prediction)
        future.append(prediction)
    var = pd.DataFrame(scaler.inverse_transform(future), index=index, columns=z.columns)
    result["lasso_var"] = var[PRICE]
    result["ensemble"] = (result.sarimax + result.lasso_var) / 2
    return result, var, paths


def fit_with_more_history(df, horizon=HORIZON, include_var=True):
    """Try the same SARIMAX; append one older week only when necessary."""
    for attempt in range(MAX_BACKFILLS + 1):
        try:
            return forecast(df, horizon, include_var=include_var)
        except MoreHistoryNeeded as error:
            if attempt == MAX_BACKFILLS:
                raise RuntimeError(f"Still unable to fit after {MAX_BACKFILLS} extra weeks.") from error
            previous_rows = len(training_data(df))
            print(f"{error}\nAdding 7 older days (attempt {attempt + 1}/{MAX_BACKFILLS}).")
            df = extend_history(df, days=7)
            if len(training_data(df)) <= previous_rows:
                raise RuntimeError("The added week did not extend uninterrupted price history. "
                                   "Check missing prices in the existing CSV.") from error


def walk_forward(df, days=7, horizon=24):
    errors = []
    end = df[PRICE].last_valid_index()
    for day in range(days, 0, -1):
        origin = end - pd.Timedelta(hours=horizon + 24*(day-1))
        prediction, _, _ = forecast(df.loc[:origin], horizon)
        actual = df[PRICE].reindex(prediction.index)
        errors.append(prediction[["naive", "sarimax", "lasso_var", "ensemble"]].sub(actual, axis=0))
    errors = pd.concat(errors)
    return pd.DataFrame({"MAE": errors.abs().mean(),
                         "RMSE": np.sqrt(errors.pow(2).mean())})


if __name__ == "__main__":
    df = load_data()  # WP1 manages downloads and the hourly saved CSV.
    predictions, market_forecasts, paths = fit_with_more_history(df)
    print(predictions.head(24).round(2).to_string())
    output = Path(__file__).parent
    predictions.to_csv(output / "wp2_forecast.csv")
    market_forecasts.to_csv(output / "wp2_market.csv")
    np.save(output / "wp2_paths.npy", paths)
    payload = {
        "issued_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "forecast_origin_utc": (predictions.index[0]-pd.Timedelta(hours=1)).isoformat(),
        "zone": "FI",
        "forecast": json.loads(predictions.reset_index().to_json(orient="records", date_format="iso")),
        "note": "EGARCH intervals are conditional SARIMAX intervals; inputs use last-week persistence."
    }
    (output / "dashboard_wp2.json").write_text(json.dumps(payload, indent=2))
