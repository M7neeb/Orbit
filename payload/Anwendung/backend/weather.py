"""Weather questions in the chat and the forecast from Open-Meteo (free, no key)."""
from __future__ import annotations

import os
import re
from datetime import date, timedelta
from typing import Optional
from urllib.parse import urlencode

from . import planner as plan

FORECAST_DAYS = 7
WMO = {0: "Klar", 1: "Überwiegend klar", 2: "Teils bewölkt", 3: "Bedeckt", 45: "Nebel", 48: "Nebel mit Reif",
       51: "Leichter Nieselregen", 53: "Nieselregen", 55: "Starker Nieselregen", 56: "Gefrierender Nieselregen",
       57: "Gefrierender Nieselregen", 61: "Leichter Regen", 63: "Regen", 65: "Starker Regen", 66: "Gefrierender Regen",
       67: "Gefrierender Regen", 71: "Leichter Schneefall", 73: "Schneefall", 75: "Starker Schneefall", 77: "Schneegriesel",
       80: "Leichte Regenschauer", 81: "Regenschauer", 82: "Starke Regenschauer", 85: "Schneeschauer", 86: "Starke Schneeschauer",
       95: "Gewitter", 96: "Gewitter mit Hagel", 99: "Gewitter mit Hagel"}

_WEATHER = re.compile(r"\b(?:wetter|regnet|regen|schirm|regenschirm|schneit|schnee|wie (?:warm|kalt)|temperatur(?:en)?|gewitter)\b", re.I)
_RAIN = re.compile(r"\b(?:regnet|regen|schirm|regenschirm|schneit|schnee|gewitter)\b", re.I)
_PLACE = re.compile(r"\bin ([A-ZÄÖÜ][\wäöüß.-]*(?: [A-ZÄÖÜ][\wäöüß.-]*)*)")
_DAYWORDS = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2}


def parse(message: str, today: date) -> Optional[dict]:
    """{"day", "rain", "place"} for a weather question, else None. Long chat questions and planner wording stay out."""
    text = message.strip()
    if len(text) > 120 or plan._HINT.search(text) or not _WEATHER.search(text):
        return None
    lower = text.lower()
    day = None
    for word, offset in _DAYWORDS.items():
        if re.search(rf"\b{word}\b", lower):
            day = today + timedelta(days=offset)
    for i, name in enumerate(plan.WEEKDAYS):
        if re.search(rf"\b{name}\b", lower):
            ahead = (i - today.weekday()) % 7
            day = today + timedelta(days=ahead)
    rain = bool(_RAIN.search(text))
    if rain and day is None:
        day = today
    place = _PLACE.search(text)
    return {"day": day, "rain": rain, "place": place[1].rstrip(".") if place else None}


def round_place(lat: float, lon: float) -> tuple[float, float]:
    """About a kilometre: enough for the weather, not more than needed."""
    return round(float(lat), 2), round(float(lon), 2)


def forecast_url(lat: float, lon: float) -> str:
    base = os.environ.get("ORBIT_WEATHER_API", "https://api.open-meteo.com").rstrip("/")
    query = {"latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code",
             "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum",
             "timezone": "auto", "forecast_days": FORECAST_DAYS}
    return f"{base}/v1/forecast?{urlencode(query)}"


def geocode_url(city: str) -> str:
    base = os.environ.get("ORBIT_GEO_API", "https://geocoding-api.open-meteo.com").rstrip("/")
    return f"{base}/v1/search?{urlencode({'name': city, 'count': 1, 'language': 'de', 'format': 'json'})}"


def words(code) -> str:
    return WMO.get(int(code or 0), "Wechselhaft")


def _day_label(day: date, today: date) -> str:
    offset = (day - today).days
    if offset == 0:
        return "Heute"
    if offset == 1:
        return "Morgen"
    if offset == 2:
        return "Übermorgen"
    return f"Am {plan.WEEKDAYS[day.weekday()].capitalize()} ({day.day}.{day.month}.)"


def answer(data: dict, ask: dict, place: Optional[str], today: date) -> str:
    where = f"in {place}" if place else "an deinem Standort"
    daily = data["daily"]
    if ask.get("day") is None:
        now = data["current"]
        return (f"Jetzt {where}: {words(now['weather_code'])}, {round(now['temperature_2m'])} °C. "
                f"Heute {round(daily['temperature_2m_min'][0])} bis {round(daily['temperature_2m_max'][0])} °C, "
                f"Regen {daily['precipitation_probability_max'][0] or 0} %.")
    key = ask["day"].isoformat()
    if key not in daily["time"]:
        return f"So weit reicht die Vorhersage nicht. Ich kenne die nächsten {FORECAST_DAYS} Tage."
    i = daily["time"].index(key)
    chance = daily["precipitation_probability_max"][i] or 0
    line = (f"{_day_label(ask['day'], today)} {where}: {words(daily['weather_code'][i])}, "
            f"{round(daily['temperature_2m_min'][i])} bis {round(daily['temperature_2m_max'][i])} °C, Regen {chance} %.")
    if ask.get("rain"):
        wet = chance >= 50 or (daily["precipitation_sum"][i] or 0) >= 1
        line = ("Ja, wahrscheinlich. " if wet else "Eher nicht. ") + line
    return line


def card(data: dict) -> dict:
    daily = data["daily"]
    now = data["current"]
    return {"now": {"temp": round(now["temperature_2m"]), "text": words(now["weather_code"]), "code": int(now["weather_code"])},
            "days": [{"date": d, "max": round(daily["temperature_2m_max"][i]), "min": round(daily["temperature_2m_min"][i]),
                      "rain": daily["precipitation_probability_max"][i] or 0, "text": words(daily["weather_code"][i]),
                      "code": int(daily["weather_code"][i])} for i, d in enumerate(daily["time"])]}
