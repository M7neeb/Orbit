"""Weather: which questions are about the weather, and how ORBIT says the forecast."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import weather  # noqa: E402

TODAY = date(2026, 12, 4)  # a Friday
FORECAST = {
    "current": {"time": "2026-12-04T09:00", "temperature_2m": 5.4, "weather_code": 2},
    "daily": {"time": ["2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"],
              "weather_code": [2, 61, 0, 3, 71, 95, 45],
              "temperature_2m_max": [8.2, 9.4, 6.0, 5.1, 1.2, 7.7, 4.0],
              "temperature_2m_min": [2.6, 4.1, -1.4, 0.2, -3.5, 3.0, 1.0],
              "precipitation_probability_max": [20, 80, 0, 10, 60, 90, 5],
              "precipitation_sum": [0.0, 6.2, 0.0, 0.0, 2.0, 12.5, 0.0]},
}


class Questions(unittest.TestCase):
    def test_weather_questions(self):
        cases = {
            "Wie wird das Wetter?": {"day": None, "rain": False, "place": None},
            "Wetter": {"day": None, "rain": False, "place": None},
            "Wie wird das Wetter morgen?": {"day": date(2026, 12, 5), "rain": False, "place": None},
            "Wetter übermorgen": {"day": date(2026, 12, 6), "rain": False, "place": None},
            "Wie ist das Wetter am Dienstag?": {"day": date(2026, 12, 8), "rain": False, "place": None},
            "Regnet es heute?": {"day": TODAY, "rain": True, "place": None},
            "Brauche ich morgen einen Schirm?": {"day": date(2026, 12, 5), "rain": True, "place": None},
            "Wie warm wird es morgen?": {"day": date(2026, 12, 5), "rain": False, "place": None},
            "Wie wird das Wetter in Rom morgen?": {"day": date(2026, 12, 5), "rain": False, "place": "Rom"},
            "Wetter in Bad Oldesloe": {"day": None, "rain": False, "place": "Bad Oldesloe"},
        }
        for text, expected in cases.items():
            self.assertEqual(weather.parse(text, TODAY), expected, text)

    def test_other_messages_stay_out(self):
        for text in ("Erinner mich morgen an den Regenschirm", "Termin morgen um 9 Zahnarzt", "Neue Aufgabe: Wetterbericht lesen",
                     "Wie geht es dir?", "Was ist ein Wetterballon und wie funktioniert er genau?"):
            self.assertIsNone(weather.parse(text, TODAY), text)


class Forecast(unittest.TestCase):
    def test_rounding_and_addresses(self):
        self.assertEqual(weather.round_place(53.551086, 9.993682), (53.55, 9.99))
        url = weather.forecast_url(53.55, 9.99)
        self.assertTrue(url.startswith("https://api.open-meteo.com/v1/forecast?latitude=53.55&longitude=9.99&"))
        self.assertIn("precipitation_probability_max", url)
        self.assertIn("name=Bad+Oldesloe", weather.geocode_url("Bad Oldesloe"))

    def test_answers(self):
        say = weather.answer
        self.assertEqual(say(FORECAST, {"day": None, "rain": False}, "Hamburg", TODAY),
                         "Jetzt in Hamburg: Teils bewölkt, 5 °C. Heute 3 bis 8 °C, Regen 20 %.")
        self.assertEqual(say(FORECAST, {"day": date(2026, 12, 5), "rain": False}, None, TODAY),
                         "Morgen an deinem Standort: Leichter Regen, 4 bis 9 °C, Regen 80 %.")
        self.assertEqual(say(FORECAST, {"day": date(2026, 12, 5), "rain": True}, "Hamburg", TODAY),
                         "Ja, wahrscheinlich. Morgen in Hamburg: Leichter Regen, 4 bis 9 °C, Regen 80 %.")
        self.assertEqual(say(FORECAST, {"day": date(2026, 12, 6), "rain": True}, "Hamburg", TODAY),
                         "Eher nicht. Übermorgen in Hamburg: Klar, -1 bis 6 °C, Regen 0 %.")
        self.assertEqual(say(FORECAST, {"day": date(2026, 12, 9), "rain": False}, "Hamburg", TODAY),
                         "Am Mittwoch (9.12.) in Hamburg: Gewitter, 3 bis 8 °C, Regen 90 %.")
        self.assertEqual(say(FORECAST, {"day": date(2026, 12, 20), "rain": False}, "Hamburg", TODAY),
                         "So weit reicht die Vorhersage nicht. Ich kenne die nächsten 7 Tage.")

    def test_card(self):
        card = weather.card(FORECAST)
        self.assertEqual(card["now"], {"temp": 5, "text": "Teils bewölkt", "code": 2})
        self.assertEqual(card["days"][1], {"date": "2026-12-05", "max": 9, "min": 4, "rain": 80, "text": "Leichter Regen", "code": 61})
        self.assertEqual(len(card["days"]), 7)


if __name__ == "__main__":
    unittest.main()
