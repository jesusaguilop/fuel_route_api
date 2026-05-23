# Fuel Route API

A Django REST API that calculates the optimal (most cost-effective) fuel stops for a road trip across the USA.

## How It Works

1. **Single routing API call** — Uses [OSRM](http://project-osrm.org/) (free, no key needed) to get the full route geometry in one request.
2. **Station matching** — Loads 8,000+ fuel stations from the provided CSV and spatially filters those within ~10 miles of the route using Shapely geometry.
3. **Greedy optimizer** — Given a 500-mile max range, selects the cheapest reachable station at each refueling window.
4. **GeoJSON map** — Returns the full route + all stops as a GeoJSON `FeatureCollection`, ready to render on any map (Leaflet, Mapbox, Google Maps, etc.).

## Setup

```bash
pip install -r requirements.txt

# Place fuel_prices.csv in route_api/
cp fuel-prices-for-be-assessment.csv route_api/fuel_prices.csv

python manage.py migrate
python manage.py runserver
```

## API

### `POST /api/route/`

**Request:**
```json
{
  "start": "New York, NY",
  "end": "Los Angeles, CA"
}
```

**Response:**
```json
{
  "trip": {
    "start": "New York, NY",
    "end": "Los Angeles, CA",
    "total_distance_miles": 2791.4,
    "estimated_duration": "40h 12m",
    "vehicle_range_miles": 500,
    "vehicle_mpg": 10
  },
  "fuel_stops": [
    {
      "name": "PILOT TRAVEL CENTER #123",
      "address": "I-70, EXIT 222",
      "city": "Columbus",
      "state": "OH",
      "coordinates": {"lat": 39.96, "lon": -82.99},
      "price_per_gallon_usd": 3.12,
      "gallons_purchased": 50.0,
      "cost_at_stop_usd": 156.0,
      "miles_from_trip_start": 487.3,
      "miles_since_last_stop": 487.3
    }
  ],
  "cost_summary": {
    "total_gallons_used": 279.1,
    "total_fuel_cost_usd": 924.50,
    "average_price_per_gallon": 3.312,
    "fuel_stops_count": 5
  },
  "map": {
    "type": "FeatureCollection",
    "features": [ ... ]  // GeoJSON route line + markers
  },
  "meta": {
    "response_time_seconds": 2.4,
    "stations_evaluated": 312
  }
}
```

### `GET /api/health/`
Returns server status and number of loaded fuel stations.

## Design Decisions

| Decision | Rationale |
|----------|-----------|
| OSRM for routing | Free, no API key, returns full geometry in 1 call |
| Shapely buffer | Fast spatial filter — no per-station distance loop |
| Greedy algorithm | O(n) per window, optimal for single-vehicle trip |
| CSV loaded at startup | Zero disk I/O per request |
| `@lru_cache` on geocoding | Nominatim rate-limit friendly; cities repeat across stations |

## Tech Stack
- Django 5 + Django REST Framework
- OSRM (routing)
- Nominatim/OpenStreetMap (geocoding)
- Shapely (spatial geometry)
- Pandas (fuel data)
