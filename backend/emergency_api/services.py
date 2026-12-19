import os
import re
import math
import requests
from datetime import timedelta
import phonenumbers
from django.conf import settings
from django.utils import timezone
import osmnx as ox
from emergency_api.models import (
    EmergencyRequest, EmergencyVehicle, Hospital, IncidentCluster,
    CommonIncident, EmergencyEvidence,
    VehicleAssignment, StatusHistory, EmergencyNotification
)


def assess_emergency_severity(emergency_type: str, patient_condition: str, people_affected: int, description: str = "") -> dict:
    """
    Transparent rule-based scoring module evaluating emergency urgency.
    Strictly rule-based (transparent and explainable; not an AI clinical diagnosis).
    Returns dict:
        score: float
        priority: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
        factors: list of str explanations
    """
    factors = []
    base_scores = {
        'FIRE': 3.2,
        'ACCIDENT': 2.8,
        'MEDICAL': 2.5,
        'CRIME': 2.6,
        'OTHER': 1.5
    }
    score = base_scores.get(emergency_type.upper(), 2.0)
    factors.append(f"Emergency Category ({emergency_type.title()}): Base severity {score:.1f}")

    cond = (patient_condition or "").upper().strip()
    desc = (description or "").lower()

    # Patient condition rules
    if any(k in cond for k in ['UNCONSCIOUS', 'NOT_BREATHING', 'CARDIAC', 'RESPIRATORY_ARREST', 'CHOKING']):
        score += 4.5
        factors.append("Life-threatening condition: Patient unconscious / respiratory arrest (+4.5)")
    elif any(k in cond for k in ['SEVERE_BLEEDING', 'TRAUMA_MAJOR', 'CRITICAL_BURN', 'HEAD_TRAUMA', 'STROKE']):
        score += 3.5
        factors.append("Severe trauma / critical bleeding reported (+3.5)")
    elif any(k in cond for k in ['SERIOUS_INJURY', 'FRACTURE_COMPOUND', 'SMOKE_INHALATION', 'BURNS_MODERATE']):
        score += 2.0
        factors.append("Serious injury / smoke inhalation reported (+2.0)")
    elif any(k in cond for k in ['MINOR_INJURY', 'STABLE', 'CUTS_BRUISES', 'CONSCIOUS']):
        score += 0.5
        factors.append("Minor injury / conscious patient reported (+0.5)")
    elif 'NON_URGENT' in cond:
        score += 0.0
        factors.append("Non-urgent assistance reported (+0.0)")

    # People affected multiplier
    try:
        affected = max(1, int(people_affected or 1))
    except (ValueError, TypeError):
        affected = 1

    if affected >= 5:
        score += 3.0
        factors.append(f"Mass casualty / multi-victim incident: {affected} people affected (+3.0)")
    elif affected >= 3:
        score += 1.8
        factors.append(f"Multiple victims reported: {affected} people affected (+1.8)")
    elif affected == 2:
        score += 0.8
        factors.append(f"2 victims reported (+0.8)")

    # Urgent keywords heuristic
    urgent_keywords = ['trapped', 'fire spreading', 'explosion', 'active shooter', 'armed', 'crushed', 'unresponsive', 'unconscious', 'bleeding heavily', 'gasping']
    found_keywords = [kw for kw in urgent_keywords if kw in desc]
    if found_keywords:
        score += 1.2
        factors.append(f"Urgent keywords detected in description ({', '.join(found_keywords)}) (+1.2)")

    # Priority classification
    if score >= 5.5:
        priority = 'CRITICAL'
    elif score >= 3.6:
        priority = 'HIGH'
    elif score >= 2.2:
        priority = 'MEDIUM'
    else:
        priority = 'LOW'

    return {
        'score': round(score, 2),
        'priority': priority,
        'factors': factors
    }


def compute_effective_priority(emergency_request) -> dict:
    """
    Incorporate waiting time into pending emergency prioritization.
    Ensures critical emergencies are not delayed by newer low-priority requests,
    while preventing long-waiting calls from being indefinitely starved.
    Preserves rule-based clinical scoring; waiting time applies a capped aging boost.
    """
    base_score = float(emergency_request.auto_severity_score or 2.0)
    
    # Priority override takes precedence if set by operator
    if emergency_request.priority_override:
        override_scores = {'CRITICAL': 6.5, 'HIGH': 4.5, 'MEDIUM': 2.8, 'LOW': 1.5}
        base_score = override_scores.get(emergency_request.priority_override, base_score)

    elapsed_seconds = max(0.0, (timezone.now() - emergency_request.created_at).total_seconds())
    waiting_minutes = round(elapsed_seconds / 60.0, 1)

    # Aging boost: +0.05 per minute waited, capped at 1.8 points.
    # This prevents a LOW priority call (1.5) from ever reaching CRITICAL (>= 5.5),
    # ensuring critical emergencies are never overtaken by older low-priority requests.
    waiting_boost = min(1.8, round((waiting_minutes / 10.0) * 0.5, 2))
    effective_score = round(base_score + waiting_boost, 2)

    if effective_score >= 5.5 or emergency_request.priority == 'CRITICAL':
        effective_priority = 'CRITICAL'
    elif effective_score >= 3.6 or emergency_request.priority == 'HIGH':
        effective_priority = 'HIGH'
    elif effective_score >= 2.2 or emergency_request.priority == 'MEDIUM':
        effective_priority = 'MEDIUM'
    else:
        effective_priority = 'LOW'

    return {
        'base_severity_score': base_score,
        'waiting_minutes': waiting_minutes,
        'waiting_boost': waiting_boost,
        'effective_score': effective_score,
        'effective_priority': effective_priority
    }


def find_or_create_incident_cluster(emergency_request, radius_meters=400, window_minutes=60):
    """
    Detects multiple emergency requests raised within geographical proximity (radius_meters)
    and time window (window_minutes).
    Links them to an IncidentCluster without automatically cancelling or merging requests.
    Enables operator to supervise cluster and dispatch multiple resources for major incidents.
    """
    from emergency_api.views import ROUTER

    time_cutoff = timezone.now() - timedelta(minutes=window_minutes)
    candidates = EmergencyRequest.objects.filter(
        created_at__gte=time_cutoff
    ).exclude(
        id=emergency_request.id
    ).exclude(
        status__in=EmergencyRequest.TERMINAL_STATUSES
    )

    cluster_matches = []
    for cand in candidates:
        dist = ROUTER.haversine_distance(
            emergency_request.latitude, emergency_request.longitude,
            cand.latitude, cand.longitude
        )
        if dist <= radius_meters:
            # Check compatible types (e.g. MEDICAL & ACCIDENT, or identical types)
            type_compat = (
                cand.incident_type == emergency_request.incident_type or
                (cand.incident_type in ['MEDICAL', 'ACCIDENT'] and emergency_request.incident_type in ['MEDICAL', 'ACCIDENT'])
            )
            if type_compat:
                cluster_matches.append((cand, dist))

    if not cluster_matches:
        return None

    # Check if any matching request is already in a cluster
    existing_cluster = None
    for cand, dist in cluster_matches:
        if cand.incident_cluster:
            existing_cluster = cand.incident_cluster
            break

    if not existing_cluster:
        first_cand = cluster_matches[0][0]
        c_code = IncidentCluster.generate_next_cluster_code()
        c_lat = (emergency_request.latitude + first_cand.latitude) / 2.0
        c_lon = (emergency_request.longitude + first_cand.longitude) / 2.0
        existing_cluster = IncidentCluster.objects.create(
            cluster_code=c_code,
            incident_type=emergency_request.incident_type,
            centroid_lat=c_lat,
            centroid_lon=c_lon,
            total_affected_estimated=emergency_request.people_affected + first_cand.people_affected,
            aggregate_severity=emergency_request.priority
        )
        first_cand.incident_cluster = existing_cluster
        first_cand.save(update_fields=['incident_cluster'])

    emergency_request.incident_cluster = existing_cluster
    emergency_request.save(update_fields=['incident_cluster'])

    # Recalculate cluster aggregates
    all_reqs = list(existing_cluster.emergency_requests.all())
    total_affected = sum(r.people_affected for r in all_reqs)
    has_critical = any(r.priority == 'CRITICAL' for r in all_reqs)
    has_high = any(r.priority == 'HIGH' for r in all_reqs)

    if total_affected >= 4 or has_critical:
        agg_sev = 'CRITICAL'
    elif total_affected >= 2 or has_high:
        agg_sev = 'HIGH'
    else:
        agg_sev = 'MEDIUM'

    existing_cluster.total_affected_estimated = total_affected
    existing_cluster.aggregate_severity = agg_sev
    existing_cluster.save()

    # Create notification
    EmergencyNotification.objects.create(
        emergency=emergency_request,
        citizen=emergency_request.citizen,
        notification_type='CLUSTER_DETECTED',
        title=f"Incident Cluster Detected: {existing_cluster.cluster_code}",
        message=f"Located within {radius_meters}m of {len(all_reqs)} related emergency call(s). Combined affected estimated: {total_affected} persons."
    )

    return existing_cluster


def _query_external_routing_service(lat1: float, lon1: float, lat2: float, lon2: float):
    """Queries optional configured OSRM-compatible routing service when coordinates fall outside local OSM graph."""
    base_url = getattr(settings, 'ROUTING_SERVICE_URL', '').strip().rstrip('/')
    if not base_url:
        return None
    try:
        url = f"{base_url}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"
        resp = requests.get(url, timeout=5)
        if resp.status_code != 200:
            return None
        payload = resp.json()
        routes = payload.get('routes') or []
        if not routes:
            return None
        r0 = routes[0]
        geom = (r0.get('geometry') or {}).get('coordinates') or []
        coords = [[float(c[1]), float(c[0])] for c in geom if len(c) >= 2]
        if len(coords) < 2:
            return None
        return {
            'name': 'External OSM Routing Service',
            'distance_km': round(float(r0.get('distance', 0.0)) / 1000.0, 2),
            'eta_minutes': round(float(r0.get('duration', 0.0)) / 60.0, 1),
            'traffic_condition': 'Unavailable',
            'coordinates': coords,
            'route_available': True,
            'route_source': 'EXTERNAL_ROUTING_SERVICE',
            'route_error': ''
        }
    except Exception:
        return None


def _compute_single_leg_osm(router, road_graph, lat1, lon1, lat2, lon2, hour=9, weather='Clear', priority='HIGH', max_snap_meters=2000.0):
    """Computes a single road-network leg via local OSM A* or configured external routing; never fabricates straight-line routes."""
    try:
        n1 = ox.distance.nearest_nodes(road_graph, lon1, lat1)
        n2 = ox.distance.nearest_nodes(road_graph, lon2, lat2)
        d1 = haversine_distance_meters(lat1, lon1, road_graph.nodes[n1]['y'], road_graph.nodes[n1]['x'])
        d2 = haversine_distance_meters(lat2, lon2, road_graph.nodes[n2]['y'], road_graph.nodes[n2]['x'])
        if d1 <= max_snap_meters and d2 <= max_snap_meters:
            routes = router.get_alternative_routes(n1, n2, k=1, hour=hour, weather=weather, priority=priority)
            if routes:
                r = dict(routes[0])
                coords = list(r.get('coordinates') or [])
                if coords:
                    if coords[0] != [lat1, lon1]:
                        coords.insert(0, [lat1, lon1])
                    if coords[-1] != [lat2, lon2]:
                        coords.append([lat2, lon2])
                    r['coordinates'] = coords
                    r['route_available'] = True
                    r['route_source'] = 'LOCAL_OSM_ASTAR'
                    r['route_error'] = ''
                    return r
    except Exception:
        pass

    ext = _query_external_routing_service(lat1, lon1, lat2, lon2)
    if ext:
        return ext

    return {
        'name': 'Routing Unavailable',
        'distance_km': None,
        'eta_minutes': None,
        'traffic_condition': 'Unavailable',
        'coordinates': [],
        'route_available': False,
        'route_source': 'UNAVAILABLE',
        'route_error': (
            'Road-network routing unavailable: coordinates fall outside the loaded Greater Noida '
            'OpenStreetMap road graph coverage (~5 km radius) and no external ROUTING_SERVICE_URL is configured.'
        )
    }


def compute_two_leg_route(router, road_graph, vehicle_lat, vehicle_lon, incident_lat, incident_lon, hospital_lat=None, hospital_lon=None, hour=9, weather='Clear', priority='HIGH'):
    """
    Computes:
    - Leg 1: Assigned vehicle -> Incident scene (real OpenStreetMap A* or configured routing service)
    - Leg 2 (if hospital coords provided): Incident scene -> Destination Hospital
    Never fabricates a fake straight-line route when routing is unavailable.
    """
    leg1 = _compute_single_leg_osm(
        router, road_graph,
        vehicle_lat, vehicle_lon,
        incident_lat, incident_lon,
        hour=hour, weather=weather, priority=priority
    )

    leg2 = None
    if hospital_lat is not None and hospital_lon is not None:
        leg2 = _compute_single_leg_osm(
            router, road_graph,
            incident_lat, incident_lon,
            hospital_lat, hospital_lon,
            hour=hour, weather=weather, priority=priority
        )

    return {
        'leg1': leg1,
        'leg2': leg2
    }


def record_status_transition(emergency: EmergencyRequest, new_status: str, changed_by: str = "System", comments: str = ""):
    """
    Safely transitions emergency status, records StatusHistory entry,
    creates EmergencyNotification, and adjusts vehicle status upon completion/cancellation.
    """
    old_status = emergency.status
    emergency.status = new_status
    emergency.save()

    StatusHistory.objects.create(
        emergency=emergency,
        from_status=old_status,
        to_status=new_status,
        changed_by=changed_by,
        comments=comments
    )

    status_titles = {
        'SUBMITTED': 'Emergency Request Submitted',
        'UNDER_ASSESSMENT': 'Under Severity Assessment',
        'AWAITING_ASSIGNMENT': 'Awaiting Vehicle Assignment',
        'VEHICLE_ASSIGNED': 'Emergency Vehicle Assigned',
        'DISPATCHED': 'Emergency Vehicle Dispatched',
        'EN_ROUTE': 'Vehicle En Route to Scene',
        'ARRIVED': 'Vehicle Arrived at Incident Scene',
        'TRANSPORTING_PATIENT': 'Patient Transport to Hospital in Progress',
        'COMPLETED': 'Emergency Call Completed',
        'RESOLVED': 'Emergency Call Resolved',
        'CANCELLED': 'Emergency Call Cancelled'
    }

    notification_type_map = {
        'SUBMITTED': 'EMERGENCY_CREATED',
        'UNDER_ASSESSMENT': 'SEVERITY_ASSESSED',
        'AWAITING_ASSIGNMENT': 'EMERGENCY_CREATED',
        'VEHICLE_ASSIGNED': 'VEHICLE_ASSIGNED',
        'DISPATCHED': 'VEHICLE_ASSIGNED',
        'EN_ROUTE': 'VEHICLE_EN_ROUTE',
        'ARRIVED': 'VEHICLE_ARRIVED',
        'TRANSPORTING_PATIENT': 'TRANSPORTING_PATIENT',
        'COMPLETED': 'EMERGENCY_COMPLETED',
        'RESOLVED': 'EMERGENCY_COMPLETED',
        'CANCELLED': 'EMERGENCY_CANCELLED'
    }

    title = status_titles.get(new_status, f"Status: {new_status}")
    ntype = notification_type_map.get(new_status, 'ETA_UPDATED')
    msg = comments or f"Emergency #{emergency.request_uid or emergency.id} transitioned to {emergency.get_status_display()}."

    EmergencyNotification.objects.create(
        emergency=emergency,
        citizen=emergency.citizen,
        notification_type=ntype,
        title=title,
        message=msg
    )

    # If terminal (completed/resolved/cancelled), release all linked active assignments & free vehicles cleanly
    if new_status in EmergencyRequest.TERMINAL_STATUSES:
        now = timezone.now()
        active_asgns = list(
            VehicleAssignment.objects.filter(emergency=emergency, is_active=True).select_related('vehicle')
        )
        candidate_vehicles = {}
        if emergency.assigned_vehicle:
            candidate_vehicles[emergency.assigned_vehicle.id] = emergency.assigned_vehicle
        for asgn in active_asgns:
            candidate_vehicles[asgn.vehicle_id] = asgn.vehicle

        if active_asgns:
            VehicleAssignment.objects.filter(
                pk__in=[a.pk for a in active_asgns], is_active=True
            ).update(is_active=False, released_at=now)

        for v in candidate_vehicles.values():
            other_active_req = EmergencyRequest.objects.filter(
                assigned_vehicle=v
            ).exclude(
                pk=emergency.pk
            ).exclude(
                status__in=EmergencyRequest.TERMINAL_STATUSES
            ).exists()
            other_active_asgn = VehicleAssignment.objects.filter(
                vehicle=v, is_active=True
            ).exists()
            if not other_active_req and not other_active_asgn and v.status != 'OFFLINE':
                v.status = 'AVAILABLE'
                v.save(update_fields=['status', 'updated_at'])

        if emergency.common_incident_id and emergency.common_incident.status not in ('REJECTED', 'RESOLVED'):
            still_open = emergency.common_incident.emergency_requests.exclude(
                status__in=EmergencyRequest.TERMINAL_STATUSES
            ).exists()
            if not still_open:
                emergency.common_incident.status = 'RESOLVED'
                emergency.common_incident.save(update_fields=['status', 'updated_at'])


# ============================================================================
# EVIDENCE VALIDATION, STORAGE & SAME-LOCATION COMMON INCIDENT GROUPING
# ============================================================================

ALLOWED_MIME_BY_EXT = {
    '.jpg': {'image/jpeg', 'image/jpg', 'image/pjpeg'},
    '.jpeg': {'image/jpeg', 'image/jpg', 'image/pjpeg'},
    '.png': {'image/png'},
    '.webp': {'image/webp'},
    '.mp4': {'video/mp4', 'application/mp4'},
    '.mov': {'video/quicktime', 'video/mov'},
    '.webm': {'video/webm'},
}

DEFAULT_MIME_BY_EXT = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
    '.mp4': 'video/mp4',
    '.mov': 'video/quicktime',
    '.webm': 'video/webm',
}


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great-circle distance in meters between two WGS84 coordinates."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def _has_valid_media_signature(ext: str, header: bytes) -> bool:
    """Verifies file header magic bytes match the declared photo or video extension."""
    if not header:
        return False
    if ext in ('.jpg', '.jpeg'):
        return len(header) >= 3 and header[:3] == b'\xff\xd8\xff'
    if ext == '.png':
        return len(header) >= 8 and header[:8] == b'\x89PNG\r\n\x1a\n'
    if ext == '.webp':
        return len(header) >= 12 and header[:4] == b'RIFF' and header[8:12] == b'WEBP'
    if ext == '.mp4':
        return len(header) >= 12 and b'ftyp' in header[4:12]
    if ext == '.mov':
        return len(header) >= 8 and (b'ftyp' in header[4:12] or header[4:8] in (b'moov', b'mdat', b'wide', b'free', b'skip', b'pnot'))
    if ext == '.webm':
        return len(header) >= 4 and header[:4] == b'\x1a\x45\xdf\xa3'
    return False


def validate_evidence_file(uploaded_file) -> dict:
    """
    Validates uploaded photo/video file extension, MIME type, binary header signature,
    and size limits. Raises ValueError with clear reason on failure.
    """
    original_name = os.path.basename(getattr(uploaded_file, 'name', '') or '')
    if not original_name:
        raise ValueError("Uploaded file is missing a filename.")

    ext = os.path.splitext(original_name)[1].lower()
    allowed_images = getattr(settings, 'EVIDENCE_ALLOWED_IMAGE_EXTENSIONS', {'.jpg', '.jpeg', '.png', '.webp'})
    allowed_videos = getattr(settings, 'EVIDENCE_ALLOWED_VIDEO_EXTENSIONS', {'.mp4', '.mov', '.webm'})

    if ext in allowed_images:
        media_type = 'IMAGE'
        max_bytes = getattr(settings, 'EVIDENCE_MAX_IMAGE_SIZE_BYTES', 10 * 1024 * 1024)
    elif ext in allowed_videos:
        media_type = 'VIDEO'
        max_bytes = getattr(settings, 'EVIDENCE_MAX_VIDEO_SIZE_BYTES', 50 * 1024 * 1024)
    else:
        raise ValueError(
            f"Unsupported file type '{ext or 'unknown'}' for '{original_name}'. "
            "Allowed formats: JPG, JPEG, PNG, WEBP, MP4, MOV, WEBM."
        )

    size_bytes = int(getattr(uploaded_file, 'size', 0) or 0)
    if size_bytes <= 0:
        raise ValueError(f"File '{original_name}' is empty (0 bytes).")
    if size_bytes > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024), 1)
        actual_mb = round(size_bytes / (1024 * 1024), 2)
        raise ValueError(
            f"File '{original_name}' ({actual_mb} MB) exceeds the {max_mb} MB limit for {media_type.lower()} files."
        )

    raw_mime = (getattr(uploaded_file, 'content_type', '') or '').split(';')[0].strip().lower()
    expected_mimes = ALLOWED_MIME_BY_EXT.get(ext, set())
    if raw_mime and raw_mime != 'application/octet-stream' and raw_mime not in expected_mimes:
        raise ValueError(
            f"Invalid MIME type '{raw_mime}' for '{original_name}'. Expected {', '.join(sorted(expected_mimes))}."
        )

    # Read magic bytes safely and rewind stream
    pos = uploaded_file.tell() if hasattr(uploaded_file, 'tell') else 0
    try:
        header = uploaded_file.read(32)
    finally:
        if hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(pos)

    if not _has_valid_media_signature(ext, header):
        raise ValueError(
            f"File '{original_name}' failed content validation. Its file signature does not match {ext.upper()}."
        )

    final_mime = raw_mime if (raw_mime and raw_mime in expected_mimes) else DEFAULT_MIME_BY_EXT[ext]
    return {
        'original_filename': original_name[:255],
        'media_type': media_type,
        'mime_type': final_mime,
        'extension': ext,
        'size_bytes': size_bytes,
    }


def save_evidence_files(emergency_request, files_list, citizen_user=None) -> list:
    """
    Atomically validates all uploaded evidence files first, then persists files
    to private MEDIA_ROOT and creates EmergencyEvidence database records.
    """
    if not files_list:
        return []

    max_files = getattr(settings, 'EVIDENCE_MAX_FILES_PER_REQUEST', 10)
    existing_count = emergency_request.evidence_items.count()
    if existing_count + len(files_list) > max_files:
        raise ValueError(f"Maximum {max_files} evidence files allowed per emergency request.")

    # Phase 1: Validate every file before writing anything to disk or DB
    validated_meta = [validate_evidence_file(f) for f in files_list]

    uploader_ref = (
        citizen_user.full_name if citizen_user
        else "Citizen Reporter (Unregistered)"
    )

    created_items = []
    for f_obj, meta in zip(files_list, validated_meta):
        if hasattr(f_obj, 'seek'):
            f_obj.seek(0)
        ev = EmergencyEvidence.objects.create(
            emergency_request=emergency_request,
            uploaded_by=citizen_user,
            uploader_reference=uploader_ref,
            file=f_obj,
            original_filename=meta['original_filename'],
            media_type=meta['media_type'],
            mime_type=meta['mime_type'],
            file_extension=meta['extension'],
            file_size_bytes=meta['size_bytes'],
        )
        created_items.append(ev)

    return created_items


_STOPWORDS = {
    'the', 'a', 'an', 'in', 'on', 'at', 'near', 'by', 'of', 'for', 'to', 'and', 'or', 'is',
    'are', 'was', 'with', 'from', 'help', 'urgent', 'emergency', 'please', 'need', 'immediate',
    'greater', 'noida', 'sector', 'road', 'gps', 'live', 'location', 'report', 'person', 'people'
}

_SUBCONTEXT_GROUPS = {
    'TRAFFIC_CRASH': {
        'accident', 'crash', 'collision', 'pileup', 'car', 'cars', 'bike', 'motorcycle',
        'truck', 'bus', 'highway', 'intersection', 'hit', 'overturned', 'vehicle', 'vehicles'
    },
    'CARDIAC_STROKE': {
        'cardiac', 'heart', 'chest', 'stroke', 'palpitation', 'angina', 'breathing', 'breathless'
    },
    'OBSTETRIC_ILLNESS': {
        'pregnant', 'pregnancy', 'labor', 'delivery', 'allergy', 'allergic', 'asthma',
        'seizure', 'diabetes', 'poison', 'poisoning', 'fainted'
    },
    'STRUCTURE_FIRE': {
        'apartment', 'flat', 'house', 'kitchen', 'cylinder', 'lpg', 'short', 'circuit',
        'warehouse', 'factory', 'building', 'floor', 'room', 'shop'
    },
    'OPEN_FIRE': {
        'forest', 'grass', 'bush', 'trash', 'dumpster', 'garbage', 'car', 'truck', 'bus'
    },
    'PROPERTY_CRIME': {
        'robbery', 'theft', 'burglary', 'snatching', 'pickpocket', 'stolen', 'breakin'
    },
    'VIOLENT_CRIME': {
        'shooter', 'gun', 'knife', 'stabbing', 'weapon', 'armed', 'hostage', 'kidnapping'
    },
}


def _tokenize_details(text: str) -> set:
    words = re.findall(r'[a-z0-9]+', (text or '').lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _detect_subcontexts(tokens: set) -> set:
    matched = set()
    for ctx_name, keywords in _SUBCONTEXT_GROUPS.items():
        if tokens.intersection(keywords):
            matched.add(ctx_name)
    return matched


def _extract_unit_markers(text: str) -> set:
    return set(re.findall(r'(?:flat|room|apt|apartment|house|plot|shop|floor|gate)\s*[-#:]?\s*([a-z0-9]+)', (text or '').lower()))


def evaluate_report_relatedness(req_a: EmergencyRequest, req_b: EmergencyRequest, distance_m: float, radius_meters: float, window_minutes: int) -> tuple:
    """
    Multi-factor comparison evaluating whether two emergency requests describe the same real-world incident.
    Considers GPS proximity, time delta, emergency type, and incident details.
    Returns (is_related: bool, reason: str).
    """
    if distance_m > radius_meters:
        return False, f"Distance {distance_m:.1f}m exceeds {radius_meters:.0f}m threshold"

    time_diff_sec = abs((req_a.created_at - req_b.created_at).total_seconds())
    time_diff_min = time_diff_sec / 60.0
    if time_diff_min > window_minutes:
        return False, f"Time gap {time_diff_min:.1f} min exceeds {window_minutes} min window"

    type_a = (req_a.incident_type or '').upper()
    type_b = (req_b.incident_type or '').upper()

    details_a = f"{req_a.description} {req_a.evidence_notes} {req_a.patient_condition} {req_a.location_name}"
    details_b = f"{req_b.description} {req_b.evidence_notes} {req_b.patient_condition} {req_b.location_name}"
    tokens_a = _tokenize_details(details_a)
    tokens_b = _tokenize_details(details_b)
    ctx_a = _detect_subcontexts(tokens_a)
    ctx_b = _detect_subcontexts(tokens_b)

    # 1. Emergency Type compatibility
    if type_a != type_b:
        if {type_a, type_b} == {'MEDICAL', 'ACCIDENT'}:
            # Only group MEDICAL + ACCIDENT if neither is a distinct clinical/indoor illness
            clinical_only = {'CARDIAC_STROKE', 'OBSTETRIC_ILLNESS'}
            if ctx_a.intersection(clinical_only) or ctx_b.intersection(clinical_only):
                return False, "Unrelated clinical medical condition vs road accident"
        else:
            return False, f"Incompatible emergency types ({type_a} vs {type_b})"

    # 2. Specific unit/flat/room conflict (e.g., Flat 101 vs Flat 405 in same building)
    units_a = _extract_unit_markers(f"{req_a.location_name} {req_a.description}")
    units_b = _extract_unit_markers(f"{req_b.location_name} {req_b.description}")
    if units_a and units_b and units_a.isdisjoint(units_b):
        return False, "Distinct unit/room numbers indicate separate incidents"

    # 3. Incident detail sub-context conflict check
    if ctx_a and ctx_b and ctx_a.isdisjoint(ctx_b):
        return False, f"Conflicting incident contexts ({', '.join(sorted(ctx_a))} vs {', '.join(sorted(ctx_b))})"

    # 4. If both reports have rich distinct descriptions with different conditions and zero shared keywords
    desc_tokens_a = _tokenize_details(f"{req_a.description} {req_a.evidence_notes}")
    desc_tokens_b = _tokenize_details(f"{req_b.description} {req_b.evidence_notes}")
    cond_a = (req_a.patient_condition or '').upper().strip()
    cond_b = (req_b.patient_condition or '').upper().strip()
    if (
        len(desc_tokens_a) >= 3 and len(desc_tokens_b) >= 3
        and desc_tokens_a.isdisjoint(desc_tokens_b)
        and cond_a and cond_b and cond_a != cond_b
    ):
        return False, "Distinct incident descriptions and patient conditions"

    reason = (
        f"Within {distance_m:.1f}m (<= {radius_meters:.0f}m), {time_diff_min:.1f} min apart, "
        f"matching category ({type_a})"
    )
    return True, reason


def recalculate_common_incident_aggregates(common_incident: CommonIncident):
    """Recalculates centroid, affected count, severity, and location summary for a CommonIncident."""
    reqs = list(common_incident.emergency_requests.all().order_by('created_at'))
    if not reqs:
        common_incident.total_affected_estimated = 0
        common_incident.save()
        return common_incident

    common_incident.centroid_lat = sum(r.latitude for r in reqs) / len(reqs)
    common_incident.centroid_lon = sum(r.longitude for r in reqs) / len(reqs)
    common_incident.total_affected_estimated = sum(max(1, r.people_affected) for r in reqs)

    priorities = {r.priority for r in reqs}
    if 'CRITICAL' in priorities or common_incident.total_affected_estimated >= 4:
        common_incident.severity = 'CRITICAL'
    elif 'HIGH' in priorities or common_incident.total_affected_estimated >= 2:
        common_incident.severity = 'HIGH'
    elif 'MEDIUM' in priorities:
        common_incident.severity = 'MEDIUM'
    else:
        common_incident.severity = 'LOW'

    if not common_incident.location_name:
        common_incident.location_name = reqs[0].location_name

    common_incident.save()
    return common_incident


def find_or_create_common_incident(emergency_request: EmergencyRequest, radius_meters=None, window_minutes=None):
    """
    Compares GPS coordinates, time difference, emergency type, and incident details
    against active reports. Associates related reports with one CommonIncident ID
    while keeping each individual EmergencyRequest completely intact.
    """
    if radius_meters is None:
        radius_meters = float(getattr(settings, 'INCIDENT_GROUPING_RADIUS_METERS', 100.0))
    if window_minutes is None:
        window_minutes = int(getattr(settings, 'INCIDENT_GROUPING_WINDOW_MINUTES', 60))

    excluded_ids = set(emergency_request.excluded_common_incidents or [])
    time_cutoff = emergency_request.created_at - timedelta(minutes=window_minutes)

    candidates = EmergencyRequest.objects.filter(
        created_at__gte=time_cutoff
    ).exclude(
        id=emergency_request.id
    ).exclude(
        status__in=EmergencyRequest.TERMINAL_STATUSES
    ).select_related('common_incident')

    matches = []
    for cand in candidates:
        if cand.common_incident_id and (
            cand.common_incident_id in excluded_ids or
            cand.common_incident.status == 'REJECTED'
        ):
            continue
        if emergency_request.id in (cand.excluded_common_incidents or []):
            continue

        dist_m = haversine_distance_meters(
            emergency_request.latitude, emergency_request.longitude,
            cand.latitude, cand.longitude
        )
        is_related, reason = evaluate_report_relatedness(
            emergency_request, cand, dist_m, radius_meters, window_minutes
        )
        if is_related:
            matches.append((cand, dist_m, reason))

    if not matches:
        return None

    # Sort closest match first
    matches.sort(key=lambda item: item[1])

    # Reuse existing active CommonIncident if any matched request already belongs to one
    common_inc = None
    for cand, dist_m, reason in matches:
        if cand.common_incident and cand.common_incident.status in ('PENDING_REVIEW', 'CONFIRMED'):
            if cand.common_incident_id not in excluded_ids:
                common_inc = cand.common_incident
                break

    if not common_inc:
        first_cand, first_dist, first_reason = matches[0]
        common_inc = CommonIncident.objects.create(
            incident_type=emergency_request.incident_type,
            severity=emergency_request.priority,
            location_name=first_cand.location_name or emergency_request.location_name,
            centroid_lat=(emergency_request.latitude + first_cand.latitude) / 2.0,
            centroid_lon=(emergency_request.longitude + first_cand.longitude) / 2.0,
            proximity_radius_meters=radius_meters,
            total_affected_estimated=emergency_request.people_affected + first_cand.people_affected,
            status='PENDING_REVIEW',
            grouping_reason=first_reason,
            incident_cluster=emergency_request.incident_cluster or first_cand.incident_cluster
        )
        first_cand.common_incident = common_inc
        first_cand.grouping_metadata = {
            'grouped_at': timezone.now().isoformat(),
            'distance_meters': round(first_dist, 1),
            'reason': first_reason
        }
        first_cand.save(update_fields=['common_incident', 'grouping_metadata'])

    # Link all newly matched ungrouped candidates + current request without modifying original report fields
    best_dist, best_reason = matches[0][1], matches[0][2]
    for cand, dist_m, reason in matches:
        if not cand.common_incident_id and common_inc.id not in (cand.excluded_common_incidents or []):
            cand.common_incident = common_inc
            cand.grouping_metadata = {
                'grouped_at': timezone.now().isoformat(),
                'distance_meters': round(dist_m, 1),
                'reason': reason
            }
            cand.save(update_fields=['common_incident', 'grouping_metadata'])

    emergency_request.common_incident = common_inc
    emergency_request.grouping_metadata = {
        'grouped_at': timezone.now().isoformat(),
        'distance_meters': round(best_dist, 1),
        'reason': best_reason
    }
    emergency_request.save(update_fields=['common_incident', 'grouping_metadata'])

    if emergency_request.incident_cluster and not common_inc.incident_cluster:
        common_inc.incident_cluster = emergency_request.incident_cluster

    recalculate_common_incident_aggregates(common_inc)
    total_reports = common_inc.emergency_requests.count()
    common_inc.grouping_reason = (
        f"{total_reports} reports grouped within {radius_meters:.0f}m proximity "
        f"(nearest {best_dist:.1f}m, type {common_inc.incident_type})."
    )
    common_inc.save(update_fields=['grouping_reason', 'incident_cluster'])

    EmergencyNotification.objects.create(
        emergency=emergency_request,
        citizen=emergency_request.citizen,
        notification_type='COMMON_INCIDENT_GROUPED',
        title=f"Common Incident Linked: {common_inc.common_incident_id}",
        message=(
            f"Report associated with Common Incident {common_inc.common_incident_id} "
            f"({total_reports} related reports within {radius_meters:.0f}m)."
        )
    )

    return common_inc


# ============================================================================
# STRICT INDIAN MOBILE NUMBER VALIDATION & E.164 NORMALIZATION
# ============================================================================

INDIAN_MOBILE_REGEX = re.compile(r'^[6-9][0-9]{9}$')


def validate_and_normalize_indian_mobile(raw_value, field_label: str = "Mobile number") -> str:
    """
    Validates an Indian mobile number using strict digit/prefix rules and Python's
    `phonenumbers` library (region='IN'), normalizing valid numbers to '+91XXXXXXXXXX'.
    Rejects non-+91 country codes, non-numeric characters, landlines, and wrong lengths.
    """
    if raw_value is None:
        raise ValueError(f"{field_label} is required.")

    raw = str(raw_value).strip()
    if not raw:
        raise ValueError(f"{field_label} is required.")

    # Disallow alphabetic or special characters (only digits, leading '+', spaces, hyphens allowed)
    if not re.fullmatch(r'\+?[\d\s-]+', raw):
        raise ValueError(
            f"{field_label} must contain only numeric digits (invalid characters detected)."
        )

    # Check country code if '+' is provided
    if raw.startswith('+'):
        if not raw.startswith('+91'):
            raise ValueError(
                f"Invalid country code for {field_label}. Only India (+91) mobile numbers are allowed."
            )
        national_part = raw[3:]
    else:
        national_part = raw

    digits_only = re.sub(r'[\s-]+', '', national_part)

    if len(digits_only) != 10:
        raise ValueError(
            f"{field_label} must be exactly 10 digits after +91 (got {len(digits_only)} digits)."
        )

    if not INDIAN_MOBILE_REGEX.match(digits_only):
        raise ValueError(
            f"{field_label} must be a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9."
        )

    e164_candidate = f"+91{digits_only}"
    try:
        parsed = phonenumbers.parse(e164_candidate, "IN")
    except phonenumbers.NumberParseException:
        raise ValueError(f"{field_label} could not be parsed as a valid Indian mobile number.")

    if not phonenumbers.is_valid_number(parsed) or phonenumbers.region_code_for_number(parsed) != "IN":
        raise ValueError(f"{field_label} is not a valid Indian mobile number.")

    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
