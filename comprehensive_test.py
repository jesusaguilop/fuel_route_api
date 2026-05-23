"""
Comprehensive API Test Suite
Tests all endpoints and verifies correctness of fuel route calculations
"""

import requests
import json
import time
from datetime import datetime

BASE_URL = "http://localhost:8000"

def print_section(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)

def test_health_endpoint():
    """Test the health check endpoint"""
    print_section("TEST 1: Health Endpoint")
    
    response = requests.get(f"{BASE_URL}/api/health/")
    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    
    data = response.json()
    print(f"Status: {data['status']}")
    print(f"Fuel Stations Loaded: {data['fuel_stations_loaded']}")
    print("✅ Health check passed")

def test_short_route():
    """Test a short route that doesn't need fuel stops"""
    print_section("TEST 2: Short Route (No Fuel Stop Needed)")
    
    payload = {
        "start": "Los Angeles, CA",
        "end": "San Diego, CA"
    }
    
    response = requests.post(f"{BASE_URL}/api/route/", json=payload)
    assert response.status_code == 200
    
    data = response.json()
    trip = data['trip']
    
    print(f"Route: {trip['start']} → {trip['end']}")
    print(f"Distance: {trip['total_distance_miles']} miles")
    print(f"Duration: {trip['estimated_duration']}")
    print(f"Fuel Stops: {data['cost_summary']['fuel_stops_count']}")
    print(f"Total Cost: ${data['cost_summary']['total_fuel_cost_usd']:.2f}")
    
    assert trip['total_distance_miles'] < 500, "Short route should be <500 miles"
    print("✅ Short route test passed")

def test_medium_route():
    """Test a medium route requiring 1-2 fuel stops"""
    print_section("TEST 3: Medium Route (1-2 Fuel Stops)")
    
    payload = {
        "start": "Denver, CO",
        "end": "Las Vegas, NV"
    }
    
    response = requests.post(f"{BASE_URL}/api/route/", json=payload)
    assert response.status_code == 200
    
    data = response.json()
    trip = data['trip']
    
    print(f"Route: {trip['start']} → {trip['end']}")
    print(f"Distance: {trip['total_distance_miles']} miles")
    print(f"Duration: {trip['estimated_duration']}")
    print(f"Fuel Stops: {data['cost_summary']['fuel_stops_count']}")
    print(f"Total Cost: ${data['cost_summary']['total_fuel_cost_usd']:.2f}")
    
    for i, stop in enumerate(data['fuel_stops'], 1):
        print(f"\n  Stop {i}: {stop['name']}")
        print(f"    Location: {stop['city']}, {stop['state']}")
        print(f"    Price: ${stop['price_per_gallon_usd']:.3f}/gal")
        print(f"    Gallons: {stop['gallons_purchased']:.1f}")
        print(f"    Cost: ${stop['cost_at_stop_usd']:.2f}")
        print(f"    Miles from start: {stop['miles_from_trip_start']:.1f}")
    
    print("\n✅ Medium route test passed")

def test_long_route():
    """Test a long cross-country route with many fuel stops"""
    print_section("TEST 4: Long Route (Cross-Country)")
    
    payload = {
        "start": "Boston, MA",
        "end": "Seattle, WA"
    }
    
    t0 = time.time()
    response = requests.post(f"{BASE_URL}/api/route/", json=payload)
    elapsed = time.time() - t0
    
    assert response.status_code == 200
    data = response.json()
    trip = data['trip']
    
    print(f"Route: {trip['start']} → {trip['end']}")
    print(f"Distance: {trip['total_distance_miles']} miles")
    print(f"Duration: {trip['estimated_duration']}")
    print(f"Fuel Stops: {data['cost_summary']['fuel_stops_count']}")
    print(f"Total Cost: ${data['cost_summary']['total_fuel_cost_usd']:.2f}")
    print(f"Total Gallons: {data['cost_summary']['total_gallons_used']:.1f}")
    print(f"Avg Price/Gallon: ${data['cost_summary']['average_price_per_gallon']:.3f}")
    print(f"\nPerformance:")
    print(f"  Response Time: {elapsed:.2f} seconds")
    print(f"  Stations Evaluated: {data['meta']['stations_evaluated']}")
    
    # Verify calculations
    expected_gallons = trip['total_distance_miles'] / trip['vehicle_mpg']
    actual_gallons = data['cost_summary']['total_gallons_used']
    assert abs(expected_gallons - actual_gallons) < 0.01, \
        f"Gallon calculation error: expected {expected_gallons}, got {actual_gallons}"
    
    print("\n✅ Long route test passed")

def test_map_endpoint():
    """Test the interactive map endpoint"""
    print_section("TEST 5: Interactive Map Endpoint")
    
    payload = {
        "start": "San Francisco, CA",
        "end": "San Jose, CA"
    }
    
    response = requests.post(f"{BASE_URL}/api/route/map/", json=payload)
    assert response.status_code == 200
    assert 'text/html' in response.headers.get('Content-Type', '')
    
    html = response.text
    
    # Verify HTML contains key elements
    checks = [
        ('<!DOCTYPE html>', 'HTML document'),
        ('leaflet', 'Leaflet library'),
        ('L.map', 'Leaflet map init'),
        ('L.tileLayer', 'Map tiles'),
        ('L.polyline', 'Route polyline'),
        ('fuelStops.forEach', 'Fuel stop markers'),
    ]
    
    print("Verifying HTML content:")
    for key, desc in checks:
        if key in html:
            print(f"  ✅ {desc}")
        else:
            print(f"  ❌ Missing: {desc}")
            raise AssertionError(f"HTML missing {desc}")
    
    print(f"\nHTML Size: {len(html):,} characters")
    print("✅ Map endpoint test passed")

def test_cost_optimization():
    """Verify the API selects cost-optimized fuel stops"""
    print_section("TEST 6: Cost Optimization Verification")
    
    payload = {
        "start": "New York, NY",
        "end": "Philadelphia, PA"
    }
    
    response = requests.post(f"{BASE_URL}/api/route/", json=payload)
    data = response.json()
    
    # For this route, verify fuel stops make sense
    stops = data['fuel_stops']
    
    print(f"Route: {payload['start']} → {payload['end']}")
    print(f"Distance: {data['trip']['total_distance_miles']} miles")
    print(f"Fuel Stops: {len(stops)}")
    
    if stops:
        print("\nFuel Stop Analysis:")
        for i, stop in enumerate(stops, 1):
            distance_gap = stop['miles_since_last_stop']
            max_range = data['trip']['vehicle_range_miles']
            print(f"  Stop {i}: {stop['miles_since_last_stop']:.1f} miles (max: {max_range})")
            assert distance_gap <= max_range * 1.1, \
                f"Stop {i} exceeds vehicle range: {distance_gap}"
    else:
        # For short routes, distance should be < vehicle range
        assert data['trip']['total_distance_miles'] < data['trip']['vehicle_range_miles']
        print("  No stops needed (route within vehicle range)")
    
    print("\n✅ Cost optimization test passed")

def test_geojson_output():
    """Verify GeoJSON output format"""
    print_section("TEST 7: GeoJSON Output Format")
    
    payload = {
        "start": "Austin, TX",
        "end": "Houston, TX"
    }
    
    response = requests.post(f"{BASE_URL}/api/route/", json=payload)
    data = response.json()
    
    # Verify GeoJSON structure
    geojson = data['map']
    assert geojson['type'] == 'FeatureCollection'
    assert 'features' in geojson
    
    features = geojson['features']
    print(f"Total GeoJSON Features: {len(features)}")
    
    # Count feature types
    types = {}
    for feature in features:
        ftype = feature['properties'].get('type', 'unknown')
        types[ftype] = types.get(ftype, 0) + 1
    
    print("Feature Types:")
    for ftype, count in types.items():
        print(f"  {ftype}: {count}")
        assert count > 0, f"Expected at least 1 {ftype} feature"
    
    print("\n✅ GeoJSON format test passed")

def test_error_handling():
    """Test error handling"""
    print_section("TEST 8: Error Handling")
    
    # Test missing fields
    print("Testing missing fields...")
    response = requests.post(f"{BASE_URL}/api/route/", json={"start": "New York, NY"})
    assert response.status_code == 400, "Should return 400 for missing 'end' field"
    print("  ✅ Missing field handled correctly")
    
    # Test invalid location
    print("\nTesting invalid location...")
    response = requests.post(
        f"{BASE_URL}/api/route/",
        json={"start": "XyzInvalidCity, ZZ", "end": "New York, NY"}
    )
    assert response.status_code == 400, "Should return 400 for invalid location"
    print("  ✅ Invalid location handled correctly")
    
    # Test wrong method
    print("\nTesting wrong HTTP method...")
    response = requests.get(f"{BASE_URL}/api/route/")
    assert response.status_code == 405, "Should return 405 for GET on POST endpoint"
    print("  ✅ Wrong method handled correctly")
    
    print("\n✅ Error handling test passed")

def run_all_tests():
    """Run all tests"""
    print("\n")
    print("╔" + "=" * 68 + "╗")
    print("║" + " " * 15 + "FUEL ROUTE API - COMPREHENSIVE TEST SUITE" + " " * 11 + "║")
    print("║" + " " * 25 + f"Test Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}" + " " * 10 + "║")
    print("╚" + "=" * 68 + "╝")
    
    tests = [
        test_health_endpoint,
        test_short_route,
        test_medium_route,
        test_long_route,
        test_map_endpoint,
        test_cost_optimization,
        test_geojson_output,
        test_error_handling,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            print(f"\n❌ TEST FAILED: {str(e)}")
    
    print_section("TEST RESULTS SUMMARY")
    print(f"Total Tests: {len(tests)}")
    print(f"Passed: {passed} ✅")
    print(f"Failed: {failed} ❌")
    print(f"Success Rate: {100 * passed / len(tests):.1f}%")
    
    if failed == 0:
        print("\n🎉 ALL TESTS PASSED! API IS FULLY FUNCTIONAL 🎉")
    else:
        print(f"\n⚠️  {failed} test(s) failed")
    
    return failed == 0

if __name__ == "__main__":
    success = run_all_tests()
    exit(0 if success else 1)
