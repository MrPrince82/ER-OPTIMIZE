import os
import osmnx as ox
import networkx as nx

GRAPH_PATH = os.path.join(os.path.dirname(__file__), "road_network", "galgotias_area.graphml")

def download_and_save_graph(center_point=(28.4608, 77.4938), dist=5000, filename=GRAPH_PATH):
    print(f"Downloading drivable road network around {center_point}...")
    graph = ox.graph_from_point(center_point, dist=dist, network_type='drive')
    graph = ox.add_edge_speeds(graph)
    graph = ox.add_edge_travel_times(graph)
    ox.save_graphml(graph, filename)
    print(f"Road network saved successfully: {len(graph.nodes)} nodes, {len(graph.edges)} edges.")
    return graph

def load_graph(filename=GRAPH_PATH):
    return ox.load_graphml(filename)

def get_galgotias_graph():
    """Loads cached OSM graph or downloads it if missing."""
    if os.path.exists(GRAPH_PATH):
        return ox.load_graphml(GRAPH_PATH)
    return download_and_save_graph(filename=GRAPH_PATH)

if __name__ == "__main__":
    download_and_save_graph()