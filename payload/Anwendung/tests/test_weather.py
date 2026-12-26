"""Weather: what leaves the PC, and what the forecast card shows."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import weather  # noqa: E402

FORECAST = {
    "current": {"time": "2026-12-04T09:00", "temperature_2m": 5.4, "weather_code": 2},
    "daily": {"time": ["2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"],
              "weather_code": [2, 61, 0, 3, 71, 95, 45],
              "temperature_2m_max": [8.2, 9.4, 6.0, 5.1, 1.2, 7.7, 4.0],
              "temperature_2m_min": [2.6, 4.1, -1.4, 0.2, -3.5, 3.0, 1.0],
              "precipitation_probability_max": [20, 80, 0, 10, 60, 90, 5],
              "precipitation_sum": [0.0, 6.2, 0.0, 0.0, 2.0, 12.5, 0.0]},
}


class Forecast(unittest.TestCase):
    def test_rounding_and_addresses(self):
        self.assertEqual(weather.round_place(53.551086, 9.993682), (53.55, 9.99))
        url = weather.forecast_url(53.55, 9.99)
        self.assertTrue(url.startswith("https://api.open-meteo.com/v1/forecast?latitude=53.55&longitude=9.99&"))
        self.assertIn("precipitation_probability_max", url)
        self.assertIn("name=Bad+Oldesloe", weather.geocode_url("Bad Oldesloe"))

    def test_card(self):
        card = weather.card(FORECAST)
        self.assertEqual(card["now"], {"temp": 5, "text": "Partly cloudy", "code": 2})
        self.assertEqual(card["days"][1], {"date": "2026-12-05", "max": 9, "min": 4, "rain": 80, "text": "Light rain", "code": 61})
        self.assertEqual(len(card["days"]), 7)


if __name__ == "__main__":
    unittest.main()
