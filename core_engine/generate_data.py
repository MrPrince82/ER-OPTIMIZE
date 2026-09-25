import pandas as pd
import numpy as np

def generate_synthetic_traffic_dataset(n_samples=25000, output_file="core_engine/data/traffic_dataset.csv"):
    np.random.seed(42)
    
    road_types = ['motorway', 'primary', 'secondary', 'tertiary', 'residential']
    base_speed_limits = {'motorway': 80, 'primary': 60, 'secondary': 50, 'tertiary': 40, 'residential': 30}
    weathers = ['Clear', 'Rain', 'Fog']
    
    data = []
    
    for _ in range(n_samples):
        rtype = np.random.choice(road_types, p=[0.1, 0.25, 0.3, 0.2, 0.15])
        speed_limit = base_speed_limits[rtype]
        length_meters = np.random.uniform(100, 3000)
        hour = np.random.randint(0, 24)
        day_of_week = np.random.randint(0, 7)  # 0=Mon, 6=Sun
        weather = np.random.choice(weathers, p=[0.75, 0.15, 0.10])
        
        # Traffic Congestion Calculation (Rush hour & weather)
        is_rush_hour = (8 <= hour <= 10) or (17 <= hour <= 20)
        is_weekend = day_of_week >= 5
        
        speed_reduction_ratio = 1.0
        if is_rush_hour and not is_weekend:
            speed_reduction_ratio *= np.random.uniform(0.40, 0.65)  # 35-60% slower
        elif is_rush_hour and is_weekend:
            speed_reduction_ratio *= np.random.uniform(0.70, 0.85)
        else:
            speed_reduction_ratio *= np.random.uniform(0.85, 1.05)
            
        if weather == 'Rain':
            speed_reduction_ratio *= 0.80
        elif weather == 'Fog':
            speed_reduction_ratio *= 0.70
            
        actual_speed_kmh = max(5.0, speed_limit * speed_reduction_ratio)
        actual_speed_ms = actual_speed_kmh * (1000 / 3600)
        travel_time_sec = length_meters / actual_speed_ms
        
        data.append({
            'road_type': rtype,
            'length_meters': round(length_meters, 1),
            'speed_limit': speed_limit,
            'hour': hour,
            'day_of_week': day_of_week,
            'weather': weather,
            'actual_speed_kmh': round(actual_speed_kmh, 2),
            'travel_time_sec': round(travel_time_sec, 2)
        })
        
    df = pd.DataFrame(data)
    df.to_csv(output_file, index=False)
    print(f"Generated {n_samples} samples saved to {output_file}")

if __name__ == "__main__":
    generate_synthetic_traffic_dataset()