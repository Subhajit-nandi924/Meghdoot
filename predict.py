"""
RainCast AI - Rainfall Prediction Inference & Feature Engineering Module
Shares identical feature engineering with train_model.py, checks that live API
inputs match trained model expectations, and avoids arbitrary default values.
"""

import math
import os
import joblib
import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "rainfall_model.pkl")

_MODEL_BUNDLE = None

# Exact feature columns shared between training and live inference
LIVE_NUMERIC_FEATURES = [
    "temperature",
    "humidity",
    "pressure",
    "wind_speed",
    "cloud_coverage",
    "dew_point",
    "dew_point_spread",
    "humidity_cloud_index",
    "wind_sin",
    "wind_cos",
    "month_sin",
    "month_cos",
    "hour_sin",
    "hour_cos",
    "latitude",
    "longitude",
]

HISTORY_NUMERIC_FEATURES = LIVE_NUMERIC_FEATURES + [
    "previous_rainfall",
    "prev_24h_rainfall",
    "has_recent_rain",
]

CATEGORICAL_FEATURES = ["wind_direction", "season"]


def engineer_features(df, include_history=False):
    """
    Create physically meaningful, time-aligned weather features from raw measurements.
    Used identically by train_model.py and live inference in predict.py.
    """
    data = df.copy()

    temp = pd.to_numeric(data["temperature"], errors="coerce")
    humidity = pd.to_numeric(data["humidity"], errors="coerce")
    cloud = pd.to_numeric(data["cloud_coverage"], errors="coerce")
    dew = pd.to_numeric(data["dew_point"], errors="coerce")
    wind_speed = pd.to_numeric(data["wind_speed"], errors="coerce")
    wind_deg = pd.to_numeric(data.get("wind_direction_deg"), errors="coerce")
    month = pd.to_numeric(data["month"], errors="coerce")
    hour = pd.to_numeric(data["hour"], errors="coerce")

    # Atmospheric moisture & cloud interaction features
    data["dew_point_spread"] = (temp - dew).round(3)
    data["humidity_cloud_index"] = ((humidity * cloud) / 100.0).round(3)

    # Cyclical wind vector encoding (calm wind = 0 km/h naturally has zero vector)
    wind_rad = np.deg2rad(wind_deg)
    data["wind_sin"] = np.where(wind_deg.notna(), np.sin(wind_rad), np.where(wind_speed == 0, 0.0, np.nan))
    data["wind_cos"] = np.where(wind_deg.notna(), np.cos(wind_rad), np.where(wind_speed == 0, 0.0, np.nan))

    # Cyclical seasonal & diurnal encoding
    data["month_sin"] = np.sin(2.0 * np.pi * month / 12.0)
    data["month_cos"] = np.cos(2.0 * np.pi * month / 12.0)
    data["hour_sin"] = np.sin(2.0 * np.pi * hour / 24.0)
    data["hour_cos"] = np.cos(2.0 * np.pi * hour / 24.0)

    if include_history:
        prev_6h = pd.to_numeric(data.get("previous_rainfall"), errors="coerce")
        prev_24h = pd.to_numeric(data.get("prev_24h_rainfall"), errors="coerce")
        data["previous_rainfall"] = prev_6h
        data["prev_24h_rainfall"] = prev_24h
        data["has_recent_rain"] = np.where(prev_6h.notna(), (prev_6h > 0).astype(float), np.nan)
        feature_cols = HISTORY_NUMERIC_FEATURES + CATEGORICAL_FEATURES
    else:
        feature_cols = LIVE_NUMERIC_FEATURES + CATEGORICAL_FEATURES

    return data[feature_cols]


def load_model_bundle():
    """Load the saved Joblib model bundle once and cache it in memory."""
    global _MODEL_BUNDLE
    if _MODEL_BUNDLE is None:
        if not os.path.exists(MODEL_PATH):
            raise FileNotFoundError(
                f"Trained model not found at {MODEL_PATH}. Run 'python train_model.py' first."
            )
        _MODEL_BUNDLE = joblib.load(MODEL_PATH)
    return _MODEL_BUNDLE


def reload_model_bundle():
    """Clear cached bundle so newly trained models take effect immediately."""
    global _MODEL_BUNDLE
    _MODEL_BUNDLE = None
    return load_model_bundle()


def calculate_dew_point_magnus(temperature_c, humidity_pct):
    """
    Calculate dew point temperature (C) from air temperature (C) and relative
    humidity (%) using the standard Magnus-Tetens meteorological formula.
    """
    if temperature_c is None or humidity_pct is None or humidity_pct <= 0:
        return None
    a = 17.625
    b = 243.04
    gamma = math.log(float(humidity_pct) / 100.0) + (a * float(temperature_c)) / (b + float(temperature_c))
    dew_point = (b * gamma) / (a - gamma)
    return round(dew_point, 2)


def _build_explanation(features, probability_pct, prediction_label, threshold_used, derived_notes, unavailable_notes):
    """Generate a clear, beginner-friendly explanation of the calibrated ML prediction."""
    reasons = []
    humidity = features.get("humidity")
    cloud_cover = features.get("cloud_coverage")
    pressure = features.get("pressure")
    temp = features.get("temperature")
    dew_point = features.get("dew_point")
    season = features.get("season")

    if humidity is not None:
        if humidity >= 80:
            reasons.append(f"very high humidity ({humidity}%)")
        elif humidity >= 65:
            reasons.append(f"elevated humidity ({humidity}%)")
        else:
            reasons.append(f"relatively low humidity ({humidity}%)")

    if cloud_cover is not None:
        if cloud_cover >= 70:
            reasons.append(f"heavy cloud cover ({cloud_cover}%)")
        elif cloud_cover >= 40:
            reasons.append(f"moderate cloud cover ({cloud_cover}%)")
        else:
            reasons.append(f"mostly clear skies ({cloud_cover}% cloud cover)")

    if temp is not None and dew_point is not None:
        spread = round(temp - dew_point, 1)
        if spread <= 3.0:
            reasons.append(f"small temperature-dew point spread ({spread}°C, near saturation)")
        elif spread >= 10.0:
            reasons.append(f"wide temperature-dew point spread ({spread}°C, dry air)")

    if pressure is not None:
        if pressure <= 1005:
            reasons.append(f"lower atmospheric pressure ({pressure} hPa)")
        elif pressure >= 1015:
            reasons.append(f"higher atmospheric pressure ({pressure} hPa)")

    if season:
        reasons.append(f"{season} seasonal pattern")

    summary = (
        f"Based on current atmospheric readings ({', '.join(reasons)}), "
        f"the calibrated model estimates a {probability_pct}% probability of rainfall "
        f"({prediction_label} at validated threshold {round(threshold_used * 100, 1)}%). "
        "Note: This reflects model confidence from current conditions, not a guaranteed weather outcome."
    )

    if derived_notes or unavailable_notes:
        notes = []
        if derived_notes:
            notes.append("Derived feature: " + "; ".join(derived_notes))
        if unavailable_notes:
            notes.append("Note: " + "; ".join(unavailable_notes))
        summary = f"{summary} {' '.join(notes)}"

    return summary


def predict_rainfall(weather_data):
    """
    Predict rainfall likelihood ('Rain Likely' / 'No Rain Likely') and calibrated probability (%)
    after verifying that required live API features match the trained model's expectations.
    """
    bundle = load_model_bundle()

    temperature = weather_data.get("temperature")
    humidity = weather_data.get("humidity")
    pressure = weather_data.get("pressure")
    wind_speed = weather_data.get("wind_speed")
    wind_deg = weather_data.get("wind_deg")
    wind_direction = weather_data.get("wind_direction")
    cloud_coverage = weather_data.get("cloud_coverage")
    dew_point = weather_data.get("dew_point")
    previous_rainfall = weather_data.get("previous_rainfall")
    prev_24h_rainfall = weather_data.get("prev_24h_rainfall")
    season = weather_data.get("season")
    month = weather_data.get("month")
    hour = weather_data.get("hour")
    coords = weather_data.get("coordinates") or {}
    latitude = weather_data.get("latitude", coords.get("lat"))
    longitude = weather_data.get("longitude", coords.get("lon"))

    derived_notes = []
    unavailable_notes = []

    # Check required live sensor features rather than passing arbitrary guesses
    required_live = [
        ("temperature", temperature),
        ("humidity", humidity),
        ("pressure", pressure),
        ("wind_speed", wind_speed),
        ("cloud_coverage", cloud_coverage),
        ("latitude", latitude),
        ("longitude", longitude),
        ("month", month),
        ("hour", hour),
        ("season", season),
    ]
    missing_required = [name for name, val in required_live if val is None]
    if missing_required:
        raise ValueError(
            "Unable to run reliable ML rainfall prediction because required weather inputs "
            f"were unavailable from the API: {', '.join(missing_required)}."
        )

    # Derive dew point thermodynamically via Magnus-Tetens when omitted by API
    if dew_point is None:
        dew_point = calculate_dew_point_magnus(temperature, humidity)
        if dew_point is not None:
            derived_notes.append(
                f"dew point ({dew_point}°C) calculated via Magnus-Tetens formula from temperature & humidity"
            )
        else:
            raise ValueError(
                "Unable to compute dew point from invalid humidity/temperature values."
            )

    if wind_direction is None:
        unavailable_notes.append("wind_direction omitted by API (calm/variable wind)")

    # Use full history model ONLY if recent rainfall history is genuinely provided
    has_full_history = previous_rainfall is not None and prev_24h_rainfall is not None
    if has_full_history:
        pipeline = bundle["model"]
        threshold = float(bundle.get("full_threshold", 0.5))
        expected_features = bundle["full_features"]
        model_variant = f"{bundle['best_full_model_name']} (Full History Model)"
    else:
        pipeline = bundle["fallback_model"]
        threshold = float(bundle.get("live_threshold", 0.5))
        expected_features = bundle["live_features"]
        model_variant = f"{bundle['best_live_model_name']} (Calibrated Live-API Model)"
        unavailable_notes.append(
            "recent 6h/24h rainfall history unavailable from live current-weather API; "
            "using Live-API model trained strictly without rainfall history"
        )

    raw_row = pd.DataFrame([{
        "temperature": temperature,
        "humidity": humidity,
        "pressure": pressure,
        "wind_speed": wind_speed,
        "wind_direction_deg": wind_deg,
        "wind_direction": wind_direction,
        "cloud_coverage": cloud_coverage,
        "dew_point": dew_point,
        "latitude": latitude,
        "longitude": longitude,
        "month": month,
        "hour": hour,
        "season": season,
        "previous_rainfall": previous_rainfall,
        "prev_24h_rainfall": prev_24h_rainfall,
    }])

    input_df = engineer_features(raw_row, include_history=has_full_history)
    if list(input_df.columns) != list(expected_features):
        raise ValueError(
            "Model input feature schema mismatch detected between live inputs and trained pipeline."
        )

    rain_prob = float(pipeline.predict_proba(input_df)[0][1])
    rain_prob_pct = round(rain_prob * 100.0, 1)
    pred_class = int(rain_prob >= threshold)
    prediction_label = "Rain Likely" if pred_class == 1 else "No Rain Likely"

    explanation = _build_explanation(
        {
            "temperature": temperature,
            "humidity": humidity,
            "pressure": pressure,
            "cloud_coverage": cloud_coverage,
            "dew_point": dew_point,
            "season": season,
        },
        rain_prob_pct,
        prediction_label,
        threshold,
        derived_notes,
        unavailable_notes,
    )

    return {
        "prediction": prediction_label,
        "is_rain_likely": bool(pred_class == 1),
        "probability": rain_prob_pct,
        "threshold_pct": round(threshold * 100.0, 1),
        "dew_point_used": dew_point,
        "model_used": model_variant,
        "explanation": explanation,
        "derived_features": derived_notes,
        "unavailable_features": unavailable_notes,
    }
