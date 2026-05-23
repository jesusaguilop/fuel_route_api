"""
Core services for route planning and optimal fuel stop selection.

Architecture:
- OSRM (free, no API key) for routing — 1 API call, returns full route geometry
- US Cities CSV bundled locally for station geocoding — zero external calls per station
- User location geocoding uses Nominatim (1-2 calls per trip, cached via lru_cache)
- Shapely geometry for fast spatial filtering of 8k stations
- Greedy algorithm: cheapest reachable station within each 500-mile window
"""

import math
import os
import logging
import requests
import pandas as pd
from functools import lru_cache
from shapely.geometry import LineString, Point

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────
VEHICLE_RANGE_MILES = 500
MPG = 10
TANK_CAPACITY = VEHICLE_RANGE_MILES / MPG  # 50 gallons
OSRM_URL = "http://router.project-osrm.org/route/v1/driving"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
ROUTE_BUFFER_DEGREES = 0.20  # ~14 mile corridor around route

# ── US Cities Lookup (bundled, no external calls) ─────────────────────────────
_cities_df: pd.DataFrame | None = None

def load_cities_lookup() -> pd.DataFrame:
    global _cities_df
    if _cities_df is not None:
        return _cities_df
    csv_path = os.path.join(os.path.dirname(__file__), "us_cities.csv")
    df = pd.read_csv(csv_path)
    # Normalize: uppercase city, 2-letter state code
    df["CITY_UPPER"] = df["CITY"].str.upper().str.strip()
    df["STATE_CODE"] = df["STATE_CODE"].str.upper().str.strip()
    _cities_df = df
    logger.info(f"Loaded {len(df)} US cities for geocoding")
    return _cities_df

def city_state_to_coords(city: str, state: str) -> tuple[float, float] | None:
    """Fast O(1) lookup of city/state coords using bundled dataset."""
    df = load_cities_lookup()
    city_up = city.upper().strip()
    state_up = state.upper().strip()
    match = df[(df["CITY_UPPER"] == city_up) & (df["STATE_CODE"] == state_up)]
    if match.empty:
        return None
    row = match.iloc[0]
    return float(row["LATITUDE"]), float(row["LONGITUDE"])

# ── Fuel Data ─────────────────────────────────────────────────────────────────
_fuel_df: pd.DataFrame | None = None

def load_fuel_data() -> pd.DataFrame:
    """Load and cache fuel station data with coordinates from bundled cities."""
    global _fuel_df
    if _fuel_df is not None:
        return _fuel_df

    csv_path = os.path.join(os.path.dirname(__file__), "fuel_prices.csv")
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.strip()
    df = df.dropna(subset=["Retail Price", "City", "State"])
    df["Retail Price"] = pd.to_numeric(df["Retail Price"], errors="coerce")
    df = df.dropna(subset=["Retail Price"])

    # Geocode each station using bundled city data (no network calls)
    cities = load_cities_lookup()

    # Build a city+state -> (lat, lon) dict for fast vectorized lookup
    city_map = {}
    for _, row in cities.iterrows():
        key = (row["CITY_UPPER"], row["STATE_CODE"])
        if key not in city_map:
            city_map[key] = (float(row["LATITUDE"]), float(row["LONGITUDE"]))

    lats, lons = [], []
    for _, row in df.iterrows():
        key = (str(row["City"]).upper().strip(), str(row["State"]).upper().strip())
        coords = city_map.get(key)
        if coords:
            lats.append(coords[0])
            lons.append(coords[1])
        else:
            lats.append(None)
            lons.append(None)

    df["lat"] = lats
    df["lon"] = lons
    df = df.dropna(subset=["lat", "lon"])

    _fuel_df = df.reset_index(drop=True)
    logger.info(f"Loaded {len(_fuel_df)} fuel stations with coordinates")
    return _fuel_df


# ── Geocoding (for user-provided origin/destination only) ─────────────────────

@lru_cache(maxsize=512)
def geocode_location(location: str) -> tuple[float, float]:
    """
    Geocode a user-supplied location string → (lat, lon).
    Uses Nominatim — called only for trip start/end (1-2 calls per request, cached).
    """
    params = {
        "q": f"{location}, USA",
        "countrycodes": "us",
        "format": "json",
        "limit": 1,
    }
    headers = {"User-Agent": "FuelRouteAPI/1.0 (assessment project)"}
    resp = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=10)
    resp.raise_for_status()
    results = resp.json()
    if not results:
        raise ValueError(f"Location not found: '{location}'. Try a more specific address.")
    return float(results[0]["lat"]), float(results[0]["lon"])


# ── OSRM Routing ──────────────────────────────────────────────────────────────

def get_route_osrm(origin_coords: tuple, dest_coords: tuple) -> dict:
    """
    Single OSRM call → full route geometry + distance + duration.
    Returns: { distance_miles, duration_seconds, geometry [[lon,lat],...] }
    """
    olat, olon = origin_coords
    dlat, dlon = dest_coords
    url = f"{OSRM_URL}/{olon},{olat};{dlon},{dlat}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
    }
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if data.get("code") != "Ok":
        raise ValueError(f"OSRM error: {data.get('message', 'Unknown error')}")

    route = data["routes"][0]
    distance_miles = route["distance"] / 1609.344
    geometry = route["geometry"]["coordinates"]  # [[lon, lat], ...]

    return {
        "distance_miles": round(distance_miles, 2),
        "duration_seconds": round(route["duration"]),
        "geometry": geometry,
    }


# ── Route Geometry Utils ───────────────────────────────────────────────────────

def build_route_line(geometry: list) -> LineString:
    return LineString([(pt[0], pt[1]) for pt in geometry])


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlam/2)**2
    return R * 2 * math.asin(math.sqrt(a))


# ── Station Filtering ─────────────────────────────────────────────────────────

def find_stations_near_route(
    route_line: LineString,
    route_distance_miles: float,
    geometry: list,
) -> list[dict]:
    """
    Filter stations within ROUTE_BUFFER_DEGREES of the route polygon.
    Assigns each station a distance_along_route_miles using Shapely projection.
    Returns list sorted by position along route.
    """
    df = load_fuel_data()
    buffered = route_line.buffer(ROUTE_BUFFER_DEGREES)

    stations = []
    for _, row in df.iterrows():
        lat, lon = float(row["lat"]), float(row["lon"])
        pt = Point(lon, lat)
        if not buffered.contains(pt):
            continue

        norm_pos = route_line.project(pt, normalized=True)
        dist_along = norm_pos * route_distance_miles

        stations.append({
            "id": int(row["OPIS Truckstop ID"]),
            "name": str(row["Truckstop Name"]),
            "address": str(row["Address"]),
            "city": str(row["City"]),
            "state": str(row["State"]),
            "lat": lat,
            "lon": lon,
            "price_per_gallon": round(float(row["Retail Price"]), 3),
            "distance_along_route_miles": round(dist_along, 2),
            "norm_pos": norm_pos,
        })

    stations.sort(key=lambda s: s["distance_along_route_miles"])
    logger.info(f"Found {len(stations)} stations near route")
    return stations


# ── Greedy Fuel Stop Optimizer ────────────────────────────────────────────────

def optimize_fuel_stops(
    stations: list[dict],
    total_distance_miles: float,
    origin_coords: tuple,
    dest_coords: tuple,
) -> list[dict]:
    """
    Greedy cheapest-stop selection within vehicle range constraints.

    - Starts with full tank (500 miles range)
    - Must refuel before running empty
    - At each window, picks cheapest station that still allows the next leg
    - Fills up completely each stop (maximizes range, minimizes stops)
    """
    if not stations:
        return []

    stops = []
    current_miles = 0.0
    current_range = VEHICLE_RANGE_MILES  # start full

    while True:
        max_reach = current_miles + current_range

        if max_reach >= total_distance_miles:
            break  # can reach destination, done

        # Stations reachable from current position before running out
        reachable = [
            s for s in stations
            if current_miles < s["distance_along_route_miles"] <= max_reach
        ]

        if not reachable:
            # Widen search — take the nearest available station
            ahead = [s for s in stations if s["distance_along_route_miles"] > current_miles]
            if not ahead:
                break
            reachable = [ahead[0]]

        # Pick cheapest that allows continuation
        best = None
        for candidate in sorted(reachable, key=lambda s: s["price_per_gallon"]):
            remaining = total_distance_miles - candidate["distance_along_route_miles"]
            if remaining <= VEHICLE_RANGE_MILES:
                best = candidate
                break
            # Check there's a reachable next station from here
            next_reach = candidate["distance_along_route_miles"] + VEHICLE_RANGE_MILES
            has_next = any(
                candidate["distance_along_route_miles"] < s["distance_along_route_miles"] <= next_reach
                for s in stations
            )
            if has_next:
                best = candidate
                break

        if best is None:
            best = min(reachable, key=lambda s: s["price_per_gallon"])

        miles_driven = best["distance_along_route_miles"] - current_miles
        gallons_used = miles_driven / MPG
        current_fuel = current_range / MPG  # gallons in tank before this stop
        gallons_remaining = max(0, current_fuel - gallons_used)
        gallons_to_fill = TANK_CAPACITY - gallons_remaining

        stop = {**best}
        stop["gallons_purchased"] = round(gallons_to_fill, 3)
        stop["cost_at_stop"] = round(gallons_to_fill * best["price_per_gallon"], 2)
        stop["miles_since_last_stop"] = round(miles_driven, 2)
        stops.append(stop)

        current_miles = best["distance_along_route_miles"]
        current_range = VEHICLE_RANGE_MILES  # full tank

    return stops


# ── Cost Summary ──────────────────────────────────────────────────────────────

def calculate_total_fuel_cost(
    stops: list[dict],
    total_distance_miles: float,
    last_stop_miles: float,
) -> dict:
    total_gallons = total_distance_miles / MPG

    if stops:
        purchased_gallons = sum(s["gallons_purchased"] for s in stops)
        purchased_cost = sum(s["cost_at_stop"] for s in stops)
        avg_price = purchased_cost / purchased_gallons if purchased_gallons else 0
    else:
        purchased_cost = 0
        avg_price = 0

    # Cost for miles driven after last stop (using avg price as proxy)
    miles_after = total_distance_miles - last_stop_miles
    gallons_after = miles_after / MPG
    cost_after = gallons_after * avg_price

    return {
        "total_gallons_used": round(total_gallons, 2),
        "total_fuel_cost_usd": round(purchased_cost + cost_after, 2),
        "average_price_per_gallon": round(avg_price, 3),
        "fuel_stops_count": len(stops),
    }
