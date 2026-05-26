import logging
import time
import json

from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .services import (
    geocode_location,
    get_route_osrm,
    build_route_line,
    find_stations_near_route,
    optimize_fuel_stops,
    calculate_total_fuel_cost,
    load_fuel_data,
    VEHICLE_RANGE_MILES,
    MPG,
)

logger = logging.getLogger(__name__)


def build_trip_data(start, end):
    """Shared logic for both JSON and map endpoints."""
    origin_coords = geocode_location(start)
    dest_coords = geocode_location(end)
    route = get_route_osrm(origin_coords, dest_coords)
    total_miles = route["distance_miles"]
    route_line = build_route_line(route["geometry"])
    stations = find_stations_near_route(route_line, total_miles, route["geometry"])
    fuel_stops = optimize_fuel_stops(stations, total_miles, origin_coords, dest_coords)
    last_stop_miles = fuel_stops[-1]["distance_along_route_miles"] if fuel_stops else 0
    cost_summary = calculate_total_fuel_cost(fuel_stops, total_miles, last_stop_miles)
    hours = int(route["duration_seconds"] // 3600)
    minutes = int((route["duration_seconds"] % 3600) // 60)
    return {
        "origin_coords": origin_coords,
        "dest_coords": dest_coords,
        "route": route,
        "total_miles": total_miles,
        "fuel_stops": fuel_stops,
        "cost_summary": cost_summary,
        "duration_str": f"{hours}h {minutes}m",
        "stations_count": len(stations),
    }


class RouteView(APIView):
    """POST /api/route/ — returns JSON with GeoJSON map field."""

    def post(self, request):
        t0 = time.time()
        start = request.data.get("start", "").strip()
        end = request.data.get("end", "").strip()
        if not start or not end:
            return Response({"error": "Both 'start' and 'end' fields are required."}, status=400)

        try:
            origin_coords = geocode_location(start)
        except ValueError as e:
            return Response({"error": str(e)}, status=400)
        try:
            dest_coords = geocode_location(end)
        except ValueError as e:
            return Response({"error": str(e)}, status=400)

        try:
            route = get_route_osrm(origin_coords, dest_coords)
        except Exception as e:
            logger.error(f"OSRM error: {e}")
            return Response({"error": "Could not fetch route."}, status=502)

        total_miles = route["distance_miles"]
        route_line = build_route_line(route["geometry"])
        stations = find_stations_near_route(route_line, total_miles, route["geometry"])
        fuel_stops = optimize_fuel_stops(stations, total_miles, origin_coords, dest_coords)
        last_stop_miles = fuel_stops[-1]["distance_along_route_miles"] if fuel_stops else 0
        cost_summary = calculate_total_fuel_cost(fuel_stops, total_miles, last_stop_miles)
        hours = int(route["duration_seconds"] // 3600)
        minutes = int((route["duration_seconds"] % 3600) // 60)
        elapsed = round(time.time() - t0, 2)

        stops_response = [{
            "name": s["name"], "address": s["address"], "city": s["city"],
            "state": s["state"], "coordinates": {"lat": s["lat"], "lon": s["lon"]},
            "price_per_gallon_usd": s["price_per_gallon"],
            "gallons_purchased": s["gallons_purchased"],
            "cost_at_stop_usd": s["cost_at_stop"],
            "miles_from_trip_start": s["distance_along_route_miles"],
            "miles_since_last_stop": s["miles_since_last_stop"],
        } for s in fuel_stops]

        return Response({
            "trip": {
                "start": start, "end": end,
                "origin_coordinates": {"lat": origin_coords[0], "lon": origin_coords[1]},
                "destination_coordinates": {"lat": dest_coords[0], "lon": dest_coords[1]},
                "total_distance_miles": total_miles,
                "estimated_duration": f"{hours}h {minutes}m",
                "vehicle_range_miles": VEHICLE_RANGE_MILES,
                "vehicle_mpg": MPG,
            },
            "fuel_stops": stops_response,
            "cost_summary": cost_summary,
            "map": {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "geometry": {"type": "LineString", "coordinates": route["geometry"]}, "properties": {"type": "route", "distance_miles": total_miles}},
                    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [origin_coords[1], origin_coords[0]]}, "properties": {"type": "origin", "label": start}},
                    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [dest_coords[1], dest_coords[0]]}, "properties": {"type": "destination", "label": end}},
                    *[{"type": "Feature", "geometry": {"type": "Point", "coordinates": [s["lat"], s["lon"]]}, "properties": {"type": "fuel_stop", "stop_number": i+1, "name": s["name"], "city": s["city"], "state": s["state"], "price_per_gallon_usd": s["price_per_gallon"], "cost_at_stop_usd": s["cost_at_stop"]}} for i, s in enumerate(fuel_stops)],
                ],
            },
            "meta": {"response_time_seconds": elapsed, "stations_evaluated": len(stations)},
        })





class HealthView(APIView):
    def get(self, request):
        df = load_fuel_data()
        return Response({"status": "ok", "fuel_stations_loaded": len(df)})
