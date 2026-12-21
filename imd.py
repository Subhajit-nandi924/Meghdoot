"""Official Indian weather alerts (IMD / NDMA SACHET CAP feed) and live IMD Doppler radar."""

import json
import math
import os
import re
import threading
import time
from urllib.parse import quote

import requests
from dotenv import load_dotenv

load_dotenv()

IMD_API_BASE_URL = os.getenv("IMD_API_BASE_URL", "https://mausam.imd.gov.in/api").rstrip("/")
IMD_DISTRICT_WARNING_URL = f"{IMD_API_BASE_URL}/warnings_district_api.php"
IMD_DISTRICT_NOWCAST_URL = f"{IMD_API_BASE_URL}/nowcast_district_api.php"
SACHET_ALERTS_URL = "https://sachet.ndma.gov.in/cap_public_website/FetchAllAlertDetails"

# Active IMD Doppler Weather Radar stations and composite reflectivity (CAZ) filenames
# Verified directly from https://mausam.imd.gov.in/imd_latest/contents/index_radar.php
IMD_RADAR_STATIONS = [
    {"name": "Kolkata", "code": "kol", "lat": 22.5726, "lon": 88.3639},
    {"name": "Delhi", "code": "delhi", "lat": 28.5632, "lon": 77.1912},
    {"name": "Mumbai (Veravali)", "code": "vrv", "lat": 19.7343, "lon": 72.8763},
    {"name": "Chennai", "code": "cni", "lat": 13.0827, "lon": 80.2707},
    {"name": "Hyderabad", "code": "hyd", "lat": 17.3850, "lon": 78.4867},
    {"name": "Bhopal", "code": "bhp", "lat": 23.2599, "lon": 77.4126},
    {"name": "Lucknow", "code": "lkn", "lat": 26.8467, "lon": 80.9462},
    {"name": "Patna", "code": "ptn", "lat": 25.5941, "lon": 85.1376},
    {"name": "Nagpur", "code": "ngp", "lat": 21.1458, "lon": 79.0882},
    {"name": "Kochi", "code": "koc", "lat": 9.9312, "lon": 76.2673},
    {"name": "Thiruvananthapuram", "code": "tvm", "lat": 8.5241, "lon": 76.9366},
    {"name": "Goa", "code": "goa", "lat": 15.4909, "lon": 73.8278},
    {"name": "Visakhapatnam", "code": "vsk", "lat": 17.6868, "lon": 83.2185},
    {"name": "Agartala", "code": "agt", "lat": 23.8315, "lon": 91.2868},
    {"name": "Sohra (Cherrapunji)", "code": "cpj", "lat": 25.2702, "lon": 91.7323},
    {"name": "Mohanbari", "code": "mbr", "lat": 27.4728, "lon": 94.9120},
    {"name": "Gopalpur", "code": "gop", "lat": 19.2647, "lon": 84.8620},
    {"name": "Paradip", "code": "pdp", "lat": 20.3166, "lon": 86.6114},
    {"name": "Machilipatnam", "code": "mpt", "lat": 16.1905, "lon": 81.1362},
    {"name": "Karaikal", "code": "kkl", "lat": 10.9254, "lon": 79.8380},
    {"name": "Sriharikota", "code": "shr", "lat": 13.7259, "lon": 80.2266},
    {"name": "Mukteshwar", "code": "mks", "lat": 29.4604, "lon": 79.6558},
]

_RADAR_COVERAGE_KM = 350.0
_SACHET_CACHE_TTL_SEC = 300.0
_SACHET_LOCK = threading.Lock()
_SACHET_CACHE = {"ts": 0.0, "data": None}


def _normalize_name(value):
    return " ".join(str(value or "").strip().lower().split())


def _haversine_km(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance between two coordinates in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def _load_mapping(env_name):
    raw_value = os.getenv(env_name, "").strip()
    if not raw_value:
        return {}
    try:
        mapping = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{env_name} must contain a valid JSON object.") from exc
    if not isinstance(mapping, dict):
        raise ValueError(f"{env_name} must contain a JSON object.")
    return {_normalize_name(key): value for key, value in mapping.items()}


def _district_id(weather_data):
    location = weather_data.get("location_details") or {}
    district = location.get("district") or weather_data.get("city")
    mapping = _load_mapping("IMD_DISTRICT_ID_MAP")
    if not mapping:
        return None, district
    for candidate in (location.get("district"), weather_data.get("city"), location.get("state")):
        match = mapping.get(_normalize_name(candidate))
        if match:
            return match, candidate
    return None, district


def _radar_code(weather_data):
    location = weather_data.get("location_details") or {}
    mapping = _load_mapping("IMD_RADAR_CODE_MAP")
    for candidate in (location.get("district"), location.get("state"), weather_data.get("city")):
        code = mapping.get(_normalize_name(candidate))
        if code:
            return str(code)
    return None


def _find_nearest_imd_radar(weather_data):
    """Locate the closest active IMD Doppler radar station within coverage (~350 km)."""
    coords = weather_data.get("coordinates") or {}
    lat = coords.get("lat")
    lon = coords.get("lon")
    if lat is not None and lon is not None:
        try:
            lat_f, lon_f = float(lat), float(lon)
        except (TypeError, ValueError):
            lat_f, lon_f = None, None
        if lat_f is not None and lon_f is not None:
            best_station = None
            best_dist = None
            for station in IMD_RADAR_STATIONS:
                dist = _haversine_km(lat_f, lon_f, station["lat"], station["lon"])
                if best_dist is None or dist < best_dist:
                    best_dist = dist
                    best_station = station
            if best_station and best_dist <= _RADAR_COVERAGE_KM:
                return best_station, round(best_dist, 1)

    # Secondary match by station name if coordinates weren't supplied
    location = weather_data.get("location_details") or {}
    candidates = {
        _normalize_name(weather_data.get("city")),
        _normalize_name(location.get("district")),
        _normalize_name(location.get("state")),
    }
    for station in IMD_RADAR_STATIONS:
        st_name = _normalize_name(station["name"].split("(")[0])
        if st_name in candidates:
            return station, 0.0
    return None, None


def _records(payload):
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "results", "warnings", "nowcast"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        return [payload]
    return []


def _normalize_alert(record, source):
    title_keys = ("title", "headline", "event", "warning", "alert", "category")
    description_keys = ("description", "warning_text", "message", "forecast", "details")
    title = next((str(record[key]).strip() for key in title_keys if record.get(key)), None)
    description = next(
        (str(record[key]).strip() for key in description_keys if record.get(key)),
        None,
    )
    if title is None:
        title = next(
            (f"{key}: {value}" for key, value in record.items()
             if key.lower().startswith("day") and value),
            "IMD district warning",
        )
    if description is None:
        ignored = {"id", "district_id", "districtname", "district_name", "state"}
        values = [
            f"{key}: {value}"
            for key, value in record.items()
            if key.lower() not in ignored and key.lower() not in title_keys
            and isinstance(value, (str, int, float)) and str(value).strip()
        ]
        description = "; ".join(values)[:1000] or "Official IMD district bulletin."
    return {
        "title": title[:200],
        "description": description[:1000],
        "severity": str(record.get("severity") or record.get("color") or ""),
        "severity_color": str(record.get("severity_color") or "").lower(),
        "valid_from": str(record.get("valid_from") or record.get("from") or ""),
        "valid_until": str(record.get("valid_until") or record.get("to") or ""),
        "source": source,
    }


def _fetch_feed(url, district_id, source):
    try:
        response = requests.get(url, params={"id": district_id}, timeout=8)
        if response.status_code == 401 or response.status_code == 403:
            return [], f"{source} access is restricted by IMD for this server."
        response.raise_for_status()
        payload = response.json()
    except requests.exceptions.RequestException as exc:
        return [], f"{source} could not be reached ({exc.__class__.__name__})."
    except ValueError:
        return [], f"{source} returned invalid JSON."
    return [_normalize_alert(item, source) for item in _records(payload)], None


def _get_sachet_all_alerts():
    """Fetch and cache active official CAP weather alerts from India's NDMA SACHET feed."""
    now = time.monotonic()
    with _SACHET_LOCK:
        if _SACHET_CACHE["data"] is not None and (now - _SACHET_CACHE["ts"]) < _SACHET_CACHE_TTL_SEC:
            return _SACHET_CACHE["data"], None

    try:
        response = requests.get(
            SACHET_ALERTS_URL,
            timeout=8,
            headers={"User-Agent": "RainCastAI/1.2 (India Weather Monitoring Web App)"},
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            payload = []
    except requests.exceptions.RequestException as exc:
        return None, f"Official Indian weather bulletin feed could not be reached ({exc.__class__.__name__})."
    except ValueError:
        return None, "Official Indian weather bulletin feed returned invalid JSON."

    with _SACHET_LOCK:
        _SACHET_CACHE["data"] = payload
        _SACHET_CACHE["ts"] = time.monotonic()
    return payload, None


def _parse_centroid(centroid_str):
    """Parse SACHET 'lon,lat' centroid string into (lat, lon) floats."""
    if not centroid_str or not isinstance(centroid_str, str) or "," not in centroid_str:
        return None, None
    try:
        lon_s, lat_s = centroid_str.split(",", 1)
        return float(lat_s.strip()), float(lon_s.strip())
    except (TypeError, ValueError):
        return None, None


def _word_match(term, text):
    if not term or len(term) < 3 or not text:
        return False
    return bool(re.search(rf"\b{re.escape(term)}\b", text, flags=re.IGNORECASE))


def _filter_sachet_alerts(all_alerts, weather_data):
    """Filter public NDMA SACHET CAP alerts to weather alerts relevant to the searched Indian location."""
    location = weather_data.get("location_details") or {}
    city_raw = str(weather_data.get("city") or "")
    city_clean = re.sub(r"\s*\([^)]*\)\s*", " ", city_raw).strip()

    local_terms = {
        t.strip().lower()
        for t in (city_clean, location.get("district"), location.get("locality"), location.get("name"))
        if t and len(str(t).strip()) >= 3
    }
    state_term = str(location.get("state") or "").strip().lower()

    coords = weather_data.get("coordinates") or {}
    lat_f = float(coords["lat"]) if coords.get("lat") is not None else None
    lon_f = float(coords["lon"]) if coords.get("lon") is not None else None

    matched = []
    for item in all_alerts:
        disaster_type = str(item.get("disaster_type") or "").strip()
        if disaster_type.lower() in ("pre fire", "forest fire"):
            continue

        area_desc = str(item.get("area_description") or "")
        warning_msg = str(item.get("warning_message") or "")
        combined_text = f"{area_desc} {warning_msg}"

        c_lat, c_lon = _parse_centroid(item.get("centroid"))
        dist_km = (
            _haversine_km(lat_f, lon_f, c_lat, c_lon)
            if (lat_f is not None and lon_f is not None and c_lat is not None and c_lon is not None)
            else None
        )

        is_local_match = any(_word_match(term, combined_text) for term in local_terms)
        is_state_match = (
            bool(state_term)
            and _word_match(state_term, combined_text)
            and (dist_km is None or dist_km <= 300.0)
        )
        is_nearby_match = dist_km is not None and dist_km <= 90.0

        if not (is_local_match or is_state_match or is_nearby_match):
            continue

        sev = str(item.get("severity") or "").strip()
        src = str(item.get("alert_source") or "NDMA / IMD").strip()
        title_parts = [p for p in (disaster_type, sev) if p]
        desc_parts = [warning_msg.strip()] if warning_msg.strip() else []
        if area_desc.strip():
            desc_parts.append(f"Area: {area_desc.strip()}")

        matched.append({
            "title": " — ".join(title_parts) if title_parts else "Official Weather Bulletin",
            "description": " | ".join(desc_parts)[:1000] if desc_parts else "Official Indian CAP weather advisory.",
            "severity": sev,
            "severity_color": str(item.get("severity_color") or "").lower(),
            "valid_from": str(item.get("effective_start_time") or ""),
            "valid_until": str(item.get("effective_end_time") or ""),
            "source": f"{src} (NDMA SACHET)",
            "_is_english": bool(warning_msg.isascii()),
        })

    # Prioritize English messages if duplicate bulletins exist
    matched.sort(key=lambda a: (0 if a.pop("_is_english", True) else 1))
    return matched[:6]


def get_imd_information(weather_data):
    """Fetch official Indian weather alerts (IMD/NDMA SACHET) and nearest live IMD Doppler radar."""
    district_id, district = _district_id(weather_data)
    explicit_radar_code = _radar_code(weather_data)
    tile_template = os.getenv("IMD_RADAR_TILE_URL_TEMPLATE", "").strip()
    coords = weather_data.get("coordinates") or {}

    # Preserve deterministic offline behavior when explicitly disabled without coordinates (e.g. unit tests)
    explicit_disabled = (
        os.environ.get("IMD_DISTRICT_ID_MAP") == ""
        and os.environ.get("IMD_RADAR_CODE_MAP") == ""
        and not coords
        and os.environ.get("IMD_PUBLIC_FEED_ENABLED", "").lower() != "true"
    )
    if explicit_disabled:
        return {
            "district": district,
            "alerts": [],
            "available": False,
            "notice": (
                "IMD alerts are not configured for this district. Set IMD_DISTRICT_ID_MAP "
                "with the district name and its official IMD district ID."
            ),
            "radar": {
                "available": False,
                "image_url": None,
                "tile_url": None,
                "station_name": None,
                "distance_km": None,
            },
        }

    # 1. Resolve Radar Image (explicit override takes precedence, otherwise auto-select nearest IMD DWR)
    radar_image_url = None
    radar_station_name = None
    radar_distance_km = None
    radar_code_for_tile = explicit_radar_code

    if explicit_radar_code:
        radar_image_url = f"https://mausam.imd.gov.in/{quote(explicit_radar_code, safe='')}_latest_ref.png"
        radar_station_name = district or weather_data.get("city")
    else:
        nearest_station, distance_km = _find_nearest_imd_radar(weather_data)
        if nearest_station:
            radar_code_for_tile = nearest_station["code"]
            radar_image_url = f"https://mausam.imd.gov.in/Radar/caz_{quote(nearest_station['code'], safe='')}.gif"
            radar_station_name = nearest_station["name"]
            radar_distance_km = distance_km

    result = {
        "district": district,
        "alerts": [],
        "available": False,
        "notice": None,
        "radar": {
            "available": bool(radar_image_url),
            "image_url": radar_image_url,
            "tile_url": (
                tile_template.replace("{radar_code}", quote(radar_code_for_tile, safe=""))
                if (tile_template and radar_code_for_tile)
                else None
            ),
            "station_name": radar_station_name,
            "distance_km": radar_distance_km,
        },
    }

    # 2. Try direct IMD district endpoints only when IMD_DISTRICT_ID_MAP explicitly maps this district
    if district_id:
        notices = []
        for url, source in (
            (IMD_DISTRICT_WARNING_URL, "IMD district warnings"),
            (IMD_DISTRICT_NOWCAST_URL, "IMD district nowcast"),
        ):
            alerts, notice = _fetch_feed(url, district_id, source)
            result["alerts"].extend(alerts)
            if notice:
                notices.append(notice)

        result["available"] = bool(result["alerts"])
        if result["available"]:
            result["notice"] = "Official IMD district bulletin data."
            return result
        if notices and all("restricted" not in n.lower() for n in notices):
            result["notice"] = "No active IMD bulletin entries were returned for this district."
            return result

    # 3. Automatic public Indian Government CAP weather feed (NDMA SACHET / IMD & SDMA bulletins)
    all_sachet, sachet_err = _get_sachet_all_alerts()
    if sachet_err:
        result["notice"] = (
            "Official district weather bulletin feed is temporarily unavailable. "
            "Upcoming forecast alerts above are still active."
        )
        return result

    matched_alerts = _filter_sachet_alerts(all_sachet or [], weather_data)
    result["alerts"] = matched_alerts
    result["available"] = bool(matched_alerts)

    loc_label = district or weather_data.get("city") or "this location"
    if result["available"]:
        result["notice"] = "Official regional weather warnings retrieved from NDMA SACHET (IMD & SDMA CAP bulletins)."
    else:
        result["notice"] = f"No active official IMD / NDMA weather warnings reported for {loc_label} right now."
    return result
