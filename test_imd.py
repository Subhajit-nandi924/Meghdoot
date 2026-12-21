import os
import unittest
from unittest.mock import patch

import imd


class ImdIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Reset in-memory SACHET cache between unit tests
        imd._SACHET_CACHE["ts"] = 0.0
        imd._SACHET_CACHE["data"] = None

    def test_returns_unconfigured_notice_without_making_requests(self):
        environment = {
            "IMD_DISTRICT_ID_MAP": "",
            "IMD_RADAR_CODE_MAP": "",
            "IMD_RADAR_TILE_URL_TEMPLATE": "",
        }
        with patch.dict(os.environ, environment), patch.object(imd.requests, "get") as get:
            result = imd.get_imd_information(
                {"city": "Kolkata", "location_details": {"district": "Kolkata"}}
            )

        get.assert_not_called()
        self.assertFalse(result["available"])
        self.assertIn("not configured", result["notice"])

    def test_uses_configured_district_feeds_and_radar_templates(self):
        environment = {
            "IMD_DISTRICT_ID_MAP": '{"Kolkata":"573"}',
            "IMD_RADAR_CODE_MAP": '{"Kolkata":"kolkata"}',
            "IMD_RADAR_TILE_URL_TEMPLATE": "https://radar.example/{radar_code}/{z}/{x}/{y}.png",
        }
        response = type("Response", (), {
            "status_code": 200,
            "raise_for_status": lambda self: None,
            "json": lambda self: [{
                "district": "Kolkata",
                "warning": "Heavy rain",
                "description": "Heavy rain is likely.",
            }],
        })()
        with patch.dict(os.environ, environment), patch.object(
            imd.requests, "get", return_value=response
        ) as get:
            result = imd.get_imd_information(
                {"city": "Kolkata", "location_details": {"district": "Kolkata"}}
            )

        self.assertEqual(get.call_count, 2)
        self.assertTrue(result["available"])
        self.assertEqual(result["alerts"][0]["title"], "Heavy rain")
        self.assertEqual(
            result["radar"]["image_url"],
            "https://mausam.imd.gov.in/kolkata_latest_ref.png",
        )
        self.assertEqual(
            result["radar"]["tile_url"],
            "https://radar.example/kolkata/{z}/{x}/{y}.png",
        )

    def test_auto_selects_nearest_radar_and_sachet_alerts_without_env_config(self):
        environment = {
            "IMD_DISTRICT_ID_MAP": "",
            "IMD_RADAR_CODE_MAP": "",
            "IMD_RADAR_TILE_URL_TEMPLATE": "",
        }
        sachet_payload = [
            {
                "alert_source": "Uttarakhand SDMA",
                "disaster_type": "Thunderstorm with Lightning",
                "severity": "WATCH",
                "severity_color": "yellow",
                "area_description": "Dehradun and nearby districts",
                "warning_message": "Watch: Thunderstorm with light rain likely over Dehradun.",
                "centroid": "78.0322,30.3165",
                "effective_start_time": "Thu Dec 10 10:30:00 IST 2026",
                "effective_end_time": "Fri Dec 11 10:30:00 IST 2026",
            }
        ]
        response = type("Response", (), {
            "status_code": 200,
            "raise_for_status": lambda self: None,
            "json": lambda self: sachet_payload,
        })()
        with patch.dict(os.environ, environment), patch.object(
            imd.requests, "get", return_value=response
        ):
            dehradun = imd.get_imd_information({
                "city": "Dehradun",
                "coordinates": {"lat": 30.3165, "lon": 78.0322},
                "location_details": {"district": "Dehradun", "state": "Uttarakhand"},
            })
            kolkata = imd.get_imd_information({
                "city": "Kolkata",
                "coordinates": {"lat": 22.5726, "lon": 88.3639},
                "location_details": {"district": "Kolkata", "state": "West Bengal"},
            })

        self.assertTrue(dehradun["available"])
        self.assertEqual(dehradun["alerts"][0]["title"], "Thunderstorm with Lightning — WATCH")
        self.assertEqual(dehradun["radar"]["image_url"], "https://mausam.imd.gov.in/Radar/caz_mks.gif")

        self.assertFalse(kolkata["available"])
        self.assertIn("No active official IMD / NDMA weather warnings", kolkata["notice"])
        self.assertEqual(kolkata["radar"]["image_url"], "https://mausam.imd.gov.in/Radar/caz_kol.gif")


if __name__ == "__main__":
    unittest.main()
