import os
import sys
import time
import joblib
import pandas as pd
import numpy as np
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from ml.preprocessing import enrich_traffic_features, ALL_INPUT_FEATURES

DATA_PATH = os.path.join(PROJECT_ROOT, "core_engine", "data", "traffic_dataset.csv")
MODEL_PATH = os.path.join(PROJECT_ROOT, "core_engine", "models", "traffic_rf_model.pkl")

def evaluate():
    if not os.path.exists(MODEL_PATH):
        print(f"Error: Model not found at {MODEL_PATH}. Please run python ml/train_model.py first.")
        return

    print("Loading test data and trained model...")
    df = pd.read_csv(DATA_PATH)
    df = enrich_traffic_features(df)
    pipeline = joblib.load(MODEL_PATH)

    X = df[ALL_INPUT_FEATURES]
    y = df['travel_time_sec']

    # Latency test
    t0 = time.time()
    sample = X.iloc[:1000]
    _ = pipeline.predict(sample)
    latency_ms = ((time.time() - t0) / 1000) * 1000

    y_pred = pipeline.predict(X)
    mae = mean_absolute_error(y, y_pred)
    rmse = np.sqrt(mean_squared_error(y, y_pred))
    r2 = r2_score(y, y_pred)

    print("\n" + "=" * 55)
    print("MODEL VALIDATION REPORT")
    print("=" * 55)
    print(f"Dataset Size:        {len(df)} records")
    print(f"Mean Absolute Error: {mae:.2f} s")
    print(f"Root Mean Sq Error:  {rmse:.2f} s")
    print(f"R² Score:            {r2:.4f}")
    print(f"Batch Latency:       {latency_ms:.3f} ms / sample")
    print("=" * 55)

if __name__ == "__main__":
    evaluate()
