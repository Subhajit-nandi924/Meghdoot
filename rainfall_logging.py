"""Optional local SQLite storage for rainfall predictions and later observations."""

import math
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _database_path():
    configured_path = os.getenv("RAINFALL_LOG_DB", "").strip()
    if not configured_path:
        return None
    path = Path(configured_path).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    return path


def is_enabled():
    return _database_path() is not None


def _connect():
    path = _database_path()
    if path is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            city TEXT NOT NULL,
            latitude REAL,
            longitude REAL,
            probability REAL NOT NULL,
            threshold REAL NOT NULL,
            predicted_rain INTEGER NOT NULL,
            model_used TEXT,
            actual_rain_mm REAL,
            actual_window_hours INTEGER,
            actual_observed_at TEXT,
            actual_rain INTEGER
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_predictions_pending "
        "ON predictions(latitude, longitude, created_at, actual_rain)"
    )
    return connection


def _get_coordinates(weather_data):
    coordinates = weather_data.get("coordinates") or {}
    latitude = weather_data.get("latitude", coordinates.get("lat"))
    longitude = weather_data.get("longitude", coordinates.get("lon"))
    try:
        if latitude is None or longitude is None:
            return None, None
        return round(float(latitude), 2), round(float(longitude), 2)
    except (TypeError, ValueError):
        return None, None


def record_prediction(weather_data, prediction):
    """Persist one prediction if SQLite logging is enabled; return its row ID."""
    connection = _connect()
    if connection is None:
        return None
    latitude, longitude = _get_coordinates(weather_data)
    created_at = datetime.now(timezone.utc)
    try:
        cursor = connection.execute(
            """
            INSERT INTO predictions
                (created_at, city, latitude, longitude, probability, threshold,
                 predicted_rain, model_used)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at.isoformat(),
                str(weather_data.get("city") or "Unknown location"),
                latitude,
                longitude,
                float(prediction["probability"]) / 100.0,
                float(prediction["threshold_pct"]) / 100.0,
                int(bool(prediction["is_rain_likely"])),
                str(prediction.get("model_used") or ""),
            ),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def record_observation(weather_data):
    """Match a new observation to predictions at least three hours old."""
    connection = _connect()
    if connection is None:
        return 0
    latitude, longitude = _get_coordinates(weather_data)
    rain_3h = weather_data.get("actual_rain_3h_mm")
    if latitude is None or longitude is None or rain_3h is None:
        connection.close()
        return 0

    try:
        rainfall_mm = float(rain_3h)
    except (TypeError, ValueError) as exc:
        connection.close()
        raise ValueError("The 3-hour rainfall observation must be numeric.") from exc
    if not math.isfinite(rainfall_mm) or rainfall_mm < 0:
        connection.close()
        raise ValueError("The 3-hour rainfall observation must be a finite non-negative value.")
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    earliest_match = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    observed_at = datetime.now(timezone.utc).isoformat()
    try:
        connection.execute("BEGIN IMMEDIATE")
        candidate = connection.execute(
            """
            SELECT id FROM predictions
            WHERE latitude = ? AND longitude = ? AND created_at <= ?
              AND created_at >= ? AND actual_rain IS NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            (latitude, longitude, cutoff, earliest_match),
        ).fetchone()
        if candidate is None:
            return 0
        cursor = connection.execute(
            """
            UPDATE predictions
            SET actual_rain_mm = ?, actual_window_hours = 3,
                actual_observed_at = ?, actual_rain = ?
            WHERE id = ? AND actual_rain IS NULL
            """,
            (
                rainfall_mm,
                observed_at,
                int(rainfall_mm >= 0.2),
                candidate["id"],
            ),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


def get_prediction_metrics():
    """Return pending/resolved counts and daily accuracy/calibration summaries."""
    connection = _connect()
    if connection is None:
        return {"enabled": False, "pending_count": 0, "resolved_count": 0, "daily": []}
    try:
        rows = connection.execute(
            """
            SELECT substr(actual_observed_at, 1, 10) AS day,
                   probability, threshold, predicted_rain, actual_rain,
                   actual_rain_mm, actual_window_hours
            FROM predictions
            WHERE actual_rain IS NOT NULL
            ORDER BY actual_observed_at
            """
        ).fetchall()
        pending_count = connection.execute(
            "SELECT COUNT(*) FROM predictions WHERE actual_rain IS NULL"
        ).fetchone()[0]
    finally:
        connection.close()

    daily = {}
    for row in rows:
        bucket = daily.setdefault(row["day"], {
            "date": row["day"],
            "count": 0,
            "correct": 0,
            "brier_sum": 0.0,
            "rainfall_window_hours": {},
        })
        correct = int(bool(row["predicted_rain"]) == bool(row["actual_rain"]))
        bucket["count"] += 1
        bucket["correct"] += correct
        bucket["brier_sum"] += (row["probability"] - row["actual_rain"]) ** 2
        window = str(row["actual_window_hours"])
        bucket["rainfall_window_hours"][window] = (
            bucket["rainfall_window_hours"].get(window, 0) + 1
        )

    daily_results = [
        {
            "date": item["date"],
            "count": item["count"],
            "accuracy_pct": round(100.0 * item["correct"] / item["count"], 1),
            "brier_score": round(item["brier_sum"] / item["count"], 4),
            "rainfall_window_hours": item["rainfall_window_hours"],
        }
        for item in daily.values()
    ]
    resolved_count = len(rows)
    total_correct = sum(item["correct"] for item in daily.values())
    total_brier = sum(item["brier_sum"] for item in daily.values())
    return {
        "enabled": True,
        "pending_count": pending_count,
        "resolved_count": resolved_count,
        "accuracy_pct": round(100.0 * total_correct / resolved_count, 1) if resolved_count else None,
        "brier_score": round(total_brier / resolved_count, 4) if resolved_count else None,
        "daily": daily_results,
    }
