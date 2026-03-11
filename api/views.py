import math
import requests
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
import re
import logging
from api.serializers import RouteRequestSerializer
from api.models import FuelPrice
from django.shortcuts import render

# Constants
RANGE_KM = 500 * 1.60934
KM_PER_LITER = 10 * 1.60934 / 3.78541

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def geocode_place(place):
    """
    Geocode using GraphHopper Geocoding API.
    Returns (lat, lon) or (None, None) on failure.
    """
    try:
        api_key = getattr(settings, "GRAPHHOPPER_API_KEY", None)
        if not api_key:
            raise RuntimeError("GRAPHHOPPER_API_KEY manquant dans settings.")

        url = "https://graphhopper.com/api/1/geocode"
        params = {
            "q": place,
            "locale": "en",
            "limit": 1,
            "key": api_key,
        }
        r = requests.get(url, params=params, timeout=10)
        r.raise_for_status()
        data = r.json() or {}
        hits = data.get("hits", [])
        if not hits:
            return None, None
        hit = hits[0]
        point = hit.get("point") or {}
        lat = point.get("lat")
        lng = point.get("lng")
        if lat is None or lng is None:
            return None, None
        return float(lat), float(lng)
    except Exception as e:
        print(f"Geocoding error (GraphHopper): {e}")
        return None, None

def osrm_route(lat1, lon1, lat2, lon2):
    """
    Route using GraphHopper Routing API.
    Returns (geometry_geojson, distance_m) or (None, None) on failure.

    Note: GraphHopper returns points as lat,lon for GeoJSON when points_encoded=false (LineString coordinates will be [lon, lat]).
    We will normalize to the same format expected elsewhere in the code: geometry['coordinates'] as [lon, lat].
    """
    try:
        api_key = getattr(settings, "GRAPHHOPPER_API_KEY", None)
        if not api_key:
            raise RuntimeError("GRAPHHOPPER_API_KEY manquant dans settings.")

        url = "https://graphhopper.com/api/1/route"
        params = [
            ("point", f"{lat1},{lon1}"),
            ("point", f"{lat2},{lon2}"),
            ("profile", "car"),
            ("points_encoded", "false"),
            ("locale", "en"),
            ("calc_points", "true"),
            ("key", api_key),
        ]
        r = requests.get(url, params=params, timeout=20)
        r.raise_for_status()
        data = r.json() or {}
        paths = data.get("paths") or []
        if not paths:
            return None, None
        path = paths[0]
        distance_m = path.get("distance")
        points = path.get("points")
        if distance_m is None or not points:
            return None, None

        # GraphHopper returns GeoJSON-like structure when points_encoded=false:
        # points: {"type":"LineString","coordinates":[[lon,lat],...]} OR sometimes as {"coordinates":[[lon,lat],...]}
        # In practice, GraphHopper's "points" with points_encoded=false is a GeoJSON LineString (coordinates lon,lat already).
        # But to be safe, ensure we output "geometry" with type and coordinates as [lon,lat].
        geometry = None
        if isinstance(points, dict) and "coordinates" in points:
            coords = points["coordinates"]
            # Ensure coordinates are [lon, lat]; if they were [lat, lon], swap.
            # Heuristic: if |value|>90 assume it's longitude.
            normalized = []
            for pair in coords:
                if len(pair) >= 2:
                    a, b = float(pair[0]), float(pair[1])
                    # If appears as [lat, lon] (|a|<=90 and |b|<=180) we still can't be certain.
                    # GraphHopper's points for GeoJSON should already be [lon, lat]. We'll trust it.
                    normalized.append([a, b])
            geometry = {"type": "LineString", "coordinates": normalized}
        else:
            # Fallback: no coordinates structure, cannot proceed
            return None, None

        return geometry, float(distance_m)
    except Exception as e:
        print(f"GraphHopper routing error: {e}")
        return None, None

def cumulative_distances(coords):
    cum = [0.0]
    for i in range(1, len(coords)):
        lon1, lat1 = coords[i-1]
        lon2, lat2 = coords[i]
        d = haversine_km(lat1, lon1, lat2, lon2)
        cum.append(cum[-1] + d)
    return cum

@api_view(["POST"])
def route_with_fuel_stops(request):
    print("[route] Incoming request body:", request.data)
    serializer = RouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        print("[route] serializer invalid:", serializer.errors)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    start = serializer.validated_data["start"]
    end = serializer.validated_data["end"]
    print(f"[route] inputs: start='{start}', end='{end}'")

    try:
        def _parse_coords(text):
            try:
                parts = [p.strip() for p in text.split(",")]
                if len(parts) != 2:
                    return None, None
                return float(parts[0]), float(parts[1])
            except Exception as pe:
                print("[route] parse coords failed for:", text, "error:", pe)
                return None, None

        start_lat, start_lon = _parse_coords(start)
        end_lat, end_lon = _parse_coords(end)
        print(f"[route] after parse: start=({start_lat},{start_lon}) end=({end_lat},{end_lon})")

        if start_lat is None or start_lon is None:
            print("[geocode] start using GraphHopper for:", start)
            start_lat, start_lon = geocode_place(start)
        if end_lat is None or end_lon is None:
            print("[geocode] end using GraphHopper for:", end)
            end_lat, end_lon = geocode_place(end)

        print(f"[geocode] results: start=({start_lat},{start_lon}) end=({end_lat},{end_lon})")

        if None in (start_lat, start_lon, end_lat, end_lon):
            print("[geocode] failed, returning 400 geocoding_failed")
            return Response(
                {
                    "error": "geocoding_failed",
                    "message": "Impossible de géocoder le point de départ ou d’arrivée (vérifie les adresses et la clé GraphHopper).",
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    except Exception as e:
        print("[geocode] exception:", e)
        return Response({"error": "geocode", "message": str(e), "status_code": 400}, status=400)

    try:
        print("[route] calling GraphHopper route with:", (start_lat, start_lon), (end_lat, end_lon))
        geometry, distance_m = osrm_route(start_lat, start_lon, end_lat, end_lon)
        print("[route] GraphHopper response distance_m:", distance_m)
        if geometry is None:
            print("[routing] failed: GraphHopper returned no geometry for the given coordinates")
            return Response(
                {
                    "error": "routing_failed",
                    "message": "Impossible de calculer l’itinéraire entre ces deux points",
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    except Exception as e:
        print("[routing] exception:", e)
        return Response({"error": "routing", "message": str(e), "status_code": 500}, status=500)

    try:
        coords = geometry["coordinates"]  # list of [lon, lat]
        print("[route] coords length:", len(coords))
        cum_km = cumulative_distances(coords)
        total_km = distance_m / 1000.0
        total_miles = total_km * 0.621371
        print(f"[route] total: {total_km:.2f} km / {total_miles:.2f} mi")

        sample_interval_km = 25
        corridor_km = 1000
        print(f"[stations] sampling every {sample_interval_km} km within corridor {corridor_km} km")
        sample_positions = []
        next_k = 0.0
        for i, d in enumerate(cum_km):
            if d >= next_k or i == len(cum_km)-1:
                lon, lat = coords[i]
                sample_positions.append((i, lon, lat, d))
                next_k += sample_interval_km
        print("[stations] sample points:", len(sample_positions))

        candidates = []
        count_all = FuelPrice.objects.count()
        print("[stations] scanning DB count=", count_all)
        for idx, lon, lat, d in sample_positions:
            for s in FuelPrice.objects.all():
                if s.latitude is None or s.longitude is None:
                    continue
                dist_k = haversine_km(lat, lon, s.latitude, s.longitude)
                if dist_k <= corridor_km:
                    candidates.append({
                        "id": s.truckstop_id,
                        "name": s.name,
                        "address": s.address,
                        "city": s.city,
                        "state": s.state,
                        "latitude": s.latitude,
                        "longitude": s.longitude,
                        "price": float(s.price),
                        "distance_along_route_km": d + dist_k,
                    })
        print("[stations] candidates before dedup:", len(candidates))

        unique = {}
        for c in candidates:
            key = c["id"]
            if key not in unique or c["distance_along_route_km"] < unique[key]["distance_along_route_km"]:
                unique[key] = c
        candidates = sorted(unique.values(), key=lambda x: x["distance_along_route_km"])
        print("[stations] candidates after dedup:", len(candidates))

        if len(candidates) == 0:
            print("[stops] no stations found along route even after fallback, returning 200 with warning")
            liters_needed = total_km / KM_PER_LITER
            qs = FuelPrice.objects.all()
            if qs.exists():
                avg_price = float(sum([float(x.price) for x in qs]) / qs.count())
            else:
                avg_price = 4.50
            estimated_cost = liters_needed * avg_price
            response = {
                "route": {
                    "geometry": geometry,
                    "distance_km": total_km,
                    "distance_miles": total_miles,
                },
                "stops": [],
                "estimated": {
                    "liters_needed": liters_needed,
                    "estimated_cost_usd": estimated_cost,
                    "price_used_per_liter": avg_price,
                },
                "warnings": ["no_stations_found_in_corridor"]
            }
            print("[response] sending (no stations):", {"distance_km": total_km, "warnings": ["no_stations_found_in_corridor"]})
            return Response(response)

        autonomy_km = RANGE_KM
        print("[stops] autonomy_km:", autonomy_km, " total_km:", total_km)
        stops = []
        current_pos = 0.0

        if total_km <= autonomy_km:
            print("[stops] no stop required")
            stops = []
        else:
            while current_pos + autonomy_km < total_km:
                next_possible = current_pos + autonomy_km
                reachable = [
                    c for c in candidates
                    if current_pos < c["distance_along_route_km"] <= next_possible
                ]
                print(f"[stops] from {current_pos:.1f} to {next_possible:.1f} km, reachable:", len(reachable))

                if not reachable:
                    print("[stops] no stations reachable in this segment; returning 200 with warning and current plan")
                    liters_needed = total_km / KM_PER_LITER
                    if stops:
                        avg_price = sum(s["price"] for s in stops) / len(stops)
                    else:
                        qs = FuelPrice.objects.all()
                        if qs.exists():
                            avg_price = float(sum([float(x.price) for x in qs]) / qs.count())
                        else:
                            avg_price = 4.50
                    estimated_cost = liters_needed * avg_price
                    response = {
                        "route": {
                            "geometry": geometry,
                            "distance_km": total_km,
                            "distance_miles": total_miles,
                        },
                        "stops": stops,
                        "estimated": {
                            "liters_needed": liters_needed,
                            "estimated_cost_usd": estimated_cost,
                            "price_used_per_liter": avg_price,
                        },
                        "warnings": [f"no_reachable_stations_between_{round(current_pos)}_and_{round(next_possible)}_km"]
                    }
                    print("[response] sending (partial, no reachable in segment):", {"distance_km": total_km, "stops": len(stops), "warnings": response["warnings"]})
                    return Response(response)

                best = min(reachable, key=lambda x: x["price"])
                stops.append(best)
                current_pos = best["distance_along_route_km"]

        liters_needed = total_km / KM_PER_LITER
        print("[cost] liters_needed:", liters_needed)

        if stops:
            avg_price = sum(s["price"] for s in stops) / len(stops)
        else:
            qs = FuelPrice.objects.all()
            if qs.exists():
                avg_price = float(sum([float(x.price) for x in qs]) / qs.count())
            else:
                avg_price = 4.50
        print("[cost] avg_price:", avg_price)

        estimated_cost = liters_needed * avg_price

        response = {
            "route": {
                "geometry": geometry,
                "distance_km": total_km,
                "distance_miles": total_miles,
            },
            "stops": stops,
            "estimated": {
                "liters_needed": liters_needed,
                "estimated_cost_usd": estimated_cost,
                "price_used_per_liter": avg_price,
            }
        }
        print("[response] sending:", {k: (v if k != 'route' else {'distance_km': v['distance_km']}) for k,v in response.items()})
        return Response(response)
    except Exception as e:
        print("[route] exception building response:", e)
        return Response({"error": "internal", "message": str(e)}, status=500)

def index(request):
    return render(request, 'api/map.html')