import os
from abc import ABC, abstractmethod
import joblib
import pandas as pd

DEFAULT_MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "traffic_rf_model.pkl")


class BaseTrafficDataProvider(ABC):
    """
    Abstract interface for acquiring road traffic information and travel-time estimates.
    Decouples routing logic from the data source, allowing a real traffic API (e.g. Google,
    TomTom, HERE) to be connected seamlessly in the future without modifying routing algorithms.
    """
    @abstractmethod
    def get_travel_time_sec(self, road_type, length_meters, speed_limit_kph, hour=9, day_of_week=0, weather='Clear', priority='HIGH'):
        pass

    @abstractmethod
    def get_provider_status(self):
        pass


class SimulationTrafficDataProvider(BaseTrafficDataProvider):
    """
    Simulation-based traffic data provider using a Random Forest Regressor calibrated
    on synthetic rush-hour and weather congestion patterns.
    NOTE: Current traffic information is simulation-based and is not live traffic probe data.
    """
    def __init__(self, model_path=DEFAULT_MODEL_PATH):
        self.model_path = model_path
        self.model = None
        self.model_loaded = False
        if os.path.exists(model_path):
            try:
                self.model = joblib.load(model_path)
                self.model_loaded = True
            except Exception as e:
                print(f"Warning: Could not load traffic ML model ({e}). Using speed-limits fallback.")
        else:
            print(f"Notice: Traffic ML model not found at {model_path}. Using speed-limits fallback.")

    def get_travel_time_sec(self, road_type, length_meters, speed_limit_kph, hour=9, day_of_week=0, weather='Clear', priority='HIGH'):
        is_weekend = int(day_of_week >= 5)
        is_rush_hour = int((not is_weekend) and ((8 <= hour <= 10) or (17 <= hour <= 20)))
        congestion_factor = 0.6 if is_rush_hour else 0.1

        if self.model_loaded and self.model is not None:
            df = pd.DataFrame([{
                'road_type': road_type if road_type in ['motorway', 'primary', 'secondary', 'tertiary', 'residential'] else 'secondary',
                'length_meters': float(length_meters),
                'speed_limit': float(speed_limit_kph),
                'hour': int(hour),
                'day_of_week': int(day_of_week),
                'weather': weather,
                'is_weekend': is_weekend,
                'is_rush_hour': is_rush_hour,
                'congestion_factor': congestion_factor
            }])
            try:
                pred = float(self.model.predict(df)[0])
                return max(1.0, pred)
            except Exception:
                pass

        # Fallback: Speed limit-based travel time with rush hour damping
        damped_kph = float(speed_limit_kph) * (0.55 if is_rush_hour else 0.9)
        speed_ms = max(5.0, damped_kph) * (1000.0 / 3600.0)
        return max(1.0, float(length_meters) / speed_ms)

    def get_batch_travel_time_sec(self, edge_records, hour=9, day_of_week=0, weather='Clear', priority='HIGH'):
        """
        High-performance vectorized batch travel-time computation for all graph edges at once.
        Avoids single-row DataFrame overhead, evaluating 20,000 edges in ~50ms.
        """
        is_weekend = int(day_of_week >= 5)
        is_rush_hour = int((not is_weekend) and ((8 <= hour <= 10) or (17 <= hour <= 20)))
        congestion_factor = 0.6 if is_rush_hour else 0.1

        if self.model_loaded and self.model is not None and len(edge_records) > 0:
            df = pd.DataFrame(edge_records)
            df['hour'] = int(hour)
            df['day_of_week'] = int(day_of_week)
            df['weather'] = weather
            df['is_weekend'] = is_weekend
            df['is_rush_hour'] = is_rush_hour
            df['congestion_factor'] = congestion_factor
            try:
                preds = self.model.predict(df)
                return [max(1.0, float(p)) for p in preds]
            except Exception:
                pass

        # Fallback vector calculation
        results = []
        for rec in edge_records:
            speed_limit_kph = rec.get('speed_limit', 40.0)
            length_meters = rec.get('length_meters', 200.0)
            damped_kph = float(speed_limit_kph) * (0.55 if is_rush_hour else 0.9)
            speed_ms = max(5.0, damped_kph) * (1000.0 / 3600.0)
            results.append(max(1.0, float(length_meters) / speed_ms))
        return results

    def get_provider_status(self):
        return {
            'provider': 'SimulationTrafficDataProvider',
            'is_live_probe': False,
            'live_traffic_available': False,
            'model_loaded': self.model_loaded,
            'description': 'Legacy simulation-calibrated Random Forest Regressor trained on synthetic dataset (not live probe data)'
        }


class OSMFreeFlowTrafficProvider(BaseTrafficDataProvider):
    """
    Deterministic OpenStreetMap free-flow road-network travel-time provider.
    Uses actual OSM edge lengths and road speed limits (speed_kph) assuming
    uncongested free-flow travel. Never labels estimates as live traffic.
    """
    is_live_traffic = False

    def get_travel_time_sec(self, road_type, length_meters, speed_limit_kph, hour=9, day_of_week=0, weather='Clear', priority='HIGH'):
        speed_kph = max(10.0, float(speed_limit_kph or 40.0))
        speed_ms = speed_kph * (1000.0 / 3600.0)
        return max(1.0, float(length_meters) / speed_ms)

    def get_batch_travel_time_sec(self, edge_records, hour=9, day_of_week=0, weather='Clear', priority='HIGH'):
        results = []
        for rec in edge_records:
            speed_kph = max(10.0, float(rec.get('speed_limit', 40.0) or 40.0))
            length_m = float(rec.get('length_meters', 200.0) or 200.0)
            speed_ms = speed_kph * (1000.0 / 3600.0)
            results.append(max(1.0, length_m / speed_ms))
        return results

    def get_provider_status(self):
        configured_provider = os.environ.get('LIVE_TRAFFIC_API_PROVIDER', '').strip() or None
        api_key_present = bool(os.environ.get('LIVE_TRAFFIC_API_KEY', '').strip())
        return {
            'provider': 'OSMFreeFlowTrafficProvider',
            'mode': 'OSM_FREE_FLOW',
            'is_live_probe': False,
            'is_live_traffic': False,
            'live_traffic_available': False,
            'live_traffic_status': 'Unavailable',
            'configured_external_provider': configured_provider,
            'api_key_configured': api_key_present,
            'adapter_implemented': False,
            'setup_requirements': {
                'env_vars': ['LIVE_TRAFFIC_API_PROVIDER', 'LIVE_TRAFFIC_API_KEY'],
                'supported_adapters': ['tomtom (Flow Segment API)', 'here (Traffic v7)', 'google (Routes API)'],
                'contract_note': (
                    'Implementing a real vendor adapter requires supplying edge/segment GPS coordinates '
                    '(or origin/destination waypoints) and valid commercial API credentials.'
                ),
            },
            'description': (
                'Free-flow OpenStreetMap edge lengths and speed limits only. '
                'Live road traffic is unavailable because no external traffic API adapter/key is active.'
            )
        }


def get_configured_traffic_provider():
    """
    Factory returning an external live traffic adapter when both credentials and
    a concrete BaseTrafficDataProvider subclass exist, otherwise OSMFreeFlowTrafficProvider.

    Supported future commercial integration adapters (not bundled/active without API credentials):
    - TomTom Traffic Flow Segment API (`LIVE_TRAFFIC_API_PROVIDER=tomtom`, `LIVE_TRAFFIC_API_KEY`)
    - HERE Traffic v7 Flow API (`LIVE_TRAFFIC_API_PROVIDER=here`, `LIVE_TRAFFIC_API_KEY`)
    - Google Routes API computeRoutes (`LIVE_TRAFFIC_API_PROVIDER=google`, `LIVE_TRAFFIC_API_KEY`)
    """
    api_key = os.environ.get('LIVE_TRAFFIC_API_KEY', '').strip()
    provider_name = os.environ.get('LIVE_TRAFFIC_API_PROVIDER', '').strip().lower()
    if api_key and provider_name:
        # External commercial adapter class should be registered here once vendor SDK/credentials are provisioned.
        return OSMFreeFlowTrafficProvider()
    return OSMFreeFlowTrafficProvider()
