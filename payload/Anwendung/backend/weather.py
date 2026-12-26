"""The forecast from Open-Meteo (free, no key)."""
from __future__ import annotations

import os
from urllib.parse import urlencode

FORECAST_DAYS = 7
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Freezing fog",
       51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle",
       57: "Freezing drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
       67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
       80: "Light showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Heavy snow showers",
       95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}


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
    return f"{base}/v1/search?{urlencode({'name': city, 'count': 1, 'language': 'en', 'format': 'json'})}"


def words(code) -> str:
    return WMO.get(int(code or 0), "Changeable")


def card(data: dict) -> dict:
    daily = data["daily"]
    now = data["current"]
    return {"now": {"temp": round(now["temperature_2m"]), "text": words(now["weather_code"]), "code": int(now["weather_code"])},
            "days": [{"date": d, "max": round(daily["temperature_2m_max"][i]), "min": round(daily["temperature_2m_min"][i]),
                      "rain": daily["precipitation_probability_max"][i] or 0, "text": words(daily["weather_code"][i]),
                      "code": int(daily["weather_code"][i])} for i, d in enumerate(daily["time"])]}
