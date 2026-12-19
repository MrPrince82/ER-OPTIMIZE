import os
import math
import heapq
import pandas as pd
import networkx as nx
from traffic_provider import BaseTrafficDataProvider, OSMFreeFlowTrafficProvider


class MLRouteOptimizer:
    """
    Emergency route optimizer combining OpenStreetMap road graph with A* search.
    Uses configured live traffic data when available; otherwise uses OpenStreetMap
    road-network lengths and speed limits without fabricating live traffic.
    """
    def __init__(self, graph, traffic_provider: BaseTrafficDataProvider = None):
        self.graph = graph
        self.traffic_provider = traffic_provider or OSMFreeFlowTrafficProvider()
        self.max_speed_ms = 100 * (1000 / 3600)  # 100 km/h in m/s heuristic bound
        self.last_condition = None

        # Precompute initial edge weights
        self.update_all_edge_weights(hour=9, day=0, weather='Clear', priority='HIGH')

    def update_all_edge_weights(self, hour=9, day=0, weather='Clear', priority='HIGH'):
        """
        Batch-evaluates travel time for all graph edges using the TrafficDataProvider.
        Applies emergency priority modifiers for congested corridors.
        """
        current_condition = (hour, day, weather, priority)
        if self.last_condition == current_condition:
            return
        self.last_condition = current_condition

        priority_multipliers = {
            'CRITICAL': 2.2,
            'HIGH': 1.6,
            'MEDIUM': 1.2,
            'NORMAL': 1.2,
            'LOW': 1.0
        }
        congestion_penalty = priority_multipliers.get(priority.upper(), 1.4)

        edges = list(self.graph.edges(keys=True, data=True))
        if not edges:
            return

        edge_records = []
        for u, v, k, data in edges:
            length = float(data.get('length', 200.0))
            highway = data.get('highway', 'secondary')
            if isinstance(highway, list):
                highway = highway[0]
            road_type = highway if highway in ['motorway', 'primary', 'secondary', 'tertiary', 'residential'] else 'secondary'
            speed = data.get('speed_kph', 40.0)
            if isinstance(speed, list):
                speed = float(speed[0])

            edge_records.append({
                'road_type': road_type,
                'length_meters': length,
                'speed_limit': float(speed)
            })

        if hasattr(self.traffic_provider, 'get_batch_travel_time_sec'):
            times = self.traffic_provider.get_batch_travel_time_sec(
                edge_records=edge_records,
                hour=hour,
                day_of_week=day,
                weather=weather,
                priority=priority
            )
        else:
            times = [self.traffic_provider.get_travel_time_sec(
                road_type=rec['road_type'],
                length_meters=rec['length_meters'],
                speed_limit_kph=rec['speed_limit'],
                hour=hour,
                day_of_week=day,
                weather=weather,
                priority=priority
            ) for rec in edge_records]

        has_live_traffic = bool(getattr(self.traffic_provider, 'is_live_traffic', False))
        for (u, v, k, data), rec, time_sec in zip(edges, edge_records, times):
            length = rec['length_meters']
            speed_kmh = (length / max(1.0, time_sec)) * 3.6

            if not has_live_traffic:
                traffic_level = 'Unavailable'
                effective_time = time_sec
            elif speed_kmh < 18.0:
                traffic_level = 'High'
                effective_time = time_sec * (1.0 + 0.45 * congestion_penalty)
            elif speed_kmh < 35.0:
                traffic_level = 'Medium'
                effective_time = time_sec * (1.0 + 0.20 * congestion_penalty)
            else:
                traffic_level = 'Low'
                effective_time = time_sec

            self.graph[u][v][k]['predicted_time'] = effective_time
            self.graph[u][v][k]['raw_time'] = time_sec
            self.graph[u][v][k]['predicted_speed_kmh'] = round(speed_kmh, 1)
            self.graph[u][v][k]['congestion_level'] = traffic_level

    def haversine_distance(self, lat1, lon1, lat2, lon2):
        R = 6371000.0
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)
        a = math.sin(delta_phi / 2.0)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0)**2
        return 2 * R * math.asin(math.sqrt(a))

    def _single_astar(self, start_node, goal_node, weight_attr='predicted_time', edge_penalties=None):
        """Helper running A* with Euclidean distance heuristic and optional edge penalties."""
        goal_lat = self.graph.nodes[goal_node]['y']
        goal_lon = self.graph.nodes[goal_node]['x']

        open_set = []
        heapq.heappush(open_set, (0.0, start_node))
        came_from = {}
        g_score = {node: float('inf') for node in self.graph.nodes}
        g_score[start_node] = 0.0

        penalties = edge_penalties or {}

        while open_set:
            _, current = heapq.heappop(open_set)

            if current == goal_node:
                path = [current]
                while current in came_from:
                    current = came_from[current]
                    path.append(current)
                path.reverse()
                return path, g_score[goal_node]

            for neighbor in self.graph.neighbors(current):
                edge_data = self.graph.get_edge_data(current, neighbor)[0]
                base_w = edge_data.get(weight_attr, 10.0)

                penalty_mult = penalties.get((current, neighbor), penalties.get((neighbor, current), 1.0))
                edge_cost = base_w * penalty_mult

                tentative_g = g_score[current] + edge_cost
                if tentative_g < g_score.get(neighbor, float('inf')):
                    came_from[neighbor] = current
                    g_score[neighbor] = tentative_g

                    n_lat = self.graph.nodes[neighbor]['y']
                    n_lon = self.graph.nodes[neighbor]['x']
                    dist = self.haversine_distance(n_lat, n_lon, goal_lat, goal_lon)
                    h = dist / self.max_speed_ms if weight_attr != 'length' else dist
                    heapq.heappush(open_set, (tentative_g + h, neighbor))

        return None, float('inf')

    def calculate_route_metrics(self, path):
        """Calculates distance, travel time, and traffic breakdown for a node path."""
        has_live_traffic = bool(getattr(self.traffic_provider, 'is_live_traffic', False))
        default_traffic = 'Low' if has_live_traffic else 'Unavailable'

        if not path:
            return 0.0, 0.0, ('Unavailable' if not has_live_traffic else 'Low'), 0.0, []

        if len(path) == 1:
            node = path[0]
            lat = self.graph.nodes[node]['y']
            lon = self.graph.nodes[node]['x']
            return 0.1, 1.0, default_traffic, 25.0, [[lat, lon]]

        total_length_m = 0.0
        total_time_sec = 0.0
        high_traffic_count = 0
        med_traffic_count = 0
        coords = []

        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            coords.append([self.graph.nodes[u]['y'], self.graph.nodes[u]['x']])
            edge = self.graph.get_edge_data(u, v)[0]
            total_length_m += float(edge.get('length', 100.0))
            total_time_sec += float(edge.get('predicted_time', 5.0))
            c_level = edge.get('congestion_level', 'Low')
            if c_level == 'High':
                high_traffic_count += 1
            elif c_level == 'Medium':
                med_traffic_count += 1

        coords.append([self.graph.nodes[path[-1]]['y'], self.graph.nodes[path[-1]]['x']])

        dist_km = round(total_length_m / 1000.0, 1)
        eta_min = round(total_time_sec / 60.0, 1)
        avg_speed = round((dist_km / (eta_min / 60.0)), 1) if eta_min > 0 else 40.0

        has_live_traffic = bool(getattr(self.traffic_provider, 'is_live_traffic', False))
        if not has_live_traffic:
            traffic_summary = 'Unavailable'
        elif high_traffic_count > len(path) * 0.25:
            traffic_summary = 'High'
        elif med_traffic_count > len(path) * 0.3:
            traffic_summary = 'Medium'
        else:
            traffic_summary = 'Low'

        return dist_km, eta_min, traffic_summary, avg_speed, coords

    def get_alternative_routes(self, start_node, goal_node, k=2, hour=9, day=0, weather='Clear', priority='HIGH'):
        """
        Generates geographically distinct alternative corridors using iterative edge penalties.
        Automatically flags the route with lowest ETA as the best option.
        """
        self.update_all_edge_weights(hour=hour, day=day, weather=weather, priority=priority)

        if start_node == goal_node:
            node_lat = self.graph.nodes[start_node]['y']
            node_lon = self.graph.nodes[start_node]['x']
            has_live = bool(getattr(self.traffic_provider, 'is_live_traffic', False))
            return [{
                'name': 'Route A',
                'distance_km': 0.1,
                'eta_minutes': 1.0,
                'traffic_condition': 'Low' if has_live else 'Unavailable',
                'average_speed_kmh': 25.0,
                'path_nodes': [start_node],
                'coordinates': [[node_lat, node_lon]],
                'is_best': True
            }]

        candidate_paths = []
        edge_penalties = {}
        route_letters = ['A', 'B', 'C']

        for i in range(k):
            path, _ = self._single_astar(start_node, goal_node, weight_attr='predicted_time', edge_penalties=edge_penalties)
            if not path:
                break

            # Overlap check with discovered candidate paths
            is_distinct = True
            current_edges = set(zip(path[:-1], path[1:]))
            for prev_path in candidate_paths:
                prev_edges = set(zip(prev_path[:-1], prev_path[1:]))
                intersection = current_edges.intersection(prev_edges)
                overlap_ratio = len(intersection) / max(1, len(current_edges))
                if overlap_ratio > 0.75:
                    is_distinct = False
                    break

            if is_distinct or len(candidate_paths) == 0:
                candidate_paths.append(path)

            for u, v in zip(path[:-1], path[1:]):
                edge_penalties[(u, v)] = edge_penalties.get((u, v), 1.0) * 3.5

        if not candidate_paths:
            return []

        routes_data = []
        for idx, path in enumerate(candidate_paths):
            dist_km, eta_min, traffic_summary, avg_speed, coords = self.calculate_route_metrics(path)
            routes_data.append({
                'name': f'Route {route_letters[idx] if idx < len(route_letters) else idx + 1}',
                'distance_km': dist_km,
                'eta_minutes': eta_min,
                'traffic_condition': traffic_summary,
                'average_speed_kmh': avg_speed,
                'path_nodes': path,
                'coordinates': coords,
                'is_best': False
            })

        fastest_idx = min(range(len(routes_data)), key=lambda i: routes_data[i]['eta_minutes'])
        routes_data[fastest_idx]['is_best'] = True
        return routes_data

    def recalculate_route(self, current_vehicle_node, incident_node, current_eta_min, hour=9, day=0, weather='Clear', priority='HIGH'):
        """
        Dynamically recalculates the optimal corridor from the vehicle's current location
        to the incident destination under updated traffic conditions.
        """
        new_routes = self.get_alternative_routes(current_vehicle_node, incident_node, k=2, hour=hour, day=day, weather=weather, priority=priority)
        if not new_routes:
            return None

        best_new = new_routes[0]
        time_difference = round(current_eta_min - best_new['eta_minutes'], 1)

        is_beneficial = time_difference > 0.5  # Only switch if saving at least 30 seconds

        return {
            'is_rerouted': is_beneficial,
            'time_difference_min': time_difference,
            'selected_route': best_new,
            'candidate_routes': new_routes,
            'message': (
                f"Faster corridor found! Saved {time_difference} min. Updating vehicle route to {best_new['name']}."
                if is_beneficial else
                "Current corridor remains optimal under prevailing traffic conditions."
            )
        }

    def calculate_baseline_comparison(self, start_node, goal_node, selected_route):
        """
        Computes physical shortest distance route (Dijkstra on distance) and compares
        with the ML-optimized travel-time corridor.
        """
        baseline_path, _ = self._single_astar(start_node, goal_node, weight_attr='length')
        if not baseline_path:
            return None

        b_dist_km, b_eta_min, b_traffic, b_speed, b_coords = self.calculate_route_metrics(baseline_path)
        opt_eta = selected_route['eta_minutes']
        time_saved_min = round(b_eta_min - opt_eta, 1)
        dist_diff_km = round(selected_route['distance_km'] - b_dist_km, 1)

        if time_saved_min > 0:
            explanation = (
                f"Selected {selected_route['name']}: Saves {time_saved_min} min "
                f"({round((time_saved_min / max(1.0, b_eta_min)) * 100)}% faster) compared to shortest-distance path "
                f"by avoiding high-congestion bottlenecks. Average speed: {selected_route['average_speed_kmh']} km/h."
            )
        else:
            explanation = (
                f"Selected {selected_route['name']}: Matches the most direct corridor with free-flowing traffic. "
                f"Predicted ETA: {opt_eta} min at {selected_route['average_speed_kmh']} km/h average speed."
            )

        return {
            'baseline_distance_km': b_dist_km,
            'baseline_eta_min': b_eta_min,
            'baseline_traffic': b_traffic,
            'time_saved_min': max(0.0, time_saved_min),
            'distance_difference_km': dist_diff_km,
            'explanation': explanation,
            'baseline_coordinates': b_coords
        }