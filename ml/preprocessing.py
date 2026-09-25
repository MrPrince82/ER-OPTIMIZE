import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline

CATEGORICAL_FEATURES = ['road_type', 'weather']
NUMERICAL_FEATURES = ['length_meters', 'speed_limit', 'hour', 'day_of_week', 'is_weekend', 'is_rush_hour', 'congestion_factor']
ALL_INPUT_FEATURES = CATEGORICAL_FEATURES + NUMERICAL_FEATURES

def create_preprocessor():
    """
    Builds the ColumnTransformer pipeline for categorical and numerical features.
    """
    return ColumnTransformer(
        transformers=[
            ('cat', OneHotEncoder(drop='first', handle_unknown='ignore'), CATEGORICAL_FEATURES),
            ('num', StandardScaler(), NUMERICAL_FEATURES)
        ],
        remainder='passthrough'
    )

def enrich_traffic_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Enriches raw road/traffic data with time-dependent indicators.
    """
    df = df.copy()
    if 'is_weekend' not in df.columns:
        df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)
    if 'is_rush_hour' not in df.columns:
        # Greater Noida rush hours: 08:00 - 10:30 and 17:30 - 20:30 on weekdays
        df['is_rush_hour'] = df.apply(
            lambda r: int((r['day_of_week'] < 5) and ((8 <= r['hour'] <= 10) or (17 <= r['hour'] <= 20))),
            axis=1
        )
    if 'congestion_factor' not in df.columns:
        df['congestion_factor'] = 0.0
    return df
