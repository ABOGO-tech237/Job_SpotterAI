import math
import requests
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
import openrouteservice
from api.serializers import RouteRequestSerializer
from api.models import FuelPrice
from django.conf import settings
from django.shortcuts import render


ors_client = openrouteservice.Client(key=settings.ORS_API_KEY)

RANGE_KM = 500 * 1.60934  # 500 miles en km = 804.67 km
KM_PER_LITER = 10 * 1.60934 / 3.78541  # 10 mpg en km/l = ~4.25 km/l


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))


def geocode_place(place):
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": place,
            "format": "json",
            "limit": 1,
            "countrycodes": "us"
        }
        headers = {
            "User-Agent": "JobSpotter/1.0 (contact@jobspotter.com)"
        }

        r = requests.get(url, params=params, headers=headers, timeout=10)
        r.raise_for_status()

        data = r.json()
        if not data:
            return None, None

        lat = float(data[0]["lat"])
        lon = float(data[0]["lon"])
        return lat, lon

    except Exception as e:
        print(f"Geocoding error: {e}")
        return None, None


def osrm_route(lat1, lon1, lat2, lon2):
    try:
        url = f"http://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
        params = {"overview": "full", "geometries": "geojson"}
        r = requests.get(url, params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
        if "routes" not in data or not data["routes"]:
            return None, None
        route = data["routes"][0]
        return route["geometry"], route["distance"]
    except Exception as e:
        print(f"OSRM error: {e}")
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
    serializer = RouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    start = serializer.validated_data["start"]
    end = serializer.validated_data["end"]

    try:
        start_lat, start_lon = geocode_place(start)
        end_lat, end_lon = geocode_place(end)

        if None in (start_lat, start_lon, end_lat, end_lon):
            return Response(
                {
                    "error": "geocoding_failed",
                    "message": "Impossible de géocoder le point de départ ou d’arrivée (vérifie les adresses)",
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    except Exception as e:
        return Response({"error": "geocode", "message": str(e), "status_code": 400}, status=400)

    try:
        geometry, distance_m = osrm_route(start_lat, start_lon, end_lat, end_lon)
        if geometry is None:
            return Response(
                {
                    "error": "routing_failed",
                    "message": "Impossible de calculer l’itinéraire entre ces deux points",
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    except Exception as e:
        return Response({"error": "routing", "message": str(e), "status_code": 500}, status=500)

    coords = geometry["coordinates"]  # list of [lon, lat]
    cum_km = cumulative_distances(coords)
    total_km = cum_km[-1]
    total_miles = total_km * 0.621371

    # Sample route points every ~50 km to query nearby stations
    sample_interval_km = 50
    corridor_km = 20
    sample_positions = []  # list of (index, lon, lat, km_from_start)
    next_k = 0.0
    for i, d in enumerate(cum_km):
        if d >= next_k or i == len(cum_km)-1:
            lon, lat = coords[i]
            sample_positions.append((i, lon, lat, d))
            next_k += sample_interval_km

    # Collect candidate stations near route
    candidates = []
    for idx, lon, lat, d in sample_positions:
        # naive all-db scan but limited by corridor; for large DB improve with spatial index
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
                    "distance_along_route_km": d + dist_k,  # approximate
                })

    # Remove duplicates by id keeping smallest distance_along_route_km
    unique = {}
    for c in candidates:
        key = c["id"]
        if key not in unique or c["distance_along_route_km"] < unique[key]["distance_along_route_km"]:
            unique[key] = c
    candidates = sorted(unique.values(), key=lambda x: x["distance_along_route_km"])

    # Planning stops: vehicle autonomy
    autonomy_km = RANGE_KM  # 804.67 km au lieu de 800
    stops = []
    current_pos = 0.0

    if total_km <= autonomy_km:
        stops = []  # Pas d'arrêt nécessaire
    else:
        while current_pos + autonomy_km < total_km:
            # Prochaine position possible (fin d'autonomie)
            next_possible = current_pos + autonomy_km

            # Stations atteignables depuis current_pos
            reachable = [
                c for c in candidates
                if current_pos < c["distance_along_route_km"] <= next_possible
            ]

            if not reachable:
                return Response({
                    "error": "unreachable",
                    "message": f"Aucune station trouvée dans un rayon de {autonomy_km:.0f} km",
                    "status_code": 400
                }, status=400)

            # Prendre la moins chère
            best = min(reachable, key=lambda x: x["price"])
            stops.append(best)
            current_pos = best["distance_along_route_km"]

    # Estimate cost: total liters * average price of selected stops (fallback to DB avg)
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
    gallons_needed = liters_needed / 3.78541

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

    return Response(response)

def index(request):
    return render(request, 'api/map.html')
