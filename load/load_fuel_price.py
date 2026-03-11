import csv
import json
import time
import logging
from typing import Optional, Tuple, Iterable, Dict, Any


import requests
import os
import sys

# Setup Django environment
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Job_Spotter.settings')
import django
django.setup()

from django.conf import settings
from django.db import transaction
from api.models import FuelPrice

logger = logging.getLogger(__name__)


class GeocoderError(Exception):
    pass


def geocode_graphhopper(query: str, locale: str = "en", limit: int = 1, timeout: int = 10) -> Tuple[Optional[float], Optional[float], Dict[str, Any]]:
    """
    Geocode a free-text address/place using GraphHopper Geocoding API.
    Returns (lat, lon, raw_hit) or (None, None, {}).
    """
    api_key = getattr(settings, "GRAPHHOPPER_API_KEY", None)
    if not api_key:
        raise GeocoderError("GRAPHHOPPER_API_KEY is not set in settings")

    url = "https://graphhopper.com/api/1/geocode"
    params = {"q": query, "locale": locale, "limit": limit, "key": api_key}
    try:
        r = requests.get(url, params=params, timeout=timeout)
        r.raise_for_status()
        data = r.json() or {}
        hits = data.get("hits") or []
        if not hits:
            return None, None, {}
        hit = hits[0]
        point = hit.get("point") or {}
        lat = point.get("lat")
        lng = point.get("lng")
        if lat is None or lng is None:
            return None, None, hit
        return float(lat), float(lng), hit
    except requests.HTTPError as e:
        logger.warning("GraphHopper geocode HTTP error: %s - %s", e, getattr(e.response, "text", ""))
        return None, None, {}
    except Exception as e:
        logger.exception("GraphHopper geocode error: %s", e)
        return None, None, {}


def rate_limiter(sleep_s: float):
    """
    Simple rate limiter between calls. Adjust if needed based on your quota.
    """
    if sleep_s and sleep_s > 0:
        time.sleep(sleep_s)


def iter_input_rows_from_csv(path: str, encoding: str = "utf-8") -> Iterable[Dict[str, Any]]:
    with open(path, "r", encoding=encoding, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            yield row


def iter_input_rows_from_json(path: str, encoding: str = "utf-8") -> Iterable[Dict[str, Any]]:
    with open(path, "r", encoding=encoding) as f:
        data = json.load(f)
    if isinstance(data, list):
        for obj in data:
            yield obj
    elif isinstance(data, dict) and "items" in data:
        for obj in data["items"]:
            yield obj
    else:
        raise ValueError("Unsupported JSON format: expected list or dict with 'items'")


def normalize_coords(lat: Optional[float], lon: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
    """
    Ensure lat in [-90, 90], lon in [-180, 180], and swap if input likely reversed.
    """
    if lat is None or lon is None:
        return None, None
    try:
        a, b = float(lat), float(lon)
    except Exception:
        return None, None
    # If values look swapped (first looks like lon, second like lat), swap
    if abs(a) > 90 and abs(b) <= 90:
        a, b = b, a
    # Clamp lon to [-180, 180]
    if abs(b) > 180:
        b = ((b + 180) % 360) - 180
    # Validate
    if abs(a) > 90:
        return None, None
    return a, b


def build_full_address(row: Dict[str, Any]) -> str:
    parts = []
    for key in ("address", "city", "state", "zipcode", "country"):
        val = row.get(key) or row.get(key.upper())
        if val:
            parts.append(str(val).strip())
    return ", ".join(parts)


def to_float(v: Any) -> Optional[float]:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None


@transaction.atomic
def ingest_fuel_prices(
    rows: Iterable[Dict[str, Any]],
    *,
    geocode_missing_only: bool = True,
    geocode_rate_limit_s: float = 0.15,
    default_locale: str = "en",
    update_fields: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """
    Ingest rows of fuel price data.
    - If latitude/longitude are missing or invalid, geocode using GraphHopper.
    - Upsert FuelPrice by truckstop_id if provided, else fall back to a natural key (name+address+city+state).
    - Returns stats: inserted, updated, geocoded, failed.

    update_fields: iterable of fields to update when record exists. If None, updates common fields by defaults in update_or_create.
    """
    inserted = 0
    updated = 0
    geocoded = 0
    failed = 0

    for idx, row in enumerate(rows, start=1):
        ext_id = row.get("truckstop_id") or row.get("id") or row.get("external_id")
        # Support CSV keys
        name = (row.get("name") or row.get("Truckstop Name") or "").strip()
        address = (row.get("address") or row.get("Address") or "").strip()
        city = (row.get("city") or row.get("City") or "").strip()
        state = (row.get("state") or row.get("State") or "").strip()
        price = to_float(row.get("price") or row.get("Retail Price"))
        lat = to_float(row.get("latitude"))
        lon = to_float(row.get("longitude"))

        lat, lon = normalize_coords(lat, lon)

        if not geocode_missing_only or lat is None or lon is None:
            # Need geocoding
            query = None
            # Try full address
            if address and name:
                query = f"{name}, {address}, {city}, {state}"
            elif name:
                query = f"{name}, {city}, {state}"
            elif address:
                query = f"{address}, {city}, {state}"
            elif city and state:
                query = f"{city}, {state}"
            else:
                logger.warning("Row %d missing address/name for geocoding; skipping", idx)
                failed += 1
                continue
            glat, glon, _ = geocode_graphhopper(query, locale=default_locale)
            if glat is None or glon is None:
                logger.warning("Row %d geocoding failed for '%s'; skipping", idx, query)
                failed += 1
                continue
            lat, lon = glat, glon
            geocoded += 1
            rate_limiter(geocode_rate_limit_s)

        defaults = {
            "name": name,
            "address": address,
            "city": city,
            "state": state,
            "latitude": lat,
            "longitude": lon,
            "price": price if price is not None else 0.0,
        }

        try:
            if ext_id:
                obj, created = FuelPrice.objects.update_or_create(
                    truckstop_id=str(ext_id),
                    defaults=defaults,
                )
            else:
                # Natural key fallback
                obj, created = FuelPrice.objects.update_or_create(
                    name=name,
                    address=address,
                    city=city,
                    state=state,
                    defaults=defaults,
                )
        except Exception as e:
            logger.error(f"Row {idx} insertion failed: {e}, data: {row}")
            failed += 1
            continue

        if created:
            inserted += 1
        else:
            if update_fields:
                # Apply restricted updates
                for f in update_fields:
                    if f in defaults:
                        setattr(obj, f, defaults[f])
                obj.save(update_fields=list(update_fields))
            updated += 1

        if idx % 500 == 0:
            logger.info("Processed %d rows (inserted=%d updated=%d geocoded=%d failed=%d)", idx, inserted, updated, geocoded, failed)

    logger.info("Done. inserted=%d updated=%d geocoded=%d failed=%d", inserted, updated, geocoded, failed)
    return {"inserted": inserted, "updated": updated, "geocoded": geocoded, "failed": failed}


def load_from_csv(path: str, **kwargs) -> Dict[str, Any]:
    return ingest_fuel_prices(iter_input_rows_from_csv(path), **kwargs)


def load_from_json(path: str, **kwargs) -> Dict[str, Any]:
    return ingest_fuel_prices(iter_input_rows_from_json(path), **kwargs)


if __name__ == "__main__":
    path = "doc/fuel-prices-for-be-assessment.csv"
    stats = load_from_csv(path, geocode_missing_only=True, geocode_rate_limit_s=0.15)