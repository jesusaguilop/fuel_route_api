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


class RouteMapView(APIView):
    """
    POST /api/route/map/
    Same inputs as RouteView but returns a full HTML page with an
    interactive Leaflet map showing the route and fuel stops.
    """

    def post(self, request):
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
            return Response({"error": "Could not fetch route."}, status=502)

        total_miles = route["distance_miles"]
        route_line = build_route_line(route["geometry"])
        stations = find_stations_near_route(route_line, total_miles, route["geometry"])
        fuel_stops = optimize_fuel_stops(stations, total_miles, origin_coords, dest_coords)
        last_stop_miles = fuel_stops[-1]["distance_along_route_miles"] if fuel_stops else 0
        cost_summary = calculate_total_fuel_cost(fuel_stops, total_miles, last_stop_miles)
        hours = int(route["duration_seconds"] // 3600)
        minutes = int((route["duration_seconds"] % 3600) // 60)

        # Build route coordinates for Leaflet [[lat, lon], ...]
        route_latlngs = [[pt[1], pt[0]] for pt in route["geometry"]]

        # Build fuel stop markers data
        stops_js = []
        for i, s in enumerate(fuel_stops):
            stops_js.append({
                "lat": s["lat"], "lon": s["lon"],
                "name": s["name"], "city": s["city"], "state": s["state"],
                "price": s["price_per_gallon"], "cost": s["cost_at_stop"],
                "gallons": s["gallons_purchased"],
                "miles": s["distance_along_route_miles"],
                "stop_num": i + 1,
            })

        route_json = json.dumps(route_latlngs)
        stops_json = json.dumps(stops_js)
        origin_json = json.dumps({"lat": origin_coords[0], "lon": origin_coords[1], "label": start})
        dest_json = json.dumps({"lat": dest_coords[0], "lon": dest_coords[1], "label": end})

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Fuel Route: {start} → {end}</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0f1117; color: #e2e8f0; }}
  #app {{ display: flex; height: 100vh; }}
  #sidebar {{
    width: 340px; min-width: 340px; background: #1a1d2e; overflow-y: auto;
    border-right: 1px solid #2d3148; display: flex; flex-direction: column;
  }}
  #map {{ flex: 1; }}
  .sidebar-header {{
    padding: 20px; background: #12152a;
    border-bottom: 1px solid #2d3148;
  }}
  .route-title {{ font-size: 15px; font-weight: 600; color: #fff; margin-bottom: 4px; }}
  .route-sub {{ font-size: 12px; color: #64748b; }}
  .summary-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 10px;
    padding: 16px;
  }}
  .stat-card {{
    background: #12152a; border-radius: 8px; padding: 12px;
    border: 1px solid #2d3148;
  }}
  .stat-label {{ font-size: 11px; color: #64748b; margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.5px; }}
  .stat-value {{ font-size: 18px; font-weight: 700; color: #fff; }}
  .stat-unit {{ font-size: 11px; color: #94a3b8; }}
  .stops-header {{
    padding: 12px 16px 8px; font-size: 11px; font-weight: 600;
    color: #64748b; text-transform: uppercase; letter-spacing: 0.5px;
    border-top: 1px solid #2d3148;
  }}
  .stop-item {{
    padding: 12px 16px; border-bottom: 1px solid #1e2235;
    cursor: pointer; transition: background 0.15s;
  }}
  .stop-item:hover {{ background: #1e2235; }}
  .stop-badge {{
    display: inline-flex; align-items: center; justify-content: center;
    width: 22px; height: 22px; border-radius: 50%;
    background: #f97316; color: #fff; font-size: 11px; font-weight: 700;
    margin-right: 8px; flex-shrink: 0;
  }}
  .stop-name {{ font-size: 13px; font-weight: 600; color: #e2e8f0; display: flex; align-items: center; }}
  .stop-location {{ font-size: 12px; color: #64748b; margin-top: 2px; margin-left: 30px; }}
  .stop-details {{ display: flex; gap: 12px; margin-top: 6px; margin-left: 30px; }}
  .stop-price {{ font-size: 13px; font-weight: 700; color: #34d399; }}
  .stop-cost {{ font-size: 12px; color: #94a3b8; }}
  .stop-miles {{ font-size: 11px; color: #475569; margin-left: auto; }}
  .origin-marker, .dest-marker {{
    padding: 10px 16px; display: flex; align-items: center; gap: 10px;
    border-bottom: 1px solid #1e2235;
  }}
  .dot {{ width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0; }}
  .dot-green {{ background: #22c55e; }}
  .dot-red {{ background: #ef4444; }}
  .marker-label {{ font-size: 13px; color: #cbd5e1; }}
</style>
</head>
<body>
<div id="app">
  <div id="sidebar">
    <div class="sidebar-header">
      <div class="route-title">⛽ Fuel Route Optimizer</div>
      <div class="route-sub">{start} → {end}</div>
    </div>
    <div class="summary-grid">
      <div class="stat-card">
        <div class="stat-label">Distance</div>
        <div class="stat-value">{total_miles:,.0f}<span class="stat-unit"> mi</span></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Duration</div>
        <div class="stat-value" style="font-size:15px">{hours}h {minutes}m</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Total Cost</div>
        <div class="stat-value" style="color:#34d399">${cost_summary['total_fuel_cost_usd']:,.2f}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Avg Price</div>
        <div class="stat-value">${cost_summary['average_price_per_gallon']:.3f}<span class="stat-unit">/gal</span></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Gallons Used</div>
        <div class="stat-value">{cost_summary['total_gallons_used']:,.0f}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Fuel Stops</div>
        <div class="stat-value">{cost_summary['fuel_stops_count']}</div>
      </div>
    </div>

    <div class="stops-header">Route</div>
    <div class="origin-marker">
      <div class="dot dot-green"></div>
      <div class="marker-label">{start}</div>
    </div>

    <div class="stops-header">Optimal Fuel Stops</div>
    {"".join(f'''
    <div class="stop-item" onclick="focusStop({s['lat']}, {s['lon']}, {i+1})">
      <div class="stop-name">
        <span class="stop-badge">{i+1}</span>
        {s["name"]}
      </div>
      <div class="stop-location">{s["city"]}, {s["state"]}</div>
      <div class="stop-details">
        <span class="stop-price">${s["price_per_gallon"]:.3f}/gal</span>
        <span class="stop-cost">${s["cost_at_stop"]:.2f} · {s["gallons_purchased"]:.1f} gal</span>
        <span class="stop-miles">mi {s["distance_along_route_miles"]:,.0f}</span>
      </div>
    </div>
    ''' for i, s in enumerate(fuel_stops))}

    <div class="origin-marker" style="margin-top:auto; border-top: 1px solid #2d3148;">
      <div class="dot dot-red"></div>
      <div class="marker-label">{end}</div>
    </div>
  </div>
  <div id="map"></div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const routeCoords = {route_json};
const fuelStops = {stops_json};
const origin = {origin_json};
const dest = {dest_json};

const map = L.map('map').setView([39.5, -98.35], 4);

L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
  attribution: '© OpenStreetMap contributors',
  maxZoom: 19,
}}).addTo(map);

// Route line
const routeLine = L.polyline(routeCoords, {{
  color: '#6366f1', weight: 4, opacity: 0.85
}}).addTo(map);

// Origin marker
const greenIcon = L.divIcon({{
  html: '<div style="width:14px;height:14px;border-radius:50%;background:#22c55e;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.4)"></div>',
  iconSize: [14,14], iconAnchor: [7,7], className: ''
}});
L.marker([origin.lat, origin.lon], {{icon: greenIcon}})
  .addTo(map)
  .bindPopup(`<b>Start</b><br>${{origin.label}}`);

// Destination marker
const redIcon = L.divIcon({{
  html: '<div style="width:14px;height:14px;border-radius:50%;background:#ef4444;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.4)"></div>',
  iconSize: [14,14], iconAnchor: [7,7], className: ''
}});
L.marker([dest.lat, dest.lon], {{icon: redIcon}})
  .addTo(map)
  .bindPopup(`<b>Destination</b><br>${{dest.label}}`);

// Fuel stop markers
const stopMarkers = [];
fuelStops.forEach((s, i) => {{
  const icon = L.divIcon({{
    html: `<div style="width:28px;height:28px;border-radius:50%;background:#f97316;border:2px solid #fff;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;color:#fff;box-shadow:0 2px 8px rgba(0,0,0,0.5)">${{i+1}}</div>`,
    iconSize: [28,28], iconAnchor: [14,14], className: ''
  }});
  const marker = L.marker([s.lat, s.lon], {{icon}})
    .addTo(map)
    .bindPopup(`
      <div style="min-width:200px;font-family:-apple-system,sans-serif">
        <div style="font-weight:700;font-size:14px;margin-bottom:6px">⛽ Stop #${{i+1}}</div>
        <div style="font-size:13px;margin-bottom:4px">${{s.name}}</div>
        <div style="font-size:12px;color:#64748b;margin-bottom:8px">${{s.city}}, ${{s.state}}</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
          <div><div style="font-size:10px;color:#94a3b8">PRICE</div><div style="font-weight:700;color:#16a34a">$${{s.price.toFixed(3)}}/gal</div></div>
          <div><div style="font-size:10px;color:#94a3b8">GALLONS</div><div style="font-weight:700">${{s.gallons.toFixed(1)}}</div></div>
          <div><div style="font-size:10px;color:#94a3b8">COST</div><div style="font-weight:700">$${{s.cost.toFixed(2)}}</div></div>
          <div><div style="font-size:10px;color:#94a3b8">MILE</div><div style="font-weight:700">${{s.miles.toFixed(0)}}</div></div>
        </div>
      </div>
    `);
  stopMarkers.push(marker);
}});

map.fitBounds(routeLine.getBounds(), {{padding: [40, 40]}});

function focusStop(lat, lon, num) {{
  map.setView([lat, lon], 12);
  stopMarkers[num-1].openPopup();
}}
</script>
</body>
</html>"""

        return HttpResponse(html, content_type="text/html")


class HealthView(APIView):
    def get(self, request):
        df = load_fuel_data()
        return Response({"status": "ok", "fuel_stations_loaded": len(df)})
