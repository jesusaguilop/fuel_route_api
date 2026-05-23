import requests
import json

print("Testing Map Endpoint...")
print("=" * 60)

payload = {
    'start': 'Los Angeles, CA',
    'end': 'San Francisco, CA'
}

response = requests.post('http://localhost:8000/api/route/map/', json=payload)
print(f"Status Code: {response.status_code}")
print(f"Content-Type: {response.headers.get('Content-Type')}")
print(f"Response Size: {len(response.text)} characters")

# Check if it's HTML
if response.status_code == 200:
    if 'text/html' in response.headers.get('Content-Type', ''):
        print("\n✅ Map endpoint returns HTML")
        print("✅ Leaflet map should be embedded")
        print("✅ Response contains interactive map visualization")
        
        # Verify key HTML elements
        checks = [
            ('leaflet', 'Leaflet library'),
            ('L.map', 'Leaflet map initialization'),
            ('L.polyline', 'Route polyline'),
            ('L.marker', 'Fuel stop markers'),
        ]
        
        for key, description in checks:
            if key in response.text:
                print(f"✅ Contains: {description}")
            else:
                print(f"⚠️  Missing: {description}")
    else:
        print(f"Error: Expected HTML but got {response.headers.get('Content-Type')}")
else:
    print(f"Error: {response.status_code}")
    print(response.text[:500])
