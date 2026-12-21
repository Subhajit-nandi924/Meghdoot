import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import rainfall_logging


class RainfallLoggingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "predictions.sqlite3")
        self.environment = patch.dict(os.environ, {"RAINFALL_LOG_DB": self.db_path})
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.temp_dir.cleanup()

    def _record_prediction(self, probability=80, predicted_rain=True):
        return rainfall_logging.record_prediction(
            {
                "city": "Kolkata",
                "coordinates": {"lat": 22.5726, "lon": 88.3639},
            },
            {
                "probability": probability,
                "threshold_pct": 50,
                "is_rain_likely": predicted_rain,
                "model_used": "test model",
            },
        )

    def _age_prediction(self, prediction_id, hours):
        created_at = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        connection = sqlite3.connect(self.db_path)
        try:
            connection.execute(
                "UPDATE predictions SET created_at = ? WHERE id = ?",
                (created_at, prediction_id),
            )
            connection.commit()
        finally:
            connection.close()

    def test_records_3_hour_observation_and_measurable_rainfall_metrics(self):
        prediction_id = self._record_prediction()
        self._age_prediction(prediction_id, 4)

        updated_count = rainfall_logging.record_observation(
            {
                "coordinates": {"lat": 22.5726, "lon": 88.3639},
                "actual_rain_3h_mm": 0.2,
            }
        )

        metrics = rainfall_logging.get_prediction_metrics()
        self.assertEqual(updated_count, 1)
        self.assertEqual(metrics["resolved_count"], 1)
        self.assertEqual(metrics["accuracy_pct"], 100.0)
        self.assertEqual(metrics["brier_score"], 0.04)

    def test_ignores_one_hour_observations_and_predictions_outside_match_window(self):
        prediction_id = self._record_prediction(predicted_rain=False)
        self._age_prediction(prediction_id, 7)

        self.assertEqual(
            rainfall_logging.record_observation(
                {
                    "coordinates": {"lat": 22.5726, "lon": 88.3639},
                    "actual_rain_1h_mm": 4.0,
                }
            ),
            0,
        )
        self.assertEqual(
            rainfall_logging.record_observation(
                {
                    "coordinates": {"lat": 22.5726, "lon": 88.3639},
                    "actual_rain_3h_mm": 4.0,
                }
            ),
            0,
        )
        metrics = rainfall_logging.get_prediction_metrics()
        self.assertEqual(metrics["resolved_count"], 0)
        self.assertEqual(metrics["pending_count"], 1)

    def test_logging_is_disabled_without_database_setting(self):
        with patch.dict(os.environ, {"RAINFALL_LOG_DB": ""}):
            self.assertFalse(rainfall_logging.is_enabled())
            self.assertEqual(
                rainfall_logging.get_prediction_metrics(),
                {"enabled": False, "pending_count": 0, "resolved_count": 0, "daily": []},
            )


if __name__ == "__main__":
    unittest.main()
