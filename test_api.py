import requests
import json

payload = {
    'start': 'New York, NY',
    'end': 'Los Angeles, CA'
}

print("Testing Fuel Route API...")
print("=" * 60)

response = requests.post('http://localhost:8000/api/route/', json=payload)
result = response.json()

print(f"Trip Distance: {result['trip']['total_distance_miles']} miles")
print(f"Duration: {result['trip']['estimated_duration']}")
print(f"Vehicle Range: {result['trip']['vehicle_range_miles']} miles")
print(f"Vehicle MPG: {result['trip']['vehicle_mpg']}")

print("\n" + "=" * 60)
print("FUEL STOPS:")
print("=" * 60)

for i, stop in enumerate(result['fuel_stops'], 1):
    print(f"\nStop {i}: {stop['name']}")
    print(f"  Address: {stop['address']}")
    print(f"  City: {stop['city']}, {stop['state']}")
    print(f"  Coordinates: ({stop['coordinates']['lat']}, {stop['coordinates']['lon']})")
    print(f"  Price: ${stop['price_per_gallon_usd']:.3f}/gal")
    print(f"  Gallons Purchased: {stop['gallons_purchased']}")
    print(f"  Cost: ${stop['cost_at_stop_usd']:.2f}")
    print(f"  Miles from trip start: {stop['miles_from_trip_start']}")
    print(f"  Miles since last stop: {stop['miles_since_last_stop']}")

print("\n" + "=" * 60)
print("COST SUMMARY:")
print("=" * 60)
summary = result['cost_summary']
print(f"Total Gallons Used: {summary['total_gallons_used']}")
print(f"Total Fuel Cost: ${summary['total_fuel_cost_usd']:.2f}")
print(f"Average Price/Gallon: ${summary['average_price_per_gallon']:.3f}")
print(f"Number of Fuel Stops: {summary['fuel_stops_count']}")

print("\n" + "=" * 60)
print("RESPONSE METADATA:")
print("=" * 60)
print(f"Response time: {result['meta']['response_time_seconds']} seconds")
print(f"Stations evaluated: {result['meta']['stations_evaluated']}")
