"""
RainCast AI - Flask Web Application
Provides web pages (Home/Weather, Forecast, Rain Alert, About Us) and JSON APIs
for live Indian weather, official forecasts, rain alerts, and ML rainfall prediction.
"""

import os
import sqlite3
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from imd import get_imd_information
from predict import predict_rainfall
from rainfall_logging import (
    get_prediction_metrics,
    is_enabled as rainfall_logging_enabled,
    record_observation,
    record_prediction,
)
from weather import (
    POPULAR_INDIAN_CITIES,
    WeatherAPIError,
    get_current_weather,
    get_weather_forecast,
    suggest_indian_locations,
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "raincast_ai_dev_secret")
app.config["TEMPLATES_AUTO_RELOAD"] = True


def track_prediction(weather_data, prediction):
    """Optionally store a prediction and reconcile older predictions with this observation."""
    if not rainfall_logging_enabled():
        return {"enabled": False, "prediction_id": None, "resolved_count": 0}
    resolved_count = record_observation(weather_data)
    prediction_id = record_prediction(weather_data, prediction)
    return {
        "enabled": True,
        "prediction_id": prediction_id,
        "resolved_count": resolved_count,
    }


def build_rain_alert_summary(weather_data, forecast_data):
    """
    Build a forecast-based Rain Alert strictly from actual weather provider forecast data.
    Never uses current-weather ML classification as a future forecast alert.
    """
    all_items = forecast_data.get("items") or []
    upcoming_slots = all_items[:8]  # Next 24 hours (8 x 3-hour intervals)

    if len(upcoming_slots) >= 2:
        forecast_period = f"{upcoming_slots[0]['date_time']} to {upcoming_slots[-1]['date_time']}"
    elif len(upcoming_slots) == 1:
        forecast_period = upcoming_slots[0]["date_time"]
    else:
        forecast_period = "Upcoming 24 hours (forecast period unavailable)"

    probs = [
        slot["rain_probability_pct"]
        for slot in upcoming_slots
        if slot.get("rain_probability_pct") is not None
    ]
    forecast_rain_mm = [
        slot["rain_3h_mm"]
        for slot in upcoming_slots
        if slot.get("rain_3h_mm") is not None
    ]

    current_rain_mm = weather_data.get("actual_rain_1h_mm")

    if forecast_rain_mm:
        rainfall_mm = round(sum(forecast_rain_mm), 2)
        rainfall_available = True
        rainfall_note = f"{rainfall_mm} mm forecasted across the upcoming {len(upcoming_slots) * 3}-hour window."
    elif current_rain_mm is not None:
        rainfall_mm = round(float(current_rain_mm), 2)
        rainfall_available = True
        rainfall_note = f"{rainfall_mm} mm reported in current weather observation (last 1 hour)."
    else:
        rainfall_mm = None
        rainfall_available = False
        rainfall_note = "Rainfall information is currently unavailable."

    if not probs:
        alert_status = "No Rain Expected" if rainfall_mm == 0 else "Rainfall information is currently unavailable."
        alert_level = "unavailable"
        peak_probability = None
        alert_message = "Rainfall information is currently unavailable."
    else:
        peak_probability = max(probs)
        if peak_probability >= 70:
            alert_status = "High Rain Probability"
            alert_level = "high"
            alert_message = (
                "Rain is likely during the upcoming forecast period. Consider carrying an umbrella. "
                "(Based on provider forecast; not a guarantee.)"
            )
        elif peak_probability >= 40:
            alert_status = "Moderate Rain Probability"
            alert_level = "moderate"
            alert_message = (
                "Moderate chance of rain during the upcoming forecast period. Keep an umbrella handy. "
                "(Based on provider forecast; not a guarantee.)"
            )
        elif peak_probability >= 10:
            alert_status = "Low Rain Probability"
            alert_level = "low"
            alert_message = (
                "Low chance of rain during the upcoming forecast period. Brief light showers are possible. "
                "(Based on provider forecast; not a guarantee.)"
            )
        else:
            alert_status = "No Rain Expected"
            alert_level = "none"
            alert_message = (
                "No rain is expected during this forecast period based on available forecast data. "
                "(Weather forecasts are estimates, not guarantees.)"
            )

    return {
        "city": forecast_data.get("city", weather_data.get("city")),
        "country": "IN",
        "alert_status": alert_status,
        "alert_level": alert_level,
        "alert_message": alert_message,
        "rain_probability_pct": peak_probability,
        "rainfall_mm": rainfall_mm,
        "rainfall_available": rainfall_available,
        "rainfall_note": rainfall_note,
        "forecast_period": forecast_period,
        "forecast_source": forecast_data.get("data_source"),
        "upcoming_slots": upcoming_slots,
    }


# ---------------------------------------------------------------------------
# Web Page Routes (Home, Forecast, Rain Alert, About Us)
# ---------------------------------------------------------------------------

@app.route("/")
@app.route("/weather")
def home():
    """Render the Home & Live Weather + ML Prediction page."""
    selected_city = request.args.get("city", "").strip()
    return render_template(
        "index.html",
        cities=POPULAR_INDIAN_CITIES,
        selected_city=selected_city,
        active_page="home",
    )


@app.route("/forecast")
def forecast_page():
    """Render the 5-day / 3-hour Indian Weather Forecast page."""
    selected_city = request.args.get("city", "").strip()
    return render_template(
        "forecast.html",
        cities=POPULAR_INDIAN_CITIES,
        selected_city=selected_city,
        active_page="forecast",
    )


@app.route("/rain-alert")
def rain_alert_page():
    """Render the Rain Alert page."""
    selected_city = request.args.get("city", "").strip()
    return render_template(
        "rain_alert.html",
        cities=POPULAR_INDIAN_CITIES,
        selected_city=selected_city,
        active_page="rain_alert",
    )


@app.route("/about")
def about_page():
    """Render the About Us page."""
    return render_template(
        "about.html",
        active_page="about",
    )


# ---------------------------------------------------------------------------
# JSON API Endpoints
# ---------------------------------------------------------------------------

@app.route("/api/suggest", methods=["GET"])
def api_suggest():
    """Suggest matching Indian cities, towns, and localities as the user types."""
    query = request.args.get("q", "")
    suggestions = suggest_indian_locations(query)
    return jsonify({"status": "ok", "suggestions": suggestions})


@app.route("/api/weather", methods=["GET"])
def api_current_weather():
    """Fetch current weather for an Indian city or coordinates."""
    city = request.args.get("city", "")
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    try:
        weather_data = get_current_weather(city, lat=lat, lon=lon)
        return jsonify({"status": "ok", "weather": weather_data})
    except WeatherAPIError as exc:
        return jsonify({"status": "error", "error": exc.message}), exc.status_code


@app.route("/api/forecast", methods=["GET"])
def api_forecast():
    """Fetch 5-day / 3-hour forecast for an Indian city or coordinates."""
    city = request.args.get("city", "")
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    try:
        forecast_data = get_weather_forecast(city, lat=lat, lon=lon)
        return jsonify({"status": "ok", "forecast": forecast_data})
    except WeatherAPIError as exc:
        return jsonify({"status": "error", "error": exc.message}), exc.status_code


@app.route("/api/rain-alert", methods=["GET"])
def api_rain_alert():
    """Fetch current weather, forecast-based rain alert, and separate ML current-condition reference."""
    city = request.args.get("city", "")
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    try:
        weather_data = get_current_weather(city, lat=lat, lon=lon)
        forecast_data = get_weather_forecast(city, lat=lat, lon=lon)
        alert_summary = build_rain_alert_summary(weather_data, forecast_data)
        ml_reference = predict_rainfall(weather_data)
        tracking = track_prediction(weather_data, ml_reference)
        imd_information = get_imd_information(weather_data)
        return jsonify({
            "status": "ok",
            "weather": weather_data,
            "rain_alert": alert_summary,
            "ml_prediction": ml_reference,
            "imd": imd_information,
            "prediction_tracking": tracking,
        })
    except WeatherAPIError as exc:
        return jsonify({"status": "error", "error": exc.message}), exc.status_code
    except ValueError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 400
    except FileNotFoundError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500
    except (OSError, sqlite3.Error) as exc:
        return jsonify({"status": "error", "error": f"Prediction logging failed: {exc}"}), 503


@app.route("/api/predict", methods=["GET", "POST"])
def api_predict():
    """
    Run ML rainfall prediction.
    - GET ?city=<city>: fetches live weather and predicts rainfall.
    - POST with JSON body: runs prediction directly on supplied weather parameters.
    """
    if request.method == "GET":
        city = request.args.get("city", "")
        lat = request.args.get("lat")
        lon = request.args.get("lon")
        try:
            weather_data = get_current_weather(city, lat=lat, lon=lon)
            prediction = predict_rainfall(weather_data)
            tracking = track_prediction(weather_data, prediction)
            return jsonify({
                "status": "ok",
                "weather": weather_data,
                "prediction": prediction,
                "prediction_tracking": tracking,
            })
        except WeatherAPIError as exc:
            return jsonify({"status": "error", "error": exc.message}), exc.status_code
        except ValueError as exc:
            return jsonify({"status": "error", "error": str(exc)}), 400
        except FileNotFoundError as exc:
            return jsonify({"status": "error", "error": str(exc)}), 500
        except (OSError, sqlite3.Error) as exc:
            return jsonify({"status": "error", "error": f"Prediction logging failed: {exc}"}), 503

    payload = request.get_json(silent=True) or {}
    if not payload:
        return jsonify({
            "status": "error",
            "error": "Please provide weather parameters in JSON format.",
        }), 400

    try:
        prediction = predict_rainfall(payload)
        tracking = track_prediction(payload, prediction)
        return jsonify({
            "status": "ok",
            "prediction": prediction,
            "prediction_tracking": tracking,
        })
    except ValueError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 400
    except FileNotFoundError as exc:
        return jsonify({"status": "error", "error": str(exc)}), 500
    except (OSError, sqlite3.Error) as exc:
        return jsonify({"status": "error", "error": f"Prediction logging failed: {exc}"}), 503


@app.route("/api/prediction-metrics", methods=["GET"])
def api_prediction_metrics():
    """Return local prediction accuracy summaries when optional SQLite logging is enabled."""
    try:
        return jsonify({"status": "ok", "metrics": get_prediction_metrics()})
    except (OSError, sqlite3.Error) as exc:
        return jsonify({"status": "error", "error": f"Unable to read prediction logs: {exc}"}), 503


if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "False").lower() == "true"
    app.run(host="127.0.0.1", port=5000, debug=debug_mode)
