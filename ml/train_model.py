import os
import sys
import numpy as np
import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline

# Include current directory in path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from ml.preprocessing import create_preprocessor, enrich_traffic_features, ALL_INPUT_FEATURES

DATA_DIR = os.path.join(PROJECT_ROOT, "core_engine", "data")
MODEL_DIR = os.path.join(PROJECT_ROOT, "core_engine", "models")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)

DATA_PATH = os.path.join(DATA_DIR, "traffic_dataset.csv")
MODEL_PATH = os.path.join(MODEL_DIR, "traffic_rf_model.pkl")

def generate_realistic_traffic_dataset(n_samples=30000) -> pd.DataFrame:
    """
    Generates realistic Greater Noida benchmark synthetic traffic dataset.
    Features:
    - Rush hours: 8:00 - 10:30 AM & 5:30 - 8:30 PM (weekdays)
    - Road hierarchy: Motorway (80 km/h), Primary (60 km/h), Secondary (50 km/h), Tertiary (40 km/h), Residential (30 km/h)
    - Weather impacts: Clear (1.0x), Rain (0.75x speed), Fog (0.65x speed)
    - Time-dependent congestion propagation
    """
    np.random.seed(42)
    road_types = ['motorway', 'primary', 'secondary', 'tertiary', 'residential']
    base_speed_limits = {'motorway': 80.0, 'primary': 60.0, 'secondary': 50.0, 'tertiary': 40.0, 'residential': 30.0}
    weathers = ['Clear', 'Rain', 'Fog']

    data = []
    for _ in range(n_samples):
        rtype = np.random.choice(road_types, p=[0.12, 0.28, 0.32, 0.18, 0.10])
        speed_limit = base_speed_limits[rtype]
        length_meters = np.random.uniform(100.0, 2500.0)
        hour = np.random.randint(0, 24)
        day_of_week = np.random.randint(0, 7) # 0=Mon, 6=Sun
        weather = np.random.choice(weathers, p=[0.75, 0.15, 0.10])
        has_hazard = np.random.choice([0, 1], p=[0.96, 0.04])

        is_weekend = int(day_of_week >= 5)
        is_rush_hour = int((not is_weekend) and ((8 <= hour <= 10) or (17 <= hour <= 20)))

        # Speed reduction ratio computation
        ratio = 1.0

        # Time-of-day traffic curve
        if is_rush_hour:
            ratio *= np.random.uniform(0.42, 0.65) # 35-58% speed drop
        elif 11 <= hour <= 16:
            ratio *= np.random.uniform(0.75, 0.90) # Moderate midday flow
        elif hour >= 22 or hour <= 5:
            ratio *= np.random.uniform(0.95, 1.08) # Free flow late night
        else:
            ratio *= np.random.uniform(0.85, 0.98)

        if is_weekend:
            # Weekend evening commercial rush (Pari Chowk / Mall zones)
            if 18 <= hour <= 21:
                ratio *= np.random.uniform(0.65, 0.80)
            else:
                ratio *= np.random.uniform(0.90, 1.02)

        # Weather slowdown
        if weather == 'Rain':
            ratio *= 0.76
        elif weather == 'Fog':
            ratio *= 0.65

        # Active obstruction/hazard factor
        congestion_factor = 0.0
        if has_hazard:
            ratio *= 0.22
            congestion_factor = np.random.uniform(0.8, 1.0)
        elif is_rush_hour:
            congestion_factor = np.random.uniform(0.5, 0.8)
        elif weather in ['Rain', 'Fog']:
            congestion_factor = np.random.uniform(0.3, 0.6)
        else:
            congestion_factor = np.random.uniform(0.0, 0.3)

        actual_speed_kmh = max(5.0, speed_limit * ratio)
        actual_speed_ms = actual_speed_kmh * (1000.0 / 3600.0)
        travel_time_sec = length_meters / actual_speed_ms

        data.append({
            'road_type': rtype,
            'length_meters': round(length_meters, 1),
            'speed_limit': speed_limit,
            'hour': hour,
            'day_of_week': day_of_week,
            'is_weekend': is_weekend,
            'is_rush_hour': is_rush_hour,
            'weather': weather,
            'congestion_factor': round(congestion_factor, 2),
            'actual_speed_kmh': round(actual_speed_kmh, 2),
            'travel_time_sec': round(travel_time_sec, 2),
            'data_source': 'SIMULATED TRAFFIC DATA (GREATER NOIDA BENCHMARK)'
        })

    df = pd.DataFrame(data)
    df.to_csv(DATA_PATH, index=False)
    print(f"Generated {n_samples} benchmark traffic records -> {DATA_PATH}")
    return df

def train():
    print("Preparing Greater Noida traffic dataset...")
    df = generate_realistic_traffic_dataset(n_samples=30000)
    df = enrich_traffic_features(df)

    X = df[ALL_INPUT_FEATURES]
    y = df['travel_time_sec']

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    preprocessor = create_preprocessor()
    model = RandomForestRegressor(
        n_estimators=100,
        max_depth=14,
        min_samples_split=5,
        random_state=42,
        n_jobs=-1
    )

    pipeline = Pipeline([
        ('prep', preprocessor),
        ('rf', model)
    ])

    print("Training Random Forest Regressor on Greater Noida road conditions...")
    pipeline.fit(X_train, y_train)

    # Evaluate on unseen test set
    y_pred = pipeline.predict(X_test)
    mae = mean_absolute_error(y_test, y_pred)
    rmse = np.sqrt(mean_squared_error(y_test, y_pred))
    r2 = r2_score(y_test, y_pred)

    print("=" * 55)
    print("TRAINING METRICS (ACTUAL EVALUATED PERFORMANCE)")
    print("=" * 55)
    print(f"Mean Absolute Error (MAE):   {mae:.2f} seconds")
    print(f"Root Mean Squared Error (RMSE): {rmse:.2f} seconds")
    print(f"R-Squared Score (R²):        {r2:.4f}")
    print("=" * 55)

    joblib.dump(pipeline, MODEL_PATH)
    print(f"Serialized model exported to: {MODEL_PATH}")
    return pipeline

if __name__ == "__main__":
    train()
