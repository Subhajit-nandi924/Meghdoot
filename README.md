# RainCast AI

**Smart Weather Insights and Rainfall Prediction for India**

RainCast AI is a beginner-friendly Python, Flask, and Machine Learning web application built specifically for Indian weather monitoring and rainfall prediction. It combines real-time weather data from the **OpenWeatherMap API** with a **Scikit-learn** classification model trained on historical Indian meteorological observations.

---

## Features

- **India-Focused Live Weather & Advanced Search:** Search Indian states, districts, cities, towns, villages, localities, streets, sectors, landmarks, railway stations, bus stands, and 6-digit PIN codes with live autocomplete suggestions (OpenStreetMap Nominatim, Open-Meteo Geocoding, OpenWeatherMap Geocoding, plus optional Geoapify & LocationIQ).
- **Real-Time Metrics:** Displays temperature (°C), humidity (%), wind speed (km/h) and direction, atmospheric pressure (hPa), cloud coverage (%), and derived dew point (°C).
- **ML Rainfall Classification:** Predicts **Rain Likely** or **No Rain Likely** along with a rainfall probability percentage and a plain-English explanation.
- **Clear Separation of Data:** Distinguishes actual observed current rainfall (from OpenWeatherMap), ML current-condition classification, and the official 5-day / 3-hour weather forecast.
- **Interactive Forecast Page:** Displays upcoming 3-hourly temperature, humidity, wind, and rainfall forecasts in clean light-blue cards.
- **Rain Alert Page (`/rain-alert`):** Displays forecast-based rain alert statuses, official IMD district bulletins and configured radar images when available, upcoming forecast slots, and a clearly separated ML current-conditions assessment.
- **Optional Prediction Tracking:** Local SQLite logging can compare a stored prediction with a subsequent 3-hour rainfall observation and report accuracy and Brier score.

---

## Screenshots

> Add screenshots of your running application here after configuring your OpenWeatherMap API key:
>
> - **Home Dashboard (`/`):** City search bar, live metrics, actual rainfall report, and ML prediction card.
> - **Forecast Page (`/forecast`):** 3-hourly upcoming Indian city forecast cards.
> - **Rain Alert Page (`/rain-alert`):** Forecast-based rainfall alert status, metrics, and upcoming intervals.
> - **About Us Page (`/about`):** Project overview, mission, tech stack, and ML workflow.

---

## Technologies Used

- **Backend:** Python 3, Flask, Requests, Python-dotenv
- **Machine Learning & Data:** Pandas, NumPy, Scikit-learn, XGBoost, Joblib
- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Bootstrap 5
- **APIs & Data Sources:** OpenWeatherMap API (live weather & forecast), Open-Meteo Historical Weather API / ECMWF ERA5 Reanalysis (historical training data)

---

## Dataset Information & Source

- **File:** `dataset/indian_weather.csv`
- **Source:** [Open-Meteo Historical Weather Archive (ECMWF ERA5 Reanalysis)](https://open-meteo.com/en/docs/historical-weather-api)
- **Coverage:** 105,192 6-hourly observations across 18 diverse Indian climate regions (`2022-01-01` to `2025-12-31`).
- **Features:**
  - `temperature` (°C), `humidity` (%), `pressure` (hPa), `wind_speed` (km/h), `cloud_coverage` (%), `dew_point` (°C)
  - Engineered physical/cyclical features: `dew_point_spread`, `humidity_cloud_index`, `wind_sin`, `wind_cos`, `month_sin`, `month_cos`, `hour_sin`, `hour_cos`, `latitude`, `longitude`
  - Categorical features: `wind_direction` (8-point compass) and `season` (Winter, Summer, Monsoon, Post-Monsoon)
  - Rainfall history (used only in the full-history model): `previous_rainfall` (past 6h), `prev_24h_rainfall` (past 24h), `has_recent_rain`
- **Target:** `rain_likely` (`1` if measurable rainfall `>= 0.2 mm` occurred in the target 3-hour window, else `0`).

---

## Machine Learning Workflow

1. **Data Cleaning:** Removes duplicate `(city, date)` rows and invalid/missing sensor readings without target leakage.
2. **Chronological 3-Way Split:** Trains on **2022–2023**, validates/tunes/calibrates on **2024**, and tests once on untouched **2025** data (zero temporal leakage).
3. **5-Algorithm Comparison + Tuning + Calibration:** Compared Logistic Regression, Random Forest, Extra Trees, Gradient Boosting (`HistGradientBoostingClassifier`), and XGBoost (`XGBClassifier`), tuned top models on 2024 validation PR-AUC, and applied Isotonic probability calibration (`CalibratedClassifierCV`).
4. **Measured 2025 Test Results (see [MODEL_EVALUATION_REPORT.md](MODEL_EVALUATION_REPORT.md)):**
   - **Live-API Model (`XGBoost (Tuned B)` + Isotonic Calibration, 11-city benchmark):** Accuracy improved from `86.29%` to **88.71%**, Recall improved from `45.98%` to **73.20%**, and F1-score improved from `57.64%` to **72.46%** (`PR-AUC: 0.8052`, `ROC-AUC: 0.9378`).
   - **All 18 Indian Regions (2025 Test):** Accuracy **87.61%**, Precision **70.62%**, Recall **75.81%**, F1-score **73.12%** (`PR-AUC: 0.8125`).
5. **Honest Live Inference:** When `previous_rainfall` history is unavailable from live current-weather endpoints, `predict.py` automatically uses the calibrated Live-API model trained strictly without rainfall history rather than substituting arbitrary values. Dew point is derived physically via the Magnus-Tetens formula when omitted.

---

## Project Structure

```text
RainCast_AI/
├── app.py
├── train_model.py
├── predict.py
├── weather.py
├── imd.py
├── rainfall_logging.py
├── requirements.txt
├── README.md
├── MODEL_EVALUATION_REPORT.md
├── .env
├── .env.example
├── dataset/
│   └── indian_weather.csv
├── models/
│   └── rainfall_model.pkl
├── templates/
│   ├── _footer.html
│   ├── index.html
│   ├── forecast.html
│   ├── rain_alert.html
│   └── about.html
└── static/
    ├── style.css
    └── script.js
```

---

## Installation Instructions

1. **Clone or open the project folder:**
   ```bash
   cd RainCast_AI
   ```
2. **Create and activate a virtual environment (recommended):**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS/Linux:
   source venv/bin/activate
   ```
3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

---

## API Key Setup

1. Create a free account at [OpenWeatherMap](https://openweathermap.org/api) and copy your API key.
2. Copy `.env.example` to `.env` (if `.env` does not already exist) and set your key:
   ```env
   OPENWEATHER_API_KEY=your_actual_openweathermap_api_key
   FLASK_DEBUG=False
   SECRET_KEY=change_this_to_a_random_secret_key
   ```

### Optional IMD Alerts and Radar

The Rain Alert page calls IMD district warning and nowcast feeds when a district ID is configured. IMD may restrict API access, in which case the page reports that the feed is unavailable rather than implying there is no warning. Add district IDs and radar codes to `.env` as JSON maps, for example:

```env
IMD_DISTRICT_ID_MAP={"Kolkata":"<official-district-id>","Jaipur":"<official-district-id>"}
IMD_RADAR_CODE_MAP={"Kolkata":"<official-radar-code>"}
```

Radar image URLs use IMD's `https://mausam.imd.gov.in/{radar_code}_latest_ref.png` naming convention. An optional `IMD_RADAR_TILE_URL_TEMPLATE` can be provided for a compatible map client; RainCast currently displays the configured radar image.

### Optional SQLite Prediction Tracking

Set `RAINFALL_LOG_DB` to enable local tracking, for example `RAINFALL_LOG_DB=data/rainfall_predictions.sqlite3`. Prediction API calls are stored locally. A later observation with a 3-hour rainfall total is paired with the closest prediction from 3–6 hours earlier for the same rounded coordinates; rain is classified as measurable at `>= 0.2 mm`, matching the training target. One-hour observations are not used in 3-hour accuracy scores.

Read aggregate metrics from `GET /api/prediction-metrics`. The endpoint returns pending/resolved counts and overall/daily accuracy and Brier score. Leave `RAINFALL_LOG_DB` empty to keep logging disabled.

---

## How to Train the Model

The repository already includes `dataset/indian_weather.csv` and a trained `models/rainfall_model.pkl`. To retrain from scratch (or re-download the dataset if deleted):

```bash
	python train_model.py
```

---

## How to Run the Flask Application

```bash
python app.py
```

Then open your browser and visit:

`http://127.0.0.1:5000`

---

## Current Search and Model Notes

- Location autocomplete combines OpenWeatherMap Geocoding with Open-Meteo and OpenStreetMap results, with optional Geoapify and LocationIQ providers. Coverage depends on provider data and availability.
- Training already compares XGBoost and `HistGradientBoostingClassifier` with other classifiers, tunes candidates on chronological validation data, and selects probability calibration using validation Brier score. See [MODEL_EVALUATION_REPORT.md](MODEL_EVALUATION_REPORT.md) for measured results.
