"""
RainCast AI - India-Wide Geocoding, Live Weather & Forecast Client
Supports states, districts, cities, towns, villages, localities, streets,
sectors/blocks, landmarks, railway stations, bus stands, and Indian PIN codes.

Geocoding providers:
- Optional primary (when configured in .env): Geoapify, LocationIQ
- Default built-in providers: OpenStreetMap Nominatim (rate-limited, full address),
  Open-Meteo Geocoding (fast prefix city/town match), and OpenWeatherMap Geocoding API.

Weather providers:
- Primary: OpenWeatherMap API (fetched by exact latitude & longitude)
- Real-data fallback: Open-Meteo Live Weather & Forecast API if OWM key is inactive/unconfigured.
"""

import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
import requests
from dotenv import load_dotenv

load_dotenv()

OWM_CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"
OWM_FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
OWM_GEO_DIRECT_URL = "https://api.openweathermap.org/geo/1.0/direct"
OWM_GEO_ZIP_URL = "https://api.openweathermap.org/geo/1.0/zip"

OPEN_METEO_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
NOMINATIM_GEO_URL = "https://nominatim.openstreetmap.org/search"
GEOAPIFY_AUTO_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
LOCATIONIQ_AUTO_URL = "https://api.locationiq.com/v1/autocomplete"

IST_TZ = timezone(timedelta(hours=5, minutes=30))
NOMINATIM_HEADERS = {"User-Agent": "RainCastAI/1.2 (India Weather Monitoring Web App)"}

# Thread-safe rate limit & bounded caches (respects Nominatim 1 req/sec usage policy)
_NOMINATIM_LOCK = threading.Lock()
_LAST_NOMINATIM_TS = 0.0
_SUGGEST_CACHE = {}
_RESOLVE_CACHE = {}

POPULAR_INDIAN_CITIES = [
    "Kolkata",
    "Delhi",
    "Mumbai",
    "Chennai",
    "Bengaluru",
    "Hyderabad",
    "Pune",
    "Durgapur",
    "Asansol",
    "Jaipur",
    "Lucknow",
]

KNOWN_CITY_COORDS = {
    "kolkata": ("Kolkata", "Kolkata", "West Bengal", 22.5726, 88.3639),
    "delhi": ("Delhi", "Delhi", "Delhi", 28.6139, 77.2090),
    "new delhi": ("New Delhi", "New Delhi", "Delhi", 28.6139, 77.2090),
    "mumbai": ("Mumbai", "Mumbai", "Maharashtra", 19.0760, 72.8777),
    "chennai": ("Chennai", "Chennai", "Tamil Nadu", 13.0827, 80.2707),
    "bengaluru": ("Bengaluru", "Bengaluru", "Karnataka", 12.9716, 77.5946),
    "bangalore": ("Bengaluru", "Bengaluru", "Karnataka", 12.9716, 77.5946),
    "hyderabad": ("Hyderabad", "Hyderabad", "Telangana", 17.3850, 78.4867),
    "pune": ("Pune", "Pune", "Maharashtra", 18.5204, 73.8567),
    "durgapur": ("Durgapur", "Paschim Bardhaman", "West Bengal", 23.5204, 87.3119),
    "asansol": ("Asansol", "Paschim Bardhaman", "West Bengal", 23.6739, 86.9524),
    "jaipur": ("Jaipur", "Jaipur", "Rajasthan", 26.9124, 75.7873),
    "lucknow": ("Lucknow", "Lucknow", "Uttar Pradesh", 26.8467, 80.9462),
}

# Explicit non-Indian country names/codes to block when entered as trailing country
NON_INDIA_COUNTRIES = {
    "UK", "GB", "UNITED KINGDOM", "ENGLAND", "USA", "US", "UNITED STATES",
    "CANADA", "CA", "AUSTRALIA", "AU", "FRANCE", "FR", "GERMANY", "DE",
    "JAPAN", "JP", "CHINA", "CN", "PAKISTAN", "PK", "BANGLADESH", "BD",
    "NEPAL", "NP", "SRI LANKA", "LK", "UAE", "SINGAPORE", "SG", "ITALY",
    "SPAIN", "BRAZIL", "RUSSIA", "MEXICO", "DUBAI",
}

WMO_WEATHER_MAP = {
    0: ("Clear Sky", "Clear", "01"),
    1: ("Mainly Clear", "Clear", "01"),
    2: ("Partly Cloudy", "Clouds", "02"),
    3: ("Overcast Clouds", "Clouds", "04"),
    45: ("Foggy", "Mist", "50"),
    48: ("Depositing Rime Fog", "Mist", "50"),
    51: ("Light Drizzle", "Drizzle", "09"),
    53: ("Moderate Drizzle", "Drizzle", "09"),
    55: ("Dense Drizzle", "Drizzle", "09"),
    56: ("Light Freezing Drizzle", "Drizzle", "09"),
    57: ("Dense Freezing Drizzle", "Drizzle", "09"),
    61: ("Slight Rain", "Rain", "10"),
    63: ("Moderate Rain", "Rain", "10"),
    65: ("Heavy Rain", "Rain", "10"),
    66: ("Light Freezing Rain", "Rain", "10"),
    67: ("Heavy Freezing Rain", "Rain", "10"),
    71: ("Slight Snow", "Snow", "13"),
    73: ("Moderate Snow", "Snow", "13"),
    75: ("Heavy Snow", "Snow", "13"),
    80: ("Slight Rain Showers", "Rain", "09"),
    81: ("Moderate Rain Showers", "Rain", "09"),
    82: ("Violent Rain Showers", "Rain", "09"),
    95: ("Thunderstorm", "Thunderstorm", "11"),
    96: ("Thunderstorm With Hail", "Thunderstorm", "11"),
    99: ("Thunderstorm With Heavy Hail", "Thunderstorm", "11"),
}

PINCODE_PATTERN = re.compile(r"^[1-8]\d{5}$")


class WeatherAPIError(Exception):
    """Custom exception carrying user-friendly error message and HTTP status code."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_env_key(name, placeholder=None):
    """Read an optional or required API key from .env."""
    load_dotenv(override=True)
    val = os.getenv(name, "").strip()
    if not val or (placeholder and val == placeholder):
        return ""
    return val


def _get_api_key():
    """Read and validate the OpenWeatherMap API key from environment."""
    api_key = _get_env_key("OPENWEATHER_API_KEY", placeholder="your_openweathermap_api_key_here")
    if not api_key:
        raise WeatherAPIError(
            "OpenWeatherMap API key is not configured. Please add your valid "
            "OPENWEATHER_API_KEY to the .env file.",
            status_code=503,
        )
    return api_key


def _clean_indian_query(location_query):
    """
    Validate and normalize an Indian location query.
    Accepts full Indian addresses like 'Newtown, Kolkata', 'Sector V, Salt Lake, Kolkata',
    PIN codes like '700156', and optional ', IN' / ', India' suffixes.
    Rejects explicit non-Indian countries (e.g. 'London, UK').
    """
    if not location_query or not isinstance(location_query, str) or not location_query.strip():
        raise WeatherAPIError("Please enter an Indian city, area, landmark, or PIN code.", status_code=400)

    cleaned = re.sub(r"\s+", " ", location_query.strip())
    if "," in cleaned:
        parts = [part.strip() for part in cleaned.split(",") if part.strip()]
        if not parts:
            raise WeatherAPIError("Please enter a valid Indian location.", status_code=400)

        last_part_upper = parts[-1].upper()
        if last_part_upper in NON_INDIA_COUNTRIES:
            raise WeatherAPIError(
                "RainCast AI focuses exclusively on India. Please search for an Indian location.",
                status_code=400,
            )
        if last_part_upper in ("IN", "INDIA"):
            parts = parts[:-1]

        normalized = ", ".join(parts).strip()
    else:
        normalized = cleaned

    if not normalized:
        raise WeatherAPIError("Please enter a valid Indian location.", status_code=400)

    return normalized


def _normalize_indian_spelling(query):
    """Apply light common Indian spelling normalization (e.g. 'newtown' -> 'New Town')."""
    return re.sub(r"\bnewtown\b", "New Town", query, flags=re.IGNORECASE)


def degrees_to_cardinal(degrees):
    """Convert wind direction in degrees (0-360) to 8-point compass direction."""
    if degrees is None:
        return None
    directions = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    index = int((float(degrees) + 22.5) // 45) % 8
    return directions[index]


def month_to_season(month):
    """Map calendar month (1-12) to Indian meteorological season."""
    if month in (12, 1, 2):
        return "Winter"
    if month in (3, 4, 5):
        return "Summer"
    if month in (6, 7, 8, 9):
        return "Monsoon"
    return "Post-Monsoon"


def _safe_at(series, idx):
    """Safely read index idx from a list without raising IndexError."""
    if not series or idx >= len(series):
        return None
    return series[idx]


def _wmo_to_weather_info(code, is_day=1):
    """Convert Open-Meteo WMO code into description, main condition, and OWM-style icon."""
    desc, condition, icon_prefix = WMO_WEATHER_MAP.get(
        int(code) if code is not None else -1,
        ("Partly Cloudy", "Clouds", "03"),
    )
    suffix = "d" if is_day else "n"
    return desc, condition, f"{icon_prefix}{suffix}"


def _parse_indian_coords(lat, lon):
    """Validate optional latitude/longitude coordinates fall within India."""
    if lat is None or lon is None or str(lat).strip() == "" or str(lon).strip() == "":
        return None, None
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError) as exc:
        raise WeatherAPIError("Invalid coordinates supplied.", status_code=400) from exc

    if not (6.0 <= lat_f <= 38.5 and 68.0 <= lon_f <= 98.0):
        raise WeatherAPIError(
            "Coordinates are outside India. RainCast AI supports Indian locations only.",
            status_code=400,
        )
    return lat_f, lon_f


def _nominatim_request(params, timeout=6):
    """Execute a rate-limited request to OpenStreetMap Nominatim (<= 1 req/sec)."""
    global _LAST_NOMINATIM_TS
    with _NOMINATIM_LOCK:
        elapsed = time.monotonic() - _LAST_NOMINATIM_TS
        if elapsed < 1.05:
            time.sleep(1.05 - elapsed)
        try:
            resp = requests.get(
                NOMINATIM_GEO_URL,
                params=params,
                headers=NOMINATIM_HEADERS,
                timeout=timeout,
            )
            _LAST_NOMINATIM_TS = time.monotonic()
            if resp.status_code == 200:
                return resp.json() or []
        except requests.exceptions.RequestException:
            _LAST_NOMINATIM_TS = time.monotonic()
    return []


def _classify_nominatim_type(item):
    """Convert Nominatim category/type into a beginner-friendly Indian place type label."""
    cls = (item.get("class") or item.get("category") or "").lower()
    typ = (item.get("type") or item.get("addresstype") or "").lower()

    if typ == "postcode":
        return "PIN Code"
    if cls == "railway" or "station" in typ:
        return "Railway Station"
    if typ in ("bus_station", "bus_stop"):
        return "Bus Stand"
    if cls == "highway" or typ in ("residential", "road", "primary", "secondary", "tertiary"):
        return "Street / Road"
    if typ in ("suburb", "neighbourhood", "quarter", "borough"):
        return "Locality"
    if typ in ("village", "hamlet"):
        return "Village"
    if typ == "town":
        return "Town"
    if typ in ("city", "municipality"):
        return "City"
    if typ in ("county", "state_district"):
        return "District"
    if typ == "state":
        return "State"
    if cls in ("amenity", "tourism", "shop") or "market" in (item.get("name") or "").lower():
        return "Landmark"
    return "Location"


def _format_nominatim_item(item):
    """Build structured address fields from a Nominatim search result."""
    addr = item.get("address") or {}
    raw_name = (item.get("name") or "").strip()
    locality = (
        addr.get("suburb")
        or addr.get("neighbourhood")
        or addr.get("quarter")
        or addr.get("village")
        or addr.get("hamlet")
        or addr.get("road")
        or ""
    ).strip()
    district = (
        addr.get("city")
        or addr.get("town")
        or addr.get("state_district")
        or addr.get("county")
        or ""
    ).strip()
    state = (addr.get("state") or "").strip()
    pincode = (addr.get("postcode") or "").strip()

    primary = raw_name or locality or district or state or pincode
    if primary.lower().endswith(" main road") and locality and locality.lower() != primary.lower():
        primary = locality

    parts = []
    for part in (primary, locality, district, state, pincode, "India"):
        if part and part.lower() not in [p.lower() for p in parts]:
            parts.append(part)

    return {
        "name": primary,
        "locality": locality,
        "district": district,
        "state": state,
        "pincode": pincode,
        "place_type": _classify_nominatim_type(item),
        "formatted_address": ", ".join(parts),
        "lat": round(float(item["lat"]), 5),
        "lon": round(float(item["lon"]), 5),
        "provider": "OpenStreetMap Nominatim",
        "_raw_class": (item.get("class") or item.get("category") or "").lower(),
        "_raw_type": (item.get("type") or item.get("addresstype") or "").lower(),
        "_importance": float(item.get("importance") or 0.0),
    }


def _geocode_geoapify(query):
    """Query Geoapify Autocomplete API (strictly India) if GEOAPIFY_API_KEY is configured."""
    api_key = _get_env_key("GEOAPIFY_API_KEY")
    if not api_key:
        return []

    try:
        resp = requests.get(
            GEOAPIFY_AUTO_URL,
            params={
                "text": query,
                "filter": "countrycode:in",
                "limit": 8,
                "apiKey": api_key,
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return []
        features = resp.json().get("features") or []
    except requests.exceptions.RequestException:
        return []

    results = []
    for feat in features:
        props = feat.get("properties") or {}
        if (props.get("country_code") or "").lower() != "in":
            continue
        name = (
            props.get("name")
            or props.get("suburb")
            or props.get("city")
            or props.get("county")
            or props.get("state")
            or ""
        ).strip()
        if not name:
            continue
        results.append({
            "name": name,
            "locality": (props.get("suburb") or props.get("district") or "").strip(),
            "district": (props.get("city") or props.get("county") or "").strip(),
            "state": (props.get("state") or "").strip(),
            "pincode": (props.get("postcode") or "").strip(),
            "place_type": (props.get("result_type") or "Location").replace("_", " ").title(),
            "formatted_address": (props.get("formatted") or f"{name}, India").strip(),
            "lat": round(float(props["lat"]), 5),
            "lon": round(float(props["lon"]), 5),
            "provider": "Geoapify",
            "_raw_class": "place",
            "_raw_type": (props.get("result_type") or "").lower(),
            "_importance": float(props.get("rank", {}).get("importance") or 0.5),
        })
    return results


def _geocode_locationiq(query):
    """Query LocationIQ Autocomplete API (strictly India) if LOCATIONIQ_API_KEY is configured."""
    api_key = _get_env_key("LOCATIONIQ_API_KEY")
    if not api_key:
        return []

    try:
        resp = requests.get(
            LOCATIONIQ_AUTO_URL,
            params={
                "key": api_key,
                "q": query,
                "countrycodes": "in",
                "limit": 8,
                "dedupe": 1,
                "normalizecity": 1,
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return []
        items = resp.json() or []
    except requests.exceptions.RequestException:
        return []

    results = []
    for item in items:
        addr = item.get("address") or {}
        name = (addr.get("name") or item.get("display_place") or "").strip()
        if not name:
            continue
        district = (addr.get("city") or addr.get("town") or addr.get("county") or "").strip()
        state = (addr.get("state") or "").strip()
        pincode = (addr.get("postcode") or "").strip()
        locality = (addr.get("suburb") or addr.get("neighbourhood") or "").strip()
        results.append({
            "name": name,
            "locality": locality,
            "district": district,
            "state": state,
            "pincode": pincode,
            "place_type": (item.get("type") or "Location").replace("_", " ").title(),
            "formatted_address": item.get("display_name") or f"{name}, India",
            "lat": round(float(item["lat"]), 5),
            "lon": round(float(item["lon"]), 5),
            "provider": "LocationIQ",
            "_raw_class": (item.get("class") or "place").lower(),
            "_raw_type": (item.get("type") or "").lower(),
            "_importance": 0.45,
        })
    return results


def _geocode_open_meteo(query):
    """Query Open-Meteo Geocoding API (fast prefix matching for Indian cities & towns)."""
    search_term = query.split(",")[0].strip() if "," in query else query
    if len(search_term) < 2 or PINCODE_PATTERN.match(search_term):
        return []

    try:
        resp = requests.get(
            OPEN_METEO_GEO_URL,
            params={
                "name": search_term,
                "count": 8,
                "language": "en",
                "format": "json",
                "countryCode": "IN",
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return []
        items = resp.json().get("results") or []
    except requests.exceptions.RequestException:
        return []

    results = []
    for item in items:
        if item.get("country_code") != "IN":
            continue
        name = (item.get("name") or "").strip()
        district = (item.get("admin2") or "").strip()
        state = (item.get("admin1") or "").strip()
        population = item.get("population") or 0
        parts = [p for p in (name, district, state, "India") if p]
        dedup_parts = []
        for p in parts:
            if p.lower() not in [d.lower() for d in dedup_parts]:
                dedup_parts.append(p)
        results.append({
            "name": name,
            "locality": "",
            "district": district,
            "state": state,
            "pincode": "",
            "place_type": "City" if population >= 100000 else "Town / Settlement",
            "formatted_address": ", ".join(dedup_parts),
            "lat": round(float(item["latitude"]), 5),
            "lon": round(float(item["longitude"]), 5),
            "provider": "Open-Meteo",
            "_raw_class": "place",
            "_raw_type": "city" if population >= 100000 else "town",
            "_importance": min(2.2, 0.2 + math.log10(max(population, 1)) * 0.28),
        })
    return results


def _geocode_nominatim(query):
    """Query OpenStreetMap Nominatim for comprehensive Indian locations and PIN codes."""
    if PINCODE_PATTERN.match(query.strip()):
        items = _nominatim_request({
            "postalcode": query.strip(),
            "countrycodes": "in",
            "format": "json",
            "addressdetails": 1,
            "limit": 5,
        })
        if not items:
            items = _nominatim_request({
                "q": query.strip(),
                "countrycodes": "in",
                "format": "json",
                "addressdetails": 1,
                "limit": 5,
            })
    else:
        items = _nominatim_request({
            "q": query,
            "countrycodes": "in",
            "format": "json",
            "addressdetails": 1,
            "limit": 10,
        })
        # Also try common spelling variant (e.g. 'Newtown' -> 'New Town')
        alt_query = _normalize_indian_spelling(query)
        if alt_query != query:
            items = _nominatim_request({
                "q": alt_query,
                "countrycodes": "in",
                "format": "json",
                "addressdetails": 1,
                "limit": 8,
            }) + items

    return [_format_nominatim_item(item) for item in items if item.get("lat") and item.get("lon")]


def _geocode_openweathermap(query):
    """Fallback geocoding using OpenWeatherMap Geocoding API (cities and Indian PIN codes)."""
    api_key = _get_env_key("OPENWEATHER_API_KEY", placeholder="your_openweathermap_api_key_here")
    if not api_key:
        return []

    results = []
    try:
        if PINCODE_PATTERN.match(query.strip()):
            resp = requests.get(
                OWM_GEO_ZIP_URL,
                params={"zip": f"{query.strip()},IN", "appid": api_key},
                timeout=6,
            )
            if resp.status_code == 200:
                d = resp.json()
                if d.get("country") == "IN":
                    name = d.get("name", query.strip())
                    results.append({
                        "name": name,
                        "locality": name,
                        "district": "",
                        "state": "",
                        "pincode": query.strip(),
                        "place_type": "PIN Code",
                        "formatted_address": f"{query.strip()}, {name}, India",
                        "lat": round(float(d["lat"]), 5),
                        "lon": round(float(d["lon"]), 5),
                        "provider": "OpenWeatherMap Geocoding",
                        "_raw_class": "place",
                        "_raw_type": "postcode",
                        "_importance": 0.4,
                    })
        else:
            search_term = query.split(",")[0].strip() if "," in query else query
            resp = requests.get(
                OWM_GEO_DIRECT_URL,
                params={"q": f"{search_term},IN", "limit": 5, "appid": api_key},
                timeout=6,
            )
            if resp.status_code == 200:
                for d in resp.json() or []:
                    if d.get("country") == "IN":
                        name = d.get("name", search_term)
                        state = d.get("state", "")
                        addr = f"{name}, {state}, India" if state else f"{name}, India"
                        results.append({
                            "name": name,
                            "locality": "",
                            "district": "",
                            "state": state,
                            "pincode": "",
                            "place_type": "City",
                            "formatted_address": addr,
                            "lat": round(float(d["lat"]), 5),
                            "lon": round(float(d["lon"]), 5),
                            "provider": "OpenWeatherMap Geocoding",
                            "_raw_class": "place",
                            "_raw_type": "city",
                            "_importance": 0.4,
                        })
    except requests.exceptions.RequestException:
        pass
    return results


def _score_suggestion(item, raw_query):
    """Rank Indian location candidates so real places and matching districts appear first."""
    score = item.get("_importance", 0.0) * 10.0
    q_norm = _normalize_indian_spelling(raw_query).lower()
    parts = [p.strip() for p in q_norm.split(",") if p.strip()]
    primary_q = parts[0] if parts else q_norm
    secondary_terms = parts[1:]

    name_lower = item["name"].lower()
    addr_lower = item["formatted_address"].lower()

    if name_lower == primary_q:
        score += 18.0 if len(primary_q) >= 4 else 10.0
    elif name_lower.startswith(primary_q):
        score += 14.0
    elif primary_q in name_lower:
        score += 7.0

    # Reward results matching secondary location hints (e.g. 'kolkata' in 'Newtown, Kolkata')
    for term in secondary_terms:
        if term in addr_lower:
            score += 18.0
        else:
            score -= 8.0

    # Prefer true places/settlements/transit/postal over random retail shops
    cls = item.get("_raw_class", "")
    typ = item.get("_raw_type", "")
    if cls in ("place", "boundary", "railway", "highway", "aeroway"):
        score += 8.0
    if typ in ("city", "town", "suburb", "neighbourhood", "village", "postcode", "station", "bus_station"):
        score += 6.0
    if cls == "shop":
        score -= 10.0

    return score


def _deduplicate_and_rank(candidates, raw_query, limit=8):
    """Remove duplicate suggestions and sort by relevance across providers."""
    ranked = sorted(candidates, key=lambda item: _score_suggestion(item, raw_query), reverse=True)
    cleaned = []
    seen_coords = set()
    seen_labels = set()

    for item in ranked:
        coord_key = (item["name"].lower(), round(item["lat"], 2), round(item["lon"], 2))
        label_key = item["formatted_address"].lower()
        if coord_key in seen_coords or label_key in seen_labels:
            continue
        seen_coords.add(coord_key)
        seen_labels.add(label_key)

        cleaned.append({
            "name": item["name"],
            "locality": item["locality"],
            "district": item["district"],
            "state": item["state"],
            "pincode": item["pincode"],
            "place_type": item["place_type"],
            "formatted_address": item["formatted_address"],
            "lat": item["lat"],
            "lon": item["lon"],
            "provider": item["provider"],
        })
        if len(cleaned) >= limit:
            break
    return cleaned


def suggest_indian_locations(query):
    """
    Return up to 8 matching Indian locations for live autocomplete dropdowns.
    Supports states, districts, cities, towns, villages, localities, streets,
    sectors/blocks, landmarks, railway stations, bus stands, and Indian PIN codes.
    """
    if not query or not isinstance(query, str):
        return []
    stripped = query.strip()
    if len(stripped) < 2:
        return []

    try:
        cleaned_query = _clean_indian_query(stripped)
    except WeatherAPIError:
        return []

    cache_key = cleaned_query.lower()
    if cache_key in _SUGGEST_CACHE:
        return _SUGGEST_CACHE[cache_key]

    candidates = []

    # 1. Optional commercial autocomplete providers if configured in .env
    candidates.extend(_geocode_geoapify(cleaned_query))
    if len(candidates) < 4:
        candidates.extend(_geocode_locationiq(cleaned_query))

    # 2. Built-in high-speed prefix autocomplete for Indian cities & towns
    if len(candidates) < 6 and "," not in cleaned_query and not PINCODE_PATTERN.match(cleaned_query):
        candidates.extend(_geocode_open_meteo(cleaned_query))

    # 3. Comprehensive India-wide Nominatim search (localities, streets, PINs, stations, villages)
    should_call_nominatim = (
        len(candidates) < 4
        or "," in cleaned_query
        or PINCODE_PATTERN.match(cleaned_query)
        or len(cleaned_query) >= 5
    )
    if should_call_nominatim:
        candidates.extend(_geocode_nominatim(cleaned_query))

    # 4. OpenWeatherMap Geocoding fallback
    if len(candidates) < 2:
        candidates.extend(_geocode_openweathermap(cleaned_query))

    # 5. Offline known-city fallback if external geocoders were unreachable
    if not candidates:
        for known_key, (known_name, k_dist, k_state, k_lat, k_lon) in KNOWN_CITY_COORDS.items():
            if cache_key in known_key:
                candidates.append({
                    "name": known_name,
                    "locality": "",
                    "district": k_dist,
                    "state": k_state,
                    "pincode": "",
                    "place_type": "City",
                    "formatted_address": f"{known_name}, {k_state}, India",
                    "lat": round(k_lat, 5),
                    "lon": round(k_lon, 5),
                    "provider": "RainCast India Index",
                    "_raw_class": "place",
                    "_raw_type": "city",
                    "_importance": 0.5,
                })

    result = _deduplicate_and_rank(candidates, cleaned_query, limit=8)
    if len(_SUGGEST_CACHE) > 250:
        _SUGGEST_CACHE.clear()
    _SUGGEST_CACHE[cache_key] = result
    return result


def resolve_indian_location(query):
    """
    Resolve an Indian city, locality, landmark, street, or PIN code into exact
    coordinates and structured location details.
    """
    cleaned_query = _clean_indian_query(query)
    cache_key = cleaned_query.lower()
    if cache_key in _RESOLVE_CACHE:
        return _RESOLVE_CACHE[cache_key]

    known = KNOWN_CITY_COORDS.get(cache_key)
    if known:
        k_name, k_dist, k_state, k_lat, k_lon = known
        resolved = {
            "name": k_name,
            "locality": "",
            "district": k_dist,
            "state": k_state,
            "pincode": "",
            "place_type": "City",
            "formatted_address": f"{k_name}, {k_state}, India",
            "lat": k_lat,
            "lon": k_lon,
            "provider": "RainCast India Index",
        }
        _RESOLVE_CACHE[cache_key] = resolved
        return resolved

    candidates = []
    candidates.extend(_geocode_geoapify(cleaned_query))
    if not candidates:
        candidates.extend(_geocode_locationiq(cleaned_query))
    if not candidates:
        candidates.extend(_geocode_nominatim(cleaned_query))
    if not candidates:
        candidates.extend(_geocode_open_meteo(cleaned_query))
    if not candidates:
        candidates.extend(_geocode_openweathermap(cleaned_query))

    ranked = _deduplicate_and_rank(candidates, cleaned_query, limit=1)
    if not ranked:
        raise WeatherAPIError(
            f"Location '{cleaned_query}' was not found in India. Please try a nearby city, locality, or 6-digit PIN code.",
            status_code=404,
        )

    if len(_RESOLVE_CACHE) > 250:
        _RESOLVE_CACHE.clear()
    _RESOLVE_CACHE[cache_key] = ranked[0]
    return ranked[0]


def _request_openweathermap(url, query_label, lat=None, lon=None):
    """Execute an OpenWeatherMap request with clean error handling."""
    api_key = _get_api_key()
    params = {"units": "metric", "appid": api_key}
    if lat is not None and lon is not None:
        params["lat"] = lat
        params["lon"] = lon
    else:
        params["q"] = f"{query_label},IN"

    response = None
    last_exc = None
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, timeout=10)
            last_exc = None
            break
        except requests.exceptions.Timeout as exc:
            last_exc = WeatherAPIError(
                "OpenWeatherMap API request timed out. Please try again in a moment.",
                status_code=504,
            )
        except requests.exceptions.RequestException as exc:
            last_exc = WeatherAPIError(
                "Unable to connect to OpenWeatherMap API. Please check your internet connection.",
                status_code=503,
            )
        if attempt == 0:
            time.sleep(0.4)

    if last_exc is not None:
        raise last_exc

    if response.status_code == 401:
        raise WeatherAPIError(
            "Invalid or inactive OpenWeatherMap API key. Please verify OPENWEATHER_API_KEY in .env.",
            status_code=401,
        )
    if response.status_code == 404:
        raise WeatherAPIError(
            f"Location '{query_label}' was not found in India. Please check the spelling and try again.",
            status_code=404,
        )
    if response.status_code == 429:
        raise WeatherAPIError(
            "OpenWeatherMap API rate limit reached. Please wait a minute before retrying.",
            status_code=429,
        )
    if response.status_code != 200:
        raise WeatherAPIError(
            f"OpenWeatherMap API returned an unexpected error (HTTP {response.status_code}).",
            status_code=502,
        )

    try:
        return response.json()
    except ValueError as exc:
        raise WeatherAPIError(
            "Received an unreadable response from OpenWeatherMap API.",
            status_code=502,
        ) from exc


def _resolve_for_weather_call(location_query, lat=None, lon=None):
    """
    Determine exact Indian coordinates when possible before querying weather APIs.
    Returns (cleaned_label, lat_float_or_none, lon_float_or_none, resolved_meta_or_none).
    """
    cleaned = _clean_indian_query(location_query)
    lat_f, lon_f = _parse_indian_coords(lat, lon)
    if lat_f is not None and lon_f is not None:
        return cleaned, lat_f, lon_f, None

    # For simple single-city names already known to OWM, allow direct OWM query first
    # unless it's a PIN code, multi-part address, or locality likely needing geocoding.
    if "," not in cleaned and not PINCODE_PATTERN.match(cleaned):
        known = KNOWN_CITY_COORDS.get(cleaned.lower())
        if known:
            return known[0], known[3], known[4], {
                "name": known[0],
                "district": known[1],
                "state": known[2],
                "formatted_address": f"{known[0]}, {known[2]}, India",
                "provider": "RainCast India Index",
            }
        return cleaned, None, None, None

    resolved = resolve_indian_location(cleaned)
    return resolved["name"], resolved["lat"], resolved["lon"], resolved


def _get_current_weather_open_meteo(display_name, lat, lon, fallback_reason, location_meta=None):
    """Fetch genuine real-time weather from Open-Meteo Live Forecast API."""
    try:
        resp = requests.get(
            OPEN_METEO_FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "timezone": "Asia/Kolkata",
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,dew_point_2m,"
                    "is_day,rain,weather_code,cloud_cover,pressure_msl,wind_speed_10m,wind_direction_10m"
                ),
            },
            timeout=10,
        )
        resp.raise_for_status()
        payload = resp.json()
    except requests.exceptions.Timeout as exc:
        raise WeatherAPIError(
            "Live weather API request timed out. Please try again in a moment.",
            status_code=504,
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise WeatherAPIError(
            "Unable to connect to live weather services. Please check your internet connection.",
            status_code=503,
        ) from exc

    current = payload.get("current", {})
    time_str = current.get("time")
    observed_dt = (
        datetime.fromisoformat(time_str).replace(tzinfo=IST_TZ)
        if time_str
        else datetime.now(IST_TZ)
    )

    desc, condition, icon = _wmo_to_weather_info(
        current.get("weather_code"),
        is_day=current.get("is_day", 1),
    )

    wind_speed = current.get("wind_speed_10m")
    wind_deg = current.get("wind_direction_10m")
    actual_rain = current.get("rain")

    return {
        "city": display_name,
        "country": "IN",
        "coordinates": {"lat": lat, "lon": lon},
        "location_details": location_meta,
        "temperature": round(float(current["temperature_2m"]), 1) if current.get("temperature_2m") is not None else None,
        "feels_like": round(float(current["apparent_temperature"]), 1) if current.get("apparent_temperature") is not None else None,
        "humidity": int(round(current["relative_humidity_2m"])) if current.get("relative_humidity_2m") is not None else None,
        "pressure": int(round(current["pressure_msl"])) if current.get("pressure_msl") is not None else None,
        "wind_speed": round(float(wind_speed), 1) if wind_speed is not None else None,
        "wind_deg": wind_deg,
        "wind_direction": degrees_to_cardinal(wind_deg),
        "cloud_coverage": int(round(current["cloud_cover"])) if current.get("cloud_cover") is not None else None,
        "dew_point": round(float(current["dew_point_2m"]), 2) if current.get("dew_point_2m") is not None else None,
        "dew_point_source": "Measured / Open-Meteo",
        "description": desc,
        "condition": condition,
        "icon": icon,
        "actual_rain_1h_mm": round(float(actual_rain), 2) if actual_rain is not None else None,
        "actual_rain_3h_mm": None,
        "observed_at": observed_dt.strftime("%d %b %Y, %I:%M %p IST"),
        "hour": observed_dt.hour,
        "month": observed_dt.month,
        "season": month_to_season(observed_dt.month),
        "data_source": "Open-Meteo Live Weather API",
        "api_notice": fallback_reason,
    }


def _get_forecast_open_meteo(display_name, lat, lon, fallback_reason):
    """Fetch 3-hourly live forecast from Open-Meteo Forecast API."""
    try:
        resp = requests.get(
            OPEN_METEO_FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "timezone": "Asia/Kolkata",
                "hourly": (
                    "temperature_2m,relative_humidity_2m,precipitation_probability,"
                    "rain,weather_code,cloud_cover,pressure_msl,wind_speed_10m,is_day"
                ),
                "forecast_days": 5,
            },
            timeout=10,
        )
        resp.raise_for_status()
        hourly = resp.json().get("hourly", {})
    except requests.exceptions.Timeout as exc:
        raise WeatherAPIError(
            "Forecast service request timed out. Please try again in a moment.",
            status_code=504,
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise WeatherAPIError(
            "Unable to connect to forecast services. Please check your internet connection.",
            status_code=503,
        ) from exc

    times = hourly.get("time", [])
    now_ist = datetime.now(IST_TZ)
    forecast_items = []

    for idx, t_str in enumerate(times):
        slot_dt = datetime.fromisoformat(t_str).replace(tzinfo=IST_TZ)
        if slot_dt < now_ist or slot_dt.hour % 3 != 0:
            continue

        is_day_val = _safe_at(hourly.get("is_day"), idx)
        desc, _, icon = _wmo_to_weather_info(
            _safe_at(hourly.get("weather_code"), idx),
            is_day=1 if is_day_val is None else is_day_val,
        )

        rain_series = hourly.get("rain") or []
        rain_3h = 0.0
        has_rain_val = False
        for offset in range(3):
            val = _safe_at(rain_series, idx + offset)
            if val is not None:
                rain_3h += float(val)
                has_rain_val = True

        temp_val = _safe_at(hourly.get("temperature_2m"), idx)
        hum_val = _safe_at(hourly.get("relative_humidity_2m"), idx)
        pres_val = _safe_at(hourly.get("pressure_msl"), idx)
        wind_val = _safe_at(hourly.get("wind_speed_10m"), idx)
        cloud_val = _safe_at(hourly.get("cloud_cover"), idx)
        pop_val = _safe_at(hourly.get("precipitation_probability"), idx)

        forecast_items.append({
            "date_time": slot_dt.strftime("%a, %d %b %Y • %I:%M %p IST"),
            "date_label": slot_dt.strftime("%a, %d %b"),
            "time_label": slot_dt.strftime("%I:%M %p"),
            "temperature": round(float(temp_val), 1) if temp_val is not None else None,
            "humidity": int(round(hum_val)) if hum_val is not None else None,
            "pressure": int(round(pres_val)) if pres_val is not None else None,
            "wind_speed": round(float(wind_val), 1) if wind_val is not None else None,
            "cloud_coverage": int(round(cloud_val)) if cloud_val is not None else None,
            "description": desc,
            "icon": icon,
            "rain_probability_pct": int(round(pop_val)) if pop_val is not None else None,
            "rain_3h_mm": round(rain_3h, 2) if has_rain_val else None,
        })

        if len(forecast_items) >= 40:
            break

    return {
        "city": display_name,
        "country": "IN",
        "items": forecast_items,
        "data_source": "Open-Meteo Forecast API",
        "api_notice": fallback_reason,
    }


def get_current_weather(city, lat=None, lon=None):
    """
    Fetch live current weather conditions for any Indian location (city, town,
    village, locality, street, sector, landmark, railway station, or PIN code).
    Uses exact coordinates when available and queries OpenWeatherMap first.
    """
    label, lat_f, lon_f, resolved_meta = _resolve_for_weather_call(city, lat=lat, lon=lon)

    try:
        try:
            data = _request_openweathermap(OWM_CURRENT_URL, label, lat=lat_f, lon=lon_f)
        except WeatherAPIError as exc:
            if exc.status_code == 404 and lat_f is None:
                resolved_meta = resolve_indian_location(label)
                label = resolved_meta["name"]
                lat_f, lon_f = resolved_meta["lat"], resolved_meta["lon"]
                data = _request_openweathermap(OWM_CURRENT_URL, label, lat=lat_f, lon=lon_f)
            else:
                raise
    except WeatherAPIError as exc:
        if exc.status_code in (401, 503) and "internet connection" not in exc.message.lower():
            if lat_f is None or lon_f is None:
                resolved_meta = resolve_indian_location(label)
                label = resolved_meta["name"]
                lat_f, lon_f = resolved_meta["lat"], resolved_meta["lon"]
            notice = (
                "OpenWeatherMap API key is currently inactive/pending activation (HTTP 401). "
                "Showing genuine live Indian weather from Open-Meteo; OpenWeatherMap will be "
                "used automatically once your key activates."
                if exc.status_code == 401
                else "OpenWeatherMap API key is not configured yet. Showing genuine live Indian weather from Open-Meteo."
            )
            return _get_current_weather_open_meteo(label, lat_f, lon_f, notice, location_meta=resolved_meta)
        raise

    country = data.get("sys", {}).get("country")
    if country != "IN":
        raise WeatherAPIError(
            "Location returned is outside India. RainCast AI supports Indian locations only.",
            status_code=400,
        )

    main = data.get("main", {})
    wind = data.get("wind", {})
    clouds = data.get("clouds", {})
    rain = data.get("rain", {})
    weather_list = data.get("weather") or [{}]
    weather_info = weather_list[0]

    dt_utc = data.get("dt")
    observed_dt = (
        datetime.fromtimestamp(dt_utc, tz=timezone.utc).astimezone(IST_TZ)
        if dt_utc is not None
        else datetime.now(IST_TZ)
    )

    wind_speed_ms = wind.get("speed")
    wind_speed_kmh = round(float(wind_speed_ms) * 3.6, 1) if wind_speed_ms is not None else None
    wind_deg = wind.get("deg")

    owm_station_name = data.get("name", label)
    if resolved_meta and label.lower() not in owm_station_name.lower():
        display_city = f"{label} ({owm_station_name})"
    elif lat_f is not None and label.lower() not in owm_station_name.lower():
        display_city = f"{label} ({owm_station_name})"
    else:
        display_city = owm_station_name

    return {
        "city": display_city,
        "country": "IN",
        "coordinates": {
            "lat": data.get("coord", {}).get("lat", lat_f),
            "lon": data.get("coord", {}).get("lon", lon_f),
        },
        "location_details": resolved_meta,
        "temperature": round(float(main["temp"]), 1) if main.get("temp") is not None else None,
        "feels_like": round(float(main["feels_like"]), 1) if main.get("feels_like") is not None else None,
        "humidity": int(main["humidity"]) if main.get("humidity") is not None else None,
        "pressure": int(main["pressure"]) if main.get("pressure") is not None else None,
        "wind_speed": wind_speed_kmh,
        "wind_deg": wind_deg,
        "wind_direction": degrees_to_cardinal(wind_deg),
        "cloud_coverage": int(clouds["all"]) if clouds.get("all") is not None else None,
        "dew_point": None,
        "dew_point_source": "Derived (Magnus)",
        "description": str(weather_info.get("description", "Unavailable")).title(),
        "condition": weather_info.get("main", "Unknown"),
        "icon": weather_info.get("icon", ""),
        "actual_rain_1h_mm": rain.get("1h"),
        "actual_rain_3h_mm": rain.get("3h"),
        "observed_at": observed_dt.strftime("%d %b %Y, %I:%M %p IST"),
        "hour": observed_dt.hour,
        "month": observed_dt.month,
        "season": month_to_season(observed_dt.month),
        "data_source": "OpenWeatherMap API",
        "api_notice": None,
    }


def get_weather_forecast(city, lat=None, lon=None):
    """
    Fetch official 5-day / 3-hour weather forecast for any Indian location.
    Uses exact coordinates when available and queries OpenWeatherMap first.
    """
    label, lat_f, lon_f, resolved_meta = _resolve_for_weather_call(city, lat=lat, lon=lon)

    try:
        try:
            data = _request_openweathermap(OWM_FORECAST_URL, label, lat=lat_f, lon=lon_f)
        except WeatherAPIError as exc:
            if exc.status_code == 404 and lat_f is None:
                resolved_meta = resolve_indian_location(label)
                label = resolved_meta["name"]
                lat_f, lon_f = resolved_meta["lat"], resolved_meta["lon"]
                data = _request_openweathermap(OWM_FORECAST_URL, label, lat=lat_f, lon=lon_f)
            else:
                raise
    except WeatherAPIError as exc:
        if exc.status_code in (401, 503) and "internet connection" not in exc.message.lower():
            if lat_f is None or lon_f is None:
                resolved_meta = resolve_indian_location(label)
                label = resolved_meta["name"]
                lat_f, lon_f = resolved_meta["lat"], resolved_meta["lon"]
            notice = (
                "OpenWeatherMap API key is currently inactive/pending activation (HTTP 401). "
                "Showing genuine 3-hourly Indian forecast from Open-Meteo; OpenWeatherMap will "
                "be used automatically once your key activates."
                if exc.status_code == 401
                else "OpenWeatherMap API key is not configured yet. Showing genuine 3-hourly Indian forecast from Open-Meteo."
            )
            return _get_forecast_open_meteo(label, lat_f, lon_f, notice)
        raise

    city_info = data.get("city", {})
    if city_info.get("country") != "IN":
        raise WeatherAPIError(
            "Forecast location is outside India. RainCast AI supports Indian locations only.",
            status_code=400,
        )

    forecast_items = []
    for entry in data.get("list", []):
        dt_utc = entry.get("dt")
        slot_dt = (
            datetime.fromtimestamp(dt_utc, tz=timezone.utc).astimezone(IST_TZ)
            if dt_utc is not None
            else None
        )
        main = entry.get("main", {})
        wind = entry.get("wind", {})
        clouds = entry.get("clouds", {})
        rain = entry.get("rain", {})
        weather_info = (entry.get("weather") or [{}])[0]

        wind_ms = wind.get("speed")
        pop = entry.get("pop")

        forecast_items.append({
            "date_time": slot_dt.strftime("%a, %d %b %Y • %I:%M %p IST") if slot_dt else entry.get("dt_txt", ""),
            "date_label": slot_dt.strftime("%a, %d %b") if slot_dt else "",
            "time_label": slot_dt.strftime("%I:%M %p") if slot_dt else "",
            "temperature": round(float(main["temp"]), 1) if main.get("temp") is not None else None,
            "humidity": int(main["humidity"]) if main.get("humidity") is not None else None,
            "pressure": int(main["pressure"]) if main.get("pressure") is not None else None,
            "wind_speed": round(float(wind_ms) * 3.6, 1) if wind_ms is not None else None,
            "cloud_coverage": int(clouds["all"]) if clouds.get("all") is not None else None,
            "description": str(weather_info.get("description", "Unavailable")).title(),
            "icon": weather_info.get("icon", ""),
            "rain_probability_pct": round(float(pop) * 100) if pop is not None else None,
            "rain_3h_mm": round(float(rain["3h"]), 2) if rain.get("3h") is not None else None,
        })

    owm_city_name = city_info.get("name", label)
    if resolved_meta and label.lower() not in owm_city_name.lower():
        display_city = f"{label} ({owm_city_name})"
    elif lat_f is not None and label.lower() not in owm_city_name.lower():
        display_city = f"{label} ({owm_city_name})"
    else:
        display_city = owm_city_name

    return {
        "city": display_city,
        "country": "IN",
        "items": forecast_items,
        "data_source": "OpenWeatherMap API",
        "api_notice": None,
    }
