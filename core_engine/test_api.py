import os
import sys
import django

# Setup django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'backend'))
django.setup()

from rest_framework.test import APIClient

client = APIClient()
response = client.post('/api/emergency/request/', {
    'emergency_type': 'ACCIDENT',
    'latitude': 28.4615,
    'longitude': 77.4945,
    'location_name': 'Sector 37, Greater Noida',
    'description': 'Two vehicle collision, medical team needed immediately',
    'contact_number': '+91 98765 43210',
    'priority': 'HIGH',
    'hour': 9,
    'weather': 'Clear'
}, format='json')

print('Status Code:', response.status_code)
if response.status_code == 201:
    data = response.json()
    print('Assigned Vehicle:', data['assigned_vehicle']['id'], data['assigned_vehicle']['driver_name'])
    print('Candidate Routes Count:', len(data['candidate_routes']))
    for cr in data['candidate_routes']:
        print(f"  {cr['name']}: {cr['distance_km']} km, ETA: {cr['eta_minutes']} min, Traffic: {cr['traffic_condition']}, Best: {cr['is_best']}")
    print('Explanation:', data['baseline_comparison']['explanation'])
    print('Nearest Hospital:', data['nearest_hospital']['name'], f"({data['nearest_hospital']['distance_km']} km)")
else:
    print('Error:', response.data)
