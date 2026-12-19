import sys
import os
import math
import json
import random
import logging
import threading
from datetime import timedelta
import pandas as pd
import numpy as np
import osmnx as ox
from django.utils import timezone
from django.shortcuts import render
from django.http import FileResponse
from django.conf import settings
from django.views.generic import TemplateView
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db import transaction
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired

# Include core_engine in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORE_DIR = os.path.join(BASE_DIR, "core_engine")
if CORE_DIR not in sys.path:
    sys.path.append(CORE_DIR)

from osm_loader import get_galgotias_graph
from astar_routing import MLRouteOptimizer
from traffic_provider import get_configured_traffic_provider
from emergency_api.models import (
    CitizenUser, Organization, EmergencyVehicle, Hospital,
    EmergencyRequest, EmergencyNotification, VehicleLocationLog,
    IncidentCluster, CommonIncident, EmergencyEvidence,
    VehicleAssignment, StatusHistory
)
from emergency_api.services import (
    assess_emergency_severity,
    compute_effective_priority,
    find_or_create_incident_cluster,
    find_or_create_common_incident,
    recalculate_common_incident_aggregates,
    validate_evidence_file,
    save_evidence_files,
    validate_and_normalize_indian_mobile,
    haversine_distance_meters,
    compute_two_leg_route,
    _compute_single_leg_osm,
    record_status_transition
)

logger = logging.getLogger('emergency_api')

# Global in-memory OpenStreetMap road graph and modular TrafficDataProvider
ROAD_GRAPH = get_galgotias_graph()
TRAFFIC_PROVIDER = get_configured_traffic_provider()
ROUTER = MLRouteOptimizer(ROAD_GRAPH, TRAFFIC_PROVIDER)

# Concurrency thread lock for safe atomic vehicle assignment
DISPATCH_LOCK = threading.Lock()

# Auth Token Signer (configured via environment variable)
AUTH_SIGNER = TimestampSigner(salt=getattr(settings, 'AUTH_TOKEN_SALT', 'er-optimize-auth-salt'))


def generate_auth_token(payload):
    """Generates a secure, timestamped authentication token."""
    return AUTH_SIGNER.sign_object(payload)


def get_authenticated_user(request):
    """Extracts and verifies user token from Authorization header or session."""
    token = None
    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        token = auth_header.split('Bearer ')[1].strip()
    elif 'X-Auth-Token' in request.headers:
        token = request.headers['X-Auth-Token'].strip()
    elif hasattr(request, 'session') and request.session.get('auth_token'):
        token = request.session.get('auth_token')

    if not token:
        return None

    try:
        payload = AUTH_SIGNER.unsign_object(token, max_age=86400 * 7)  # 7 days valid
        return payload
    except (BadSignature, SignatureExpired):
        return None


def create_emergency_notification(emergency, notification_type, title, message):
    """Creates an in-app emergency status lifecycle notification."""
    try:
        return EmergencyNotification.objects.create(
            emergency=emergency,
            citizen=emergency.citizen,
            notification_type=notification_type,
            title=title,
            message=message
        )
    except Exception as e:
        print(f"Failed to create notification: {e}")
        return None


def require_operator_or_admin(request):
    """Enforces authenticated ADMIN or OPERATOR role; returns error Response or None."""
    auth_user = get_authenticated_user(request)
    if not auth_user:
        return Response({'error': 'Unauthorized. Operator authentication required.'}, status=status.HTTP_401_UNAUTHORIZED), None
    if auth_user.get('role') not in ('ADMIN', 'OPERATOR'):
        return Response({'error': 'Access denied. Authorized operator privileges required.'}, status=status.HTTP_403_FORBIDDEN), None
    return None, auth_user


def serialize_evidence_item(ev: EmergencyEvidence):
    """Serializes an EmergencyEvidence record with protected API file/download URLs."""
    er = ev.emergency_request
    return {
        'id': ev.id,
        'emergency_request_id': er.id,
        'request_uid': er.request_uid or f"EMG-{er.id:04d}",
        'original_filename': ev.original_filename,
        'media_type': ev.media_type,
        'mime_type': ev.mime_type,
        'file_extension': ev.file_extension,
        'file_size_bytes': ev.file_size_bytes,
        'uploader_reference': ev.uploader_reference or 'Citizen Reporter',
        'uploaded_by_id': ev.uploaded_by_id,
        'uploaded_at': ev.uploaded_at.strftime('%Y-%m-%d %H:%M:%S'),
        'report_submitted_at': er.created_at.strftime('%Y-%m-%d %H:%M:%S'),
        'file_url': f'/api/evidence/{ev.id}/file/',
        'download_url': f'/api/evidence/{ev.id}/file/?download=1',
    }


def ensure_initial_seed_data():
    """
    Development-only seed helper gated strictly by settings.ENABLE_DEMO_SEED.
    Never automatically inserts demo organizations, vehicles, or hospitals unless explicitly enabled.
    """
    if not getattr(settings, 'ENABLE_DEMO_SEED', False):
        return

    demo_org_pwd = os.environ.get('DEMO_ORG_PASSWORD', '').strip()
    demo_driver_pin = getattr(settings, 'DEMO_DRIVER_PIN', '').strip()

    # 1. Seed Approved Organizations (hashed passwords only if DEMO_ORG_PASSWORD set)
    hosp_org, hosp_created = Organization.objects.get_or_create(
        email='sharda.hospital@gnoida.gov.in',
        defaults={
            'name': 'Sharda Multi-Speciality Hospital & Trauma Center',
            'org_type': 'HOSPITAL',
            'phone': '+91 120 232 9999',
            'address': 'Plot 32-34, Knowledge Park III',
            'city': 'Greater Noida',
            'registration_number': 'UP-HOSP-2024-0091',
            'contact_person': 'Dr. Arvind Sharma (CMO)',
            'password': '',
            'verification_status': 'APPROVED'
        }
    )
    if hosp_created and demo_org_pwd:
        hosp_org.set_password(demo_org_pwd)
        hosp_org.save()

    fire_org, fire_created = Organization.objects.get_or_create(
        email='fire.surajpur@up.gov.in',
        defaults={
            'name': 'Greater Noida Fire Services - Surajpur HQ',
            'org_type': 'FIRE_SERVICE',
            'phone': '+91 120 256 0101',
            'address': 'Industrial Area, Surajpur',
            'city': 'Greater Noida',
            'registration_number': 'UP-FS-2022-014',
            'contact_person': 'Chief Fire Officer R. P. Yadav',
            'password': '',
            'verification_status': 'APPROVED'
        }
    )
    if fire_created and demo_org_pwd:
        fire_org.set_password(demo_org_pwd)
        fire_org.save()

    pol_org, pol_created = Organization.objects.get_or_create(
        email='sho.knowledgepark@uppolice.gov.in',
        defaults={
            'name': 'Knowledge Park Police Division',
            'org_type': 'POLICE',
            'phone': '+91 120 232 0100',
            'address': 'Knowledge Park II Police Chowki',
            'city': 'Greater Noida',
            'registration_number': 'UP-POL-2021-088',
            'contact_person': 'Inspector Rajesh Singhal (SHO)',
            'password': '',
            'verification_status': 'APPROVED'
        }
    )
    if pol_created and demo_org_pwd:
        pol_org.set_password(demo_org_pwd)
        pol_org.save()

    # 2. Seed Initial Fleet with Sequential Unique IDs
    if EmergencyVehicle.objects.count() == 0:
        initial_fleet = [
            {'vehicle_id': 'AMB-0001', 'vehicle_type': 'AMBULANCE', 'plate_number': 'UP 16 AB 1001', 'organization': hosp_org, 'driver_name': 'Vikas Sharma', 'driver_phone': '+919876511001', 'current_lat': 28.4740, 'current_lon': 77.5030, 'status': 'AVAILABLE'},
            {'vehicle_id': 'AMB-0002', 'vehicle_type': 'AMBULANCE', 'plate_number': 'UP 16 AB 1002', 'organization': hosp_org, 'driver_name': 'Rohit Kumar', 'driver_phone': '+919876512345', 'current_lat': 28.4680, 'current_lon': 77.4990, 'status': 'AVAILABLE'},
            {'vehicle_id': 'AMB-0003', 'vehicle_type': 'AMBULANCE', 'plate_number': 'UP 16 AB 1003', 'organization': hosp_org, 'driver_name': 'Amit Verma', 'driver_phone': '+919876513003', 'current_lat': 28.4550, 'current_lon': 77.4900, 'status': 'AVAILABLE'},
            {'vehicle_id': 'FIRE-0001', 'vehicle_type': 'FIRE_TRUCK', 'plate_number': 'UP 16 FT 2001', 'organization': fire_org, 'driver_name': 'Suresh Singh', 'driver_phone': '+919876521001', 'current_lat': 28.4760, 'current_lon': 77.5080, 'status': 'AVAILABLE'},
            {'vehicle_id': 'FIRE-0002', 'vehicle_type': 'FIRE_TRUCK', 'plate_number': 'UP 16 FT 2002', 'organization': fire_org, 'driver_name': 'Rajesh Gupta', 'driver_phone': '+919876522002', 'current_lat': 28.4600, 'current_lon': 77.5010, 'status': 'AVAILABLE'},
            {'vehicle_id': 'POL-0001', 'vehicle_type': 'POLICE', 'plate_number': 'UP 16 PL 3001', 'organization': pol_org, 'driver_name': 'Officer Deepak', 'driver_phone': '+919876531001', 'current_lat': 28.4650, 'current_lon': 77.5050, 'status': 'AVAILABLE'}
        ]
        for v in initial_fleet:
            veh = EmergencyVehicle(**v)
            if demo_driver_pin:
                veh.set_driver_pin(demo_driver_pin)
            veh.save()
    else:
        EmergencyVehicle.objects.filter(vehicle_type='AMBULANCE', organization__isnull=True).update(organization=hosp_org)
        EmergencyVehicle.objects.filter(vehicle_type='FIRE_TRUCK', organization__isnull=True).update(organization=fire_org)
        EmergencyVehicle.objects.filter(vehicle_type='POLICE', organization__isnull=True).update(organization=pol_org)

    # 3. Seed Hospitals
    if Hospital.objects.count() == 0:
        initial_hospitals = [
            {'name': 'Sharda Hospital', 'organization': hosp_org, 'address': 'Plot 32-34, Knowledge Park III, Greater Noida', 'latitude': 28.4735, 'longitude': 77.4830, 'phone': '+91 120 232 9999', 'emergency_beds': 35, 'icu_beds': 12, 'has_trauma_center': True},
            {'name': 'Yatharth Super Speciality Hospital', 'organization': hosp_org, 'address': 'Plot 1, Sector Omega 1, Greater Noida', 'latitude': 28.4695, 'longitude': 77.5140, 'phone': '+91 120 400 3000', 'emergency_beds': 28, 'icu_beds': 8, 'has_trauma_center': True},
            {'name': 'Kailash Hospital & Neuro Institute', 'organization': hosp_org, 'address': 'Knowledge Park I, Greater Noida', 'latitude': 28.4720, 'longitude': 77.4960, 'phone': '+91 120 232 7000', 'emergency_beds': 22, 'icu_beds': 6, 'has_trauma_center': True},
            {'name': 'Government Institute of Medical Sciences (GIMS)', 'organization': hosp_org, 'address': 'Kasna Road, Greater Noida', 'latitude': 28.4410, 'longitude': 77.5280, 'phone': '+91 120 234 1738', 'emergency_beds': 40, 'icu_beds': 15, 'has_trauma_center': True}
        ]
        for h in initial_hospitals:
            Hospital.objects.create(**h)


class FrontendAppView(TemplateView):
    template_name = "index.html"


# ============================================================================
# 1. CITIZEN EMERGENCY REQUEST & AUTOMATIC VEHICLE ASSIGNMENT
# ============================================================================

class EmergencyRequestCreateView(APIView):
    """
    POST /api/emergency/request/
    Handles incident creation, severity & priority assessment, clustering,
    automatic vehicle assignment, two-leg route optimization (scene + hospital),
    and lifecycle notifications. Concurrency safe via DISPATCH_LOCK and atomic transaction.
    """
    def post(self, request):
        ensure_initial_seed_data()

        inc_type = request.data.get('emergency_type', 'MEDICAL').upper()
        # Normalization
        if inc_type in ['CRIME', 'SECURITY', 'POLICE']:
            target_vtype = 'POLICE'
            inc_type = 'CRIME'
        elif inc_type == 'FIRE':
            target_vtype = 'FIRE_TRUCK'
            inc_type = 'FIRE'
        elif inc_type == 'ACCIDENT':
            target_vtype = 'AMBULANCE'
            inc_type = 'ACCIDENT'
        else:
            target_vtype = 'AMBULANCE'
            inc_type = 'MEDICAL'

        # Coordinates validation (must be explicitly supplied)
        raw_lat = request.data.get('latitude')
        raw_lon = request.data.get('longitude')
        if raw_lat is None or raw_lon is None or str(raw_lat).strip() == '' or str(raw_lon).strip() == '':
            return Response({'error': 'Latitude and longitude coordinates are required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            req_lat = float(raw_lat)
            req_lon = float(raw_lon)
        except (ValueError, TypeError):
            return Response({'error': 'Invalid latitude or longitude coordinates format.'}, status=400)

        if not (-90.0 <= req_lat <= 90.0 and -180.0 <= req_lon <= 180.0):
            return Response({'error': 'Coordinates out of valid global bounds.'}, status=400)

        loc_name = str(request.data.get('location_name') or '').strip()
        if not loc_name:
            loc_name = f"Coordinates ({req_lat:.4f}, {req_lon:.4f})"
        description = request.data.get('description', '')
        patient_condition = request.data.get('patient_condition', '')

        raw_injured = request.data.get('injured_people_count', request.data.get('people_affected', 1))
        if raw_injured is None or str(raw_injured).strip() == '':
            return Response(
                {'error': 'Number of injured people must be a non-negative integer (0 or greater).'},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            people_affected = int(str(raw_injured).strip())
        except (ValueError, TypeError):
            return Response(
                {'error': 'Number of injured people must be a valid integer (0 or greater).'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if people_affected < 0 or people_affected > 999:
            return Response(
                {'error': 'Number of injured people must be between 0 and 999.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if 'contact_number' in request.data:
            try:
                contact = validate_and_normalize_indian_mobile(
                    request.data.get('contact_number'),
                    field_label="Contact mobile number"
                )
            except ValueError as ve:
                return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)
        else:
            auth_cit = get_authenticated_user(request)
            cit_user = CitizenUser.objects.filter(pk=auth_cit.get('user_id')).first() if (auth_cit and auth_cit.get('role') == 'CITIZEN') else None
            if cit_user and cit_user.phone:
                try:
                    contact = validate_and_normalize_indian_mobile(cit_user.phone, field_label="Contact mobile number")
                except ValueError:
                    return Response({'error': 'Valid +91 10-digit Indian contact mobile number is required.'}, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({'error': 'Contact mobile number is required (10 digits starting with 6, 7, 8, or 9).'}, status=status.HTTP_400_BAD_REQUEST)
        evidence_notes = request.data.get('evidence_notes', '')

        # Collect & pre-validate uploaded photos/videos before any DB or fleet mutation
        uploaded_files = request.FILES.getlist('evidence_files') or request.FILES.getlist('files')
        if uploaded_files:
            max_files = getattr(settings, 'EVIDENCE_MAX_FILES_PER_REQUEST', 10)
            if len(uploaded_files) > max_files:
                return Response({'error': f'Maximum {max_files} evidence files allowed per emergency request.'}, status=400)
            try:
                for f_obj in uploaded_files:
                    validate_evidence_file(f_obj)
            except ValueError as ve:
                return Response({'error': str(ve)}, status=400)

        if people_affected > 2 and len(uploaded_files) == 0:
            return Response({
                'error': 'For emergencies involving more than 2 injured people, uploading at least one photo or video is mandatory.'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Severity & Priority Assessment
        severity = assess_emergency_severity(
            emergency_type=inc_type,
            patient_condition=patient_condition,
            people_affected=people_affected,
            description=description
        )

        req_priority = request.data.get('priority')
        if req_priority and str(req_priority).upper() in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] and not patient_condition:
            final_priority = str(req_priority).upper()
        else:
            final_priority = severity['priority']

        try:
            hour = int(request.data.get('hour', timezone.now().hour))
        except (ValueError, TypeError):
            hour = timezone.now().hour
        weather = request.data.get('weather', 'Clear')

        # Project coordinates to nearest road network node
        try:
            incident_node = ox.distance.nearest_nodes(ROAD_GRAPH, req_lon, req_lat)
        except Exception as e:
            return Response({'error': f'Failed to map coordinates to road network: {str(e)}'}, status=400)

        # Rapid duplicate submission protection (15-second exact-incident window)
        dup_cutoff = timezone.now() - timedelta(seconds=15)
        recent_same = EmergencyRequest.objects.filter(
            incident_type=inc_type,
            contact_number=contact,
            people_affected=people_affected,
            patient_condition=patient_condition,
            location_name=loc_name,
            description=description,
            created_at__gte=dup_cutoff,
        ).exclude(
            status__in=EmergencyRequest.TERMINAL_STATUSES
        ).order_by('-created_at').first()
        if recent_same and (
            abs(recent_same.latitude - req_lat) <= 0.0001 and
            abs(recent_same.longitude - req_lon) <= 0.0001
        ):
            return Response({
                'error': f"Duplicate emergency submission detected. Active request {recent_same.request_uid or recent_same.id} is already registered.",
                'duplicate_detected': True,
                'existing_emergency_id': recent_same.id,
                'request_uid': recent_same.request_uid,
            }, status=status.HTTP_409_CONFLICT)

        # Optional authenticated citizen
        auth_user = get_authenticated_user(request)
        citizen_obj = None
        if auth_user and auth_user.get('role') == 'CITIZEN':
            try:
                citizen_obj = CitizenUser.objects.get(pk=auth_user.get('user_id'))
            except CitizenUser.DoesNotExist:
                pass

        # Concurrency-safe vehicle selection
        with DISPATCH_LOCK, transaction.atomic():
            active_busy_vehicle_ids = set(
                EmergencyRequest.objects.exclude(
                    status__in=EmergencyRequest.TERMINAL_STATUSES
                ).exclude(
                    assigned_vehicle__isnull=True
                ).values_list('assigned_vehicle_id', flat=True)
            )
            active_busy_vehicle_ids.update(
                VehicleAssignment.objects.filter(is_active=True).values_list('vehicle_id', flat=True)
            )

            available_vehicles = list(EmergencyVehicle.objects.select_for_update().filter(
                vehicle_type=target_vtype,
                status='AVAILABLE',
                organization__verification_status='APPROVED'
            ).exclude(id__in=active_busy_vehicle_ids))

            if not available_vehicles:
                available_vehicles = list(EmergencyVehicle.objects.select_for_update().filter(
                    vehicle_type=target_vtype,
                    status='AVAILABLE'
                ).exclude(id__in=active_busy_vehicle_ids))

            # Nearest hospital
            nearest_hospital = None
            hospitals = Hospital.objects.all()
            min_hosp_dist = float('inf')
            for h in hospitals:
                h_dist = ROUTER.haversine_distance(req_lat, req_lon, h.latitude, h.longitude)
                if h_dist < min_hosp_dist:
                    min_hosp_dist = h_dist
                    nearest_hospital = h

            if not available_vehicles:
                # Create emergency request in AWAITING_ASSIGNMENT status so operator can supervise and dispatch
                er = EmergencyRequest.objects.create(
                    citizen=citizen_obj,
                    incident_type=inc_type,
                    priority=final_priority,
                    auto_severity_score=severity['score'],
                    patient_condition=patient_condition,
                    people_affected=people_affected,
                    evidence_notes=evidence_notes,
                    location_name=loc_name,
                    latitude=req_lat,
                    longitude=req_lon,
                    description=description,
                    contact_number=contact,
                    status='AWAITING_ASSIGNMENT',
                    assigned_vehicle=None,
                    assigned_hospital=nearest_hospital,
                    destination_name=nearest_hospital.name if nearest_hospital else loc_name,
                    destination_lat=nearest_hospital.latitude if nearest_hospital else req_lat,
                    destination_lon=nearest_hospital.longitude if nearest_hospital else req_lon
                )
                find_or_create_incident_cluster(er)
                common_inc = find_or_create_common_incident(er)
                saved_evidence = save_evidence_files(er, uploaded_files, citizen_obj)
                record_status_transition(
                    er, 'AWAITING_ASSIGNMENT', 'System',
                    'All units currently deployed. Emergency queued for priority assignment.'
                )
                return Response({
                    'error': 'No available emergency vehicle is currently available. All units are dispatched. Please contact emergency services at 112.',
                    'emergency_id': er.id,
                    'request_uid': er.request_uid,
                    'emergency_hotline': '112',
                    'status': 'Awaiting Assignment',
                    'status_code': er.status,
                    'priority': er.priority,
                    'severity_score': er.auto_severity_score,
                    'severity_factors': severity['factors'],
                    'common_incident': {
                        'id': common_inc.id,
                        'common_incident_id': common_inc.common_incident_id,
                        'status': common_inc.status,
                        'report_count': common_inc.emergency_requests.count(),
                    } if common_inc else None,
                    'uploaded_evidence': [serialize_evidence_item(ev) for ev in saved_evidence],
                }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

            # Automatic Assignment: Rank actual registered vehicles by real route ETA (or distance if out of graph)
            best_vehicle = None
            min_eta = float('inf')
            best_vehicle_start_node = None

            for v in available_vehicles:
                v_leg = compute_two_leg_route(
                    ROUTER, ROAD_GRAPH,
                    v.current_lat, v.current_lon,
                    req_lat, req_lon,
                    hour=hour, weather=weather, priority=final_priority
                )['leg1']
                if v_leg.get('route_available') and v_leg.get('eta_minutes', 0) > 0:
                    rank_metric = v_leg['eta_minutes']
                else:
                    rank_metric = haversine_distance_meters(v.current_lat, v.current_lon, req_lat, req_lon) / 1000.0 + 10000.0

                if rank_metric < min_eta:
                    min_eta = rank_metric
                    best_vehicle = v
                    try:
                        best_vehicle_start_node = ox.distance.nearest_nodes(ROAD_GRAPH, v.current_lon, v.current_lat)
                    except Exception:
                        best_vehicle_start_node = None

            # Mark vehicle BUSY immediately
            best_vehicle.status = 'BUSY'
            best_vehicle.save()

            # Compute Two-Leg Routes (Leg 1: Vehicle -> Incident; Leg 2: Incident -> Hospital)
            two_leg = compute_two_leg_route(
                ROUTER, ROAD_GRAPH,
                best_vehicle.current_lat, best_vehicle.current_lon,
                req_lat, req_lon,
                nearest_hospital.latitude if nearest_hospital else None,
                nearest_hospital.longitude if nearest_hospital else None,
                hour=hour, weather=weather, priority=final_priority
            )
            best_route = two_leg['leg1']
            hosp_route = two_leg['leg2'] or {}

            # Also generate alternative routes when local OSM routing is available
            alt_routes = []
            if best_route.get('route_available') and best_vehicle_start_node and incident_node:
                alt_routes = ROUTER.get_alternative_routes(
                    best_vehicle_start_node, incident_node, k=2, hour=hour, weather=weather, priority=final_priority
                )

            er = EmergencyRequest.objects.create(
                citizen=citizen_obj,
                incident_type=inc_type,
                priority=final_priority,
                auto_severity_score=severity['score'],
                patient_condition=patient_condition,
                people_affected=people_affected,
                evidence_notes=evidence_notes,
                location_name=loc_name,
                latitude=req_lat,
                longitude=req_lon,
                description=description,
                contact_number=contact,
                status='DISPATCHED',
                assigned_vehicle=best_vehicle,
                assigned_hospital=nearest_hospital,
                destination_name=nearest_hospital.name if nearest_hospital else loc_name,
                destination_lat=nearest_hospital.latitude if nearest_hospital else req_lat,
                destination_lon=nearest_hospital.longitude if nearest_hospital else req_lon,
                selected_route_name=best_route['name'],
                selected_route_distance_km=best_route['distance_km'] or 0.0,
                selected_route_eta_min=best_route['eta_minutes'] or 0.0,
                selected_route_traffic=best_route.get('traffic_condition', 'Unavailable'),
                selected_route_coords=best_route['coordinates'],
                hospital_route_distance_km=hosp_route.get('distance_km') or 0.0,
                hospital_route_eta_min=hosp_route.get('eta_minutes') or 0.0,
                hospital_route_coords=hosp_route.get('coordinates', []),
                candidate_routes_data=alt_routes or [best_route],
                current_node_index=0
            )

            # Record Vehicle Assignment and Status History
            VehicleAssignment.objects.create(
                emergency=er,
                vehicle=best_vehicle,
                assigned_by='AUTO_DISPATCH',
                notes=(
                    f"Auto-assigned lowest ETA {best_route['eta_minutes']} min corridor"
                    if best_route.get('route_available')
                    else "Auto-assigned nearest unit by geodesic distance (road-network routing unavailable)"
                )
            )
            StatusHistory.objects.create(
                emergency=er,
                from_status='SUBMITTED',
                to_status='DISPATCHED',
                changed_by='System',
                comments=f"Emergency call registered. Unit {best_vehicle.vehicle_id} dispatched automatically."
            )

            # In-app notifications
            create_emergency_notification(
                er,
                'EMERGENCY_CREATED',
                'Emergency Request Registered',
                f'{er.get_incident_type_display()} call registered for {er.location_name}.'
            )

            # Cluster detection for multiple requests in proximity
            cluster = find_or_create_incident_cluster(er)
            common_inc = find_or_create_common_incident(er)
            saved_evidence = save_evidence_files(er, uploaded_files, citizen_obj)

            assign_msg = (
                f"{best_vehicle.get_vehicle_type_display()} {best_vehicle.vehicle_id} dispatched. Estimated arrival: {best_route['eta_minutes']} min."
                if best_route.get('route_available')
                else f"{best_vehicle.get_vehicle_type_display()} {best_vehicle.vehicle_id} dispatched. Road-network route/ETA unavailable outside local OSM road graph."
            )
            create_emergency_notification(
                er,
                'VEHICLE_ASSIGNED',
                f'Unit Assigned: {best_vehicle.vehicle_id}',
                assign_msg
            )

        leg1_ok = bool(best_route.get('route_available', False))
        leg2_ok = bool(hosp_route.get('route_available', False)) if hosp_route else False
        return Response({
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'status': 'Dispatched',
            'status_code': er.status,
            'incident_type': er.get_incident_type_display(),
            'priority': er.priority,
            'severity_score': er.auto_severity_score,
            'severity_factors': severity['factors'],
            'patient_condition': er.patient_condition,
            'people_affected': er.people_affected,
            'location_name': er.location_name,
            'assigned_vehicle': {
                'id': best_vehicle.vehicle_id,
                'plate_number': best_vehicle.plate_number,
                'type': best_vehicle.get_vehicle_type_display(),
                'driver_name': best_vehicle.driver_name,
                'driver_phone': best_vehicle.driver_phone,
                'organization': best_vehicle.organization.name if best_vehicle.organization else 'Emergency Services',
                'distance_km': best_route['distance_km'] if leg1_ok else None,
                'eta_minutes': best_route['eta_minutes'] if leg1_ok else None,
                'coords': [best_vehicle.current_lat, best_vehicle.current_lon]
            },
            'assigned_hospital': {
                'id': nearest_hospital.id,
                'name': nearest_hospital.name,
                'address': nearest_hospital.address,
                'phone': nearest_hospital.phone,
                'emergency_beds': nearest_hospital.emergency_beds,
                'icu_beds': nearest_hospital.icu_beds,
                'has_trauma_center': nearest_hospital.has_trauma_center
            } if nearest_hospital else None,
            'selected_route': {
                'distance_km': best_route['distance_km'] if leg1_ok else None,
                'eta_minutes': best_route['eta_minutes'] if leg1_ok else None,
                'coordinates': best_route['coordinates'] if leg1_ok else [],
                'route_available': leg1_ok,
                'route_source': best_route.get('route_source', 'UNAVAILABLE'),
                'route_error': best_route.get('route_error', ''),
                'traffic_condition': best_route.get('traffic_condition', 'Unavailable'),
            },
            'hospital_route': {
                'distance_km': hosp_route.get('distance_km') if leg2_ok else None,
                'eta_minutes': hosp_route.get('eta_minutes') if leg2_ok else None,
                'coordinates': hosp_route.get('coordinates', []) if leg2_ok else [],
                'route_available': leg2_ok,
                'route_error': hosp_route.get('route_error', ''),
            } if hosp_route else None,
            'traffic_status': TRAFFIC_PROVIDER.get_provider_status(),
            'incident_cluster': {
                'cluster_code': cluster.cluster_code,
                'total_affected_estimated': cluster.total_affected_estimated,
                'aggregate_severity': cluster.aggregate_severity
            } if cluster else None,
            'common_incident': {
                'id': common_inc.id,
                'common_incident_id': common_inc.common_incident_id,
                'status': common_inc.status,
                'report_count': common_inc.emergency_requests.count(),
                'grouping_reason': common_inc.grouping_reason,
            } if common_inc else None,
            'uploaded_evidence': [serialize_evidence_item(ev) for ev in saved_evidence],
            'route_explanation': (
                best_route.get('route_error')
                if not best_route.get('route_available', True)
                else 'Route calculated on OpenStreetMap road network (live traffic unavailable; using road speed limits).'
            )
        }, status=status.HTTP_201_CREATED)


class EmergencyEvidenceUploadView(APIView):
    """
    POST /api/emergency/<int:pk>/evidence/
    Uploads additional photo/video evidence to an existing EmergencyRequest.
    Authorized for the owning citizen or an operator/admin.
    """
    def post(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Authentication required to upload evidence.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        role = auth_user.get('role')
        citizen_obj = None
        if role in ('ADMIN', 'OPERATOR'):
            pass
        elif role == 'CITIZEN':
            if er.citizen_id != auth_user.get('user_id'):
                return Response({'error': 'Access denied. You can only upload evidence to your own emergency report.'}, status=403)
            citizen_obj = CitizenUser.objects.filter(pk=auth_user.get('user_id')).first()
        else:
            return Response({'error': 'Access denied.'}, status=403)

        files = request.FILES.getlist('evidence_files') or request.FILES.getlist('files') or request.FILES.getlist('file')
        if not files:
            return Response({'error': 'No media files provided.'}, status=400)

        try:
            created = save_evidence_files(er, files, citizen_obj or er.citizen)
        except ValueError as ve:
            return Response({'error': str(ve)}, status=400)

        return Response({
            'message': f'{len(created)} evidence file(s) uploaded successfully.',
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'uploaded_evidence': [serialize_evidence_item(ev) for ev in created],
        }, status=status.HTTP_201_CREATED)


class EmergencyEvidenceFileView(APIView):
    """
    GET /api/evidence/<int:pk>/file/
    Secure authenticated media delivery endpoint.
    Enforces strict authorization: operators/admins, the uploading citizen, or assigned responder/org only.
    """
    def get(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Authentication required to access evidence.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            ev = EmergencyEvidence.objects.select_related('emergency_request', 'emergency_request__assigned_vehicle').get(pk=pk)
        except EmergencyEvidence.DoesNotExist:
            return Response({'error': 'Evidence file not found.'}, status=404)

        role = auth_user.get('role')
        er = ev.emergency_request
        is_authorized = False

        if role in ('ADMIN', 'OPERATOR'):
            is_authorized = True
        elif role == 'CITIZEN':
            is_authorized = (er.citizen_id is not None and er.citizen_id == auth_user.get('user_id'))
        elif role == 'ORGANIZATION':
            is_authorized = (er.assigned_vehicle is not None and er.assigned_vehicle.organization_id == auth_user.get('org_id'))
        elif role == 'DRIVER':
            is_authorized = (er.assigned_vehicle_id is not None and er.assigned_vehicle_id == auth_user.get('vehicle_pk'))

        if not is_authorized:
            return Response({'error': 'Access denied. You are not authorized to view this private evidence.'}, status=status.HTTP_403_FORBIDDEN)

        if not ev.file or not ev.file.storage.exists(ev.file.name):
            return Response({'error': 'Evidence file missing from storage.'}, status=404)

        is_download = request.query_params.get('download', '').lower() in ('1', 'true', 'yes')
        try:
            file_handle = ev.file.open('rb')
        except OSError:
            return Response({'error': 'Unable to read evidence file from storage.'}, status=500)

        response = FileResponse(
            file_handle,
            content_type=ev.mime_type or 'application/octet-stream',
            as_attachment=is_download,
            filename=ev.original_filename
        )
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


class EmergencyStatusView(APIView):
    """
    GET /api/emergency/<id>/status/
    Returns real vehicle position from PostgreSQL and stored road-graph route if available.
    """
    def get(self, request, pk):
        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found'}, status=404)

        coords = er.selected_route_coords or []
        route_available = len(coords) >= 2
        v = er.assigned_vehicle

        current_pos = [v.current_lat, v.current_lon] if (v and v.current_lat is not None and v.current_lon is not None) else None
        if route_available and v and v.current_lat is not None and v.current_lon is not None:
            rem_dist_m = haversine_distance_meters(v.current_lat, v.current_lon, er.latitude, er.longitude)
            rem_dist = round(rem_dist_m / 1000.0, 2)
            eff_speed = v.current_speed_kmh if (v.current_speed_kmh and v.current_speed_kmh >= 5.0) else None
            rem_eta = round((rem_dist / (eff_speed or 35.0)) * 60.0, 1) if rem_dist > 0 else 0.0
        elif route_available:
            rem_dist = er.selected_route_distance_km
            rem_eta = er.selected_route_eta_min
        else:
            rem_dist = None
            rem_eta = None

        return Response({
            'emergency_id': er.id,
            'status': er.get_status_display(),
            'status_code': er.status,
            'current_position': current_pos,
            'route_available': route_available,
            'remaining_distance_km': rem_dist,
            'remaining_eta_min': rem_eta,
            'current_speed_kmh': v.current_speed_kmh if v else None,
            'live_gps_active': bool(v and v.location_updated_at is not None),
            'vehicle': {
                'id': v.vehicle_id,
                'type': v.get_vehicle_type_display(),
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone
            } if v else None,
            'destination_name': er.location_name,
            'destination_coords': [er.latitude, er.longitude],
            'route_coordinates': coords if route_available else []
        })


class SimulationStepView(APIView):
    """
    POST /api/emergency/<id>/step/
    Simulated vehicle movement has been removed. Vehicle coordinates are updated
    exclusively from authenticated driver GPS telemetry via POST /api/vehicles/<vehicle_id>/location/.
    """
    def post(self, request, pk):
        return Response({
            'error': 'Simulated vehicle movement has been disabled. Live tracking reads actual driver GPS updates from PostgreSQL.',
            'live_gps_endpoint': '/api/vehicles/<vehicle_id>/location/'
        }, status=status.HTTP_410_GONE)


# ============================================================================
# 2. REAL-TIME TRACKING & DYNAMIC ROUTE RECALCULATION
# ============================================================================

class EmergencyTrackingView(APIView):
    """
    GET /api/emergencies/<int:pk>/tracking/
    Clean, standardized endpoint for citizen and organization live tracking.
    """
    def get(self, request, pk):
        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        v = er.assigned_vehicle
        coords = er.selected_route_coords or []
        route_available = len(coords) >= 2
        idx = min(er.current_node_index, len(coords) - 1) if coords else 0
        total_nodes = len(coords)

        if v and v.current_lat is not None and v.current_lon is not None:
            current_lat = v.current_lat
            current_lon = v.current_lon
            current_speed = v.current_speed_kmh
            live_gps_active = v.location_updated_at is not None
            gps_accuracy_m = v.location_accuracy_m
            gps_updated_at = v.location_updated_at.isoformat() if v.location_updated_at else None
        else:
            current_lat = None
            current_lon = None
            current_speed = None
            live_gps_active = False
            gps_accuracy_m = None
            gps_updated_at = None

        if route_available and v and current_lat is not None and current_lon is not None:
            rem_dist_m = haversine_distance_meters(current_lat, current_lon, er.latitude, er.longitude)
            rem_dist = round(rem_dist_m / 1000.0, 2)
            eff_speed = current_speed if current_speed and current_speed >= 5.0 else 35.0
            rem_eta = round((rem_dist / eff_speed) * 60.0, 1) if rem_dist > 0 else 0.0
            if er.selected_route_distance_km and er.selected_route_distance_km > 0:
                progress_pct = round(max(0.0, min(100.0, (1.0 - (rem_dist / er.selected_route_distance_km)) * 100.0)), 1)
            else:
                progress_pct = 0.0
        elif route_available:
            rem_dist = er.selected_route_distance_km
            rem_eta = er.selected_route_eta_min
            progress_pct = 0.0
        else:
            rem_dist = None
            rem_eta = None
            progress_pct = 0.0

        notifications = list(er.notifications.order_by('-created_at')[:6].values(
            'id', 'notification_type', 'title', 'message', 'created_at', 'is_read'
        ))

        cluster_info = None
        if er.incident_cluster:
            c = er.incident_cluster
            cluster_info = {
                'cluster_code': c.cluster_code,
                'total_affected_estimated': c.total_affected_estimated,
                'aggregate_severity': c.aggregate_severity,
                'is_verified': c.is_verified_by_operator
            }

        hosp_info = None
        if er.assigned_hospital:
            h = er.assigned_hospital
            hosp_info = {
                'id': h.id,
                'name': h.name,
                'address': h.address,
                'phone': h.phone,
                'latitude': h.latitude,
                'longitude': h.longitude,
                'emergency_beds': h.emergency_beds,
                'icu_beds': h.icu_beds,
                'has_trauma_center': h.has_trauma_center
            }

        history_items = list(er.status_history.order_by('timestamp').values(
            'from_status', 'to_status', 'changed_by', 'comments', 'timestamp'
        ))

        auth_user = get_authenticated_user(request)
        can_view_private = False
        if auth_user:
            r_role = auth_user.get('role')
            if r_role in ('ADMIN', 'OPERATOR'):
                can_view_private = True
            elif r_role == 'CITIZEN' and er.citizen_id and er.citizen_id == auth_user.get('user_id'):
                can_view_private = True
            elif r_role == 'ORGANIZATION' and er.assigned_vehicle and er.assigned_vehicle.organization_id == auth_user.get('org_id'):
                can_view_private = True
            elif r_role == 'DRIVER' and er.assigned_vehicle_id and er.assigned_vehicle_id == auth_user.get('vehicle_pk'):
                can_view_private = True

        evidence_data = [serialize_evidence_item(ev) for ev in er.evidence_items.all()] if can_view_private else []

        return Response({
            'emergency_id': er.id,
            'request_uid': er.request_uid or f"EMG-{er.id:04d}",
            'status': er.get_status_display(),
            'status_code': er.status,
            'incident_type': er.get_incident_type_display(),
            'priority': er.priority,
            'auto_severity_score': er.auto_severity_score,
            'priority_override': er.priority_override,
            'priority_override_reason': er.priority_override_reason,
            'patient_condition': er.patient_condition,
            'people_affected': er.people_affected,
            'contact_number': er.contact_number if can_view_private else 'Restricted',
            'description': er.description,
            'evidence_notes': er.evidence_notes,
            'evidence_count': er.evidence_items.count() if can_view_private else 0,
            'evidence_items': evidence_data,
            'assigned_vehicle': {
                'id': v.vehicle_id,
                'type': v.get_vehicle_type_display(),
                'plate_number': v.plate_number,
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone,
                'organization': v.organization.name if v.organization else 'Emergency Services',
                'latitude': current_lat,
                'longitude': current_lon,
                'current_speed_kmh': current_speed,
                'live_gps_active': live_gps_active,
                'location_accuracy_m': gps_accuracy_m,
                'location_updated_at': gps_updated_at,
            } if v else None,
            'assigned_hospital': hosp_info,
            'destination': {
                'name': er.location_name,
                'latitude': er.latitude,
                'longitude': er.longitude
            },
            'route': {
                'name': er.selected_route_name,
                'total_distance_km': er.selected_route_distance_km if route_available else None,
                'total_eta_min': er.selected_route_eta_min if route_available else None,
                'current_node_index': idx,
                'total_nodes': total_nodes,
                'progress_percentage': progress_pct,
                'coordinates': coords if route_available else [],
                'route_available': route_available,
                'traffic_condition': er.selected_route_traffic or 'Unavailable',
            },
            'hospital_route': {
                'total_distance_km': er.hospital_route_distance_km if len(er.hospital_route_coords or []) >= 2 else None,
                'total_eta_min': er.hospital_route_eta_min if len(er.hospital_route_coords or []) >= 2 else None,
                'coordinates': er.hospital_route_coords or [],
                'route_available': len(er.hospital_route_coords or []) >= 2,
            } if er.hospital_route_coords else None,
            'incident_cluster': cluster_info,
            'status_history': history_items,
            'remaining_distance_km': rem_dist,
            'remaining_eta_min': rem_eta,
            'notifications': notifications,
            'live_gps_active': live_gps_active,
            'tracking_disclaimer': (
                (
                    'Live driver GPS telemetry active.'
                    if live_gps_active else
                    'Awaiting live GPS broadcast from assigned driver device; showing last registered vehicle position.'
                ) + (
                    '' if route_available else
                    ' Road-network route/ETA unavailable (outside loaded OpenStreetMap coverage).'
                )
            )
        })


class VehicleLocationUpdateView(APIView):
    """
    POST /api/vehicles/<str:vehicle_id>/location/
    Protected real-time vehicle GPS telemetry endpoint.
    Requires authentication; drivers can only update their own assigned vehicle.
    """
    def post(self, request, vehicle_id):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Driver or authority authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            v = EmergencyVehicle.objects.get(vehicle_id=vehicle_id)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': f"Vehicle '{vehicle_id}' not found."}, status=404)

        role = auth_user.get('role')
        if role == 'DRIVER':
            token_vid = auth_user.get('vehicle_id')
            token_vpk = auth_user.get('vehicle_pk')
            if not token_vid or token_vid != v.vehicle_id or (token_vpk is not None and token_vpk != v.id):
                return Response({'error': 'Access denied. Drivers can only update their own assigned vehicle GPS.'}, status=status.HTTP_403_FORBIDDEN)
        elif role == 'ORGANIZATION':
            if auth_user.get('org_id') != v.organization_id:
                return Response({'error': 'Unauthorized to update another organization fleet.'}, status=status.HTTP_403_FORBIDDEN)
        elif role in ('ADMIN', 'OPERATOR'):
            pass
        else:
            return Response({'error': 'Access denied. Citizens cannot update vehicle GPS telemetry.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            lat = float(request.data.get('latitude'))
            lon = float(request.data.get('longitude'))
        except (TypeError, ValueError):
            return Response({'error': 'Invalid latitude or longitude coordinates.'}, status=400)

        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return Response({'error': 'Coordinates out of valid WGS84 bounds.'}, status=400)

        accuracy_m = None
        if request.data.get('accuracy_m') is not None or request.data.get('accuracy') is not None:
            try:
                accuracy_m = float(request.data.get('accuracy_m', request.data.get('accuracy')))
                if accuracy_m < 0:
                    return Response({'error': 'GPS accuracy cannot be negative.'}, status=400)
            except (TypeError, ValueError):
                return Response({'error': 'Invalid GPS accuracy format.'}, status=400)

        now = timezone.now()
        raw_speed = request.data.get('speed_kmh')
        if raw_speed is not None and str(raw_speed).strip() != '':
            try:
                speed_kmh = max(0.0, round(float(raw_speed), 1))
            except (TypeError, ValueError):
                return Response({'error': 'Invalid speed_kmh value.'}, status=400)
        elif v.location_updated_at is not None:
            dt_hours = max(1e-6, (now - v.location_updated_at).total_seconds() / 3600.0)
            dist_km = haversine_distance_meters(v.current_lat, v.current_lon, lat, lon) / 1000.0
            speed_kmh = round(min(180.0, dist_km / dt_hours), 1)
        else:
            speed_kmh = 0.0

        driver_label = auth_user.get('driver_name') or auth_user.get('name') or auth_user.get('email') or role

        v.current_lat = lat
        v.current_lon = lon
        v.location_accuracy_m = accuracy_m
        v.location_updated_at = now
        v.current_speed_kmh = speed_kmh
        v.save()

        VehicleLocationLog.objects.create(
            vehicle=v,
            latitude=lat,
            longitude=lon,
            accuracy_m=accuracy_m,
            speed_kmh=speed_kmh,
            recorded_by_driver=str(driver_label)[:80],
            timestamp=now
        )

        poor_accuracy = (accuracy_m is not None and accuracy_m > 100.0)
        return Response({
            'message': 'Vehicle GPS location updated successfully.',
            'vehicle_id': v.vehicle_id,
            'current_coordinates': [lat, lon],
            'accuracy_m': accuracy_m,
            'poor_accuracy_warning': poor_accuracy,
            'current_speed_kmh': speed_kmh,
            'updated_at': now.isoformat(),
        })


class CitizenLocationUpdateView(APIView):
    """
    POST /api/citizen/location/
    Updates live GPS coordinates captured via browser watchPosition().
    """
    def post(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user or auth_user.get('role') != 'CITIZEN':
            return Response({'error': 'Unauthorized. Citizen authentication required.'}, status=401)

        try:
            citizen = CitizenUser.objects.get(pk=auth_user.get('user_id'))
        except CitizenUser.DoesNotExist:
            return Response({'error': 'Citizen account not found.'}, status=404)

        try:
            lat = float(request.data.get('latitude'))
            lon = float(request.data.get('longitude'))
        except (TypeError, ValueError):
            return Response({'error': 'Invalid latitude or longitude coordinates.'}, status=400)

        accuracy = float(request.data.get('accuracy', 10.0))

        citizen.latest_latitude = lat
        citizen.latest_longitude = lon
        citizen.location_accuracy_m = accuracy
        citizen.location_updated_at = timezone.now()
        citizen.save()

        return Response({
            'message': 'Citizen live location updated.',
            'coordinates': [lat, lon],
            'accuracy_m': accuracy
        })


class EmergencyRouteRecalculateView(APIView):
    """
    POST /api/emergency/<int:pk>/recalculate-route/
    Dynamically recalculates route from current vehicle position to destination
    using the real OpenStreetMap A* graph or configured OSRM service; never fabricates straight lines.
    """
    def post(self, request, pk):
        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency not found.'}, status=404)

        v = er.assigned_vehicle
        if not v:
            return Response({'error': 'No vehicle assigned to recalculate route for.'}, status=400)

        hour = int(request.data.get('hour', timezone.now().hour))
        weather = request.data.get('weather', 'Clear')

        new_r = _compute_single_leg_osm(
            ROUTER, ROAD_GRAPH,
            v.current_lat, v.current_lon,
            er.latitude, er.longitude,
            hour=hour, weather=weather, priority=er.priority
        )

        if not new_r.get('route_available'):
            return Response({
                'emergency_id': er.id,
                'is_rerouted': False,
                'route_available': False,
                'message': new_r.get('route_error') or 'Road-network route unavailable outside local OSM coverage.',
                'time_difference_min': 0.0,
                'current_eta_min': er.selected_route_eta_min if len(er.selected_route_coords or []) >= 2 else None,
                'selected_route': {
                    'name': 'Routing Unavailable',
                    'distance_km': None,
                    'eta_minutes': None,
                    'traffic_condition': 'Unavailable',
                    'coordinates': [],
                    'route_available': False,
                }
            })

        old_eta = er.selected_route_eta_min if len(er.selected_route_coords or []) >= 2 else None
        new_eta = float(new_r.get('eta_minutes') or 0.0)
        time_diff = round((old_eta - new_eta), 1) if old_eta is not None else 0.0
        is_rerouted = (old_eta is None) or (new_eta < old_eta) or (len(er.selected_route_coords or []) < 2)

        if is_rerouted:
            er.selected_route_name = new_r.get('name', 'Recalculated Route')
            er.selected_route_distance_km = new_r.get('distance_km', 0.0)
            er.selected_route_eta_min = new_eta
            er.selected_route_traffic = new_r.get('traffic_condition', 'Unavailable')
            er.selected_route_coords = new_r.get('coordinates', [])
            er.current_node_index = 0
            er.save()

            create_emergency_notification(
                er,
                'ETA_UPDATED',
                'Route Recalculated',
                f"Corridor updated ({er.selected_route_name}). New ETA: {er.selected_route_eta_min} min."
            )

        return Response({
            'emergency_id': er.id,
            'is_rerouted': is_rerouted,
            'route_available': True,
            'message': 'Corridor recalculated on OpenStreetMap road network.' if is_rerouted else 'Current corridor remains optimal.',
            'time_difference_min': max(0.0, time_diff),
            'current_eta_min': er.selected_route_eta_min,
            'selected_route': {
                'name': er.selected_route_name,
                'distance_km': er.selected_route_distance_km,
                'eta_minutes': er.selected_route_eta_min,
                'traffic_condition': er.selected_route_traffic,
                'coordinates': er.selected_route_coords,
                'route_available': True,
            }
        })


class EmergencyNotificationsListView(APIView):
    """
    GET /api/emergency/<int:pk>/notifications/
    Returns in-app status notification timeline for an emergency call.
    """
    def get(self, request, pk):
        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency not found.'}, status=404)

        notifications = list(er.notifications.order_by('-created_at').values(
            'id', 'notification_type', 'title', 'message', 'created_at', 'is_read'
        ))
        return Response(notifications)


# ============================================================================
# 3. CITIZEN AUTHENTICATION, PROFILE & OTP VERIFICATION
# ============================================================================

class CitizenRegisterView(APIView):
    """
    POST /api/auth/register-citizen/
    Registers a citizen account with hashed password.
    """
    def post(self, request):
        full_name = request.data.get('full_name', '').strip()
        email = request.data.get('email', '').strip().lower()
        phone = request.data.get('phone', '').strip()
        password = request.data.get('password', '').strip()

        if not full_name or not email or not phone or not password:
            return Response({'error': 'All fields are required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            normalized_phone = validate_and_normalize_indian_mobile(phone, field_label="Mobile number")
        except ValueError as ve:
            return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)

        if CitizenUser.objects.filter(email=email).exists():
            return Response({'error': 'An account with this email already exists.'}, status=status.HTTP_400_BAD_REQUEST)

        citizen = CitizenUser(
            full_name=full_name,
            email=email,
            phone=normalized_phone
        )
        citizen.set_password(password)
        citizen.save()

        token = generate_auth_token({
            'role': 'CITIZEN',
            'user_id': citizen.id,
            'name': citizen.full_name,
            'email': citizen.email
        })
        if hasattr(request, 'session'):
            request.session['auth_token'] = token

        return Response({
            'message': 'Citizen account registered successfully.',
            'token': token,
            'role': 'CITIZEN',
            'user': {
                'id': citizen.id,
                'full_name': citizen.full_name,
                'email': citizen.email,
                'phone': citizen.phone
            }
        }, status=status.HTTP_201_CREATED)


class CitizenLoginView(APIView):
    """
    POST /api/auth/login-citizen/
    Authenticates citizen using secure password verification.
    """
    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        password = request.data.get('password', '').strip()

        try:
            citizen = CitizenUser.objects.get(email=email)
        except CitizenUser.DoesNotExist:
            return Response({'error': 'Invalid credentials. No citizen account found with this email.'}, status=status.HTTP_401_UNAUTHORIZED)

        if not citizen.check_password(password):
            return Response({'error': 'Invalid credentials. Password does not match.'}, status=status.HTTP_401_UNAUTHORIZED)

        token = generate_auth_token({
            'role': 'CITIZEN',
            'user_id': citizen.id,
            'name': citizen.full_name,
            'email': citizen.email
        })
        if hasattr(request, 'session'):
            request.session['auth_token'] = token

        return Response({
            'message': 'Login successful.',
            'token': token,
            'role': 'CITIZEN',
            'user': {
                'id': citizen.id,
                'full_name': citizen.full_name,
                'email': citizen.email,
                'phone': citizen.phone
            }
        })


class CitizenProfileView(APIView):
    """
    GET / PUT / PATCH /api/citizen/profile/
    Protected endpoint: Returns or updates authenticated citizen details and recent emergencies.
    """
    def get(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user or auth_user.get('role') != 'CITIZEN':
            return Response({'error': 'Unauthorized. Please login as a citizen to view your profile.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            citizen = CitizenUser.objects.get(pk=auth_user.get('user_id'))
        except CitizenUser.DoesNotExist:
            return Response({'error': 'Citizen account not found.'}, status=status.HTTP_404_NOT_FOUND)

        recent_requests = EmergencyRequest.objects.filter(citizen=citizen).order_by('-created_at')[:5]
        requests_data = []
        for r in recent_requests:
            route_ok = len(r.selected_route_coords or []) >= 2
            requests_data.append({
                'id': r.id,
                'incident_type': r.get_incident_type_display(),
                'location_name': r.location_name,
                'status': r.get_status_display(),
                'vehicle_id': r.assigned_vehicle.vehicle_id if r.assigned_vehicle else 'N/A',
                'route_available': route_ok,
                'eta_minutes': r.selected_route_eta_min if route_ok else None,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M')
            })

        return Response({
            'citizen': {
                'id': citizen.id,
                'full_name': citizen.full_name,
                'email': citizen.email,
                'phone': citizen.phone,
                'is_email_verified': citizen.is_email_verified,
                'is_phone_verified': citizen.is_phone_verified,
                'registered_at': citizen.created_at.strftime('%Y-%m-%d')
            },
            'recent_emergencies': requests_data
        })

    def put(self, request):
        return self._update_profile(request)

    def patch(self, request):
        return self._update_profile(request)

    def _update_profile(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user or auth_user.get('role') != 'CITIZEN':
            return Response({'error': 'Unauthorized. Please login as a citizen to update your profile.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            citizen = CitizenUser.objects.get(pk=auth_user.get('user_id'))
        except CitizenUser.DoesNotExist:
            return Response({'error': 'Citizen account not found.'}, status=status.HTTP_404_NOT_FOUND)

        if 'full_name' in request.data:
            new_name = str(request.data.get('full_name') or '').strip()
            if not new_name:
                return Response({'error': 'Full name cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)
            citizen.full_name = new_name[:120]

        if 'phone' in request.data:
            try:
                citizen.phone = validate_and_normalize_indian_mobile(
                    request.data.get('phone'),
                    field_label="Mobile number"
                )
            except ValueError as ve:
                return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)

        citizen.save()
        return Response({
            'message': 'Citizen profile updated successfully.',
            'citizen': {
                'id': citizen.id,
                'full_name': citizen.full_name,
                'email': citizen.email,
                'phone': citizen.phone,
                'registered_at': citizen.created_at.strftime('%Y-%m-%d')
            }
        })


class CitizenSendOtpView(APIView):
    """
    POST /api/auth/send-verification-otp/
    Generates 6-digit OTP for email/mobile verification.
    """
    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        phone = request.data.get('phone', '').strip()

        citizen = None
        if email:
            citizen = CitizenUser.objects.filter(email=email).first()
        elif phone:
            citizen = CitizenUser.objects.filter(phone=phone).first()
        else:
            auth_user = get_authenticated_user(request)
            if auth_user and auth_user.get('role') == 'CITIZEN':
                citizen = CitizenUser.objects.filter(pk=auth_user.get('user_id')).first()

        if not citizen:
            return Response({'error': 'No citizen account found with this email/phone.'}, status=404)

        otp = f"{random.randint(100000, 999999)}"
        citizen.verification_otp = otp
        citizen.otp_created_at = timezone.now()
        citizen.save()

        return Response({
            'message': 'Verification OTP generated successfully.',
            'otp': otp,
            'expires_in_minutes': 10,
            'note': 'In production, OTP is dispatched via SMS/Email gateway. Displayed here for prototype verification.'
        })


class CitizenVerifyOtpView(APIView):
    """
    POST /api/auth/verify-otp/
    Validates OTP and updates verification status.
    """
    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        phone = request.data.get('phone', '').strip()
        otp = request.data.get('otp', '').strip()
        otp_type = request.data.get('type', 'PHONE').upper()

        citizen = None
        if email:
            citizen = CitizenUser.objects.filter(email=email).first()
        elif phone:
            citizen = CitizenUser.objects.filter(phone=phone).first()
        else:
            auth_user = get_authenticated_user(request)
            if auth_user and auth_user.get('role') == 'CITIZEN':
                citizen = CitizenUser.objects.filter(pk=auth_user.get('user_id')).first()

        if not citizen:
            return Response({'error': 'Citizen account not found.'}, status=404)

        if not citizen.verification_otp or citizen.verification_otp != otp:
            return Response({'error': 'Invalid verification OTP.'}, status=400)

        if citizen.otp_created_at and (timezone.now() - citizen.otp_created_at).total_seconds() > 600:
            return Response({'error': 'Verification OTP has expired. Please request a new one.'}, status=400)

        if email or otp_type == 'EMAIL':
            citizen.is_email_verified = True
        if phone or otp_type == 'PHONE':
            citizen.is_phone_verified = True
        citizen.verification_otp = ""
        citizen.save()

        return Response({
            'message': 'Account verified successfully.',
            'is_email_verified': citizen.is_email_verified,
            'is_phone_verified': citizen.is_phone_verified
        })


# ============================================================================
# 4. ADMIN AUTHENTICATION & GOVERNANCE
# ============================================================================

class AdminLoginView(APIView):
    """
    POST /api/auth/login-admin/
    Authenticates administrative authority using environment-configured credentials.
    """
    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        password = request.data.get('password', '').strip()

        configured_email = getattr(settings, 'ADMIN_EMAIL', '').strip().lower()
        configured_password = getattr(settings, 'ADMIN_PASSWORD', '').strip()
        if not configured_email or not configured_password:
            return Response(
                {'error': 'Administrator credentials are not configured on the server.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        is_admin_valid = (
            (email == configured_email or email == 'admin') and
            password == configured_password
        )

        if not is_admin_valid:
            return Response({'error': 'Invalid administrative credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

        token = generate_auth_token({
            'role': 'ADMIN',
            'name': 'Emergency Governance Administrator',
            'email': email
        })
        if hasattr(request, 'session'):
            request.session['auth_token'] = token

        return Response({
            'message': 'Admin authentication successful.',
            'token': token,
            'role': 'ADMIN',
            'name': 'Emergency Governance Administrator',
            'email': email
        })


class AuthLogoutView(APIView):
    """
    POST /api/auth/logout/
    Clears session.
    """
    def post(self, request):
        if hasattr(request, 'session'):
            request.session.flush()
        return Response({'message': 'Logged out successfully.'})


class AdminOrganizationsView(APIView):
    """
    GET /api/admin/organizations/?status=PENDING | APPROVED
    Protected: Admin only.
    """
    def get(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Admin credentials required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'ADMIN':
            return Response({'error': 'Access denied. Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)

        status_filter = request.query_params.get('status', '').upper()
        orgs = Organization.objects.all()
        if status_filter:
            orgs = orgs.filter(verification_status=status_filter)

        data = [{
            'id': org.id,
            'name': org.name,
            'org_type': org.org_type,
            'org_type_display': org.get_org_type_display(),
            'email': org.email,
            'phone': org.phone,
            'address': org.address,
            'city': org.city,
            'registration_number': org.registration_number,
            'contact_person': org.contact_person,
            'verification_status': org.verification_status,
            'rejection_reason': org.rejection_reason,
            'vehicle_count': org.vehicles.count(),
            'created_at': org.created_at.strftime('%Y-%m-%d %H:%M')
        } for org in orgs]
        return Response(data)


class AdminVerifyOrganizationView(APIView):
    """
    POST /api/admin/verify-org/
    Admin approves, rejects (with reason), or suspends an organization. Protected: Admin only.
    """
    def post(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Admin credentials required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'ADMIN':
            return Response({'error': 'Access denied. Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)

        org_id = request.data.get('organization_id')
        action = request.data.get('action', '').upper()
        reason = request.data.get('reason', '').strip()

        try:
            org = Organization.objects.get(pk=org_id)
        except Organization.DoesNotExist:
            return Response({'error': 'Organization not found'}, status=404)

        if action == 'APPROVE':
            org.verification_status = 'APPROVED'
            org.rejection_reason = ""
            msg = f"Organization '{org.name}' has been APPROVED."
        elif action == 'REJECT':
            org.verification_status = 'REJECTED'
            org.rejection_reason = reason or "Documentation does not meet official emergency verification criteria."
            msg = f"Organization '{org.name}' has been REJECTED."
        elif action == 'SUSPEND':
            org.verification_status = 'SUSPENDED'
            org.rejection_reason = reason or "Suspended by emergency administrator."
            msg = f"Organization '{org.name}' has been SUSPENDED."
        else:
            return Response({'error': 'Invalid action. Must be APPROVE, REJECT, or SUSPEND.'}, status=400)

        org.save()
        return Response({
            'message': msg,
            'organization_id': org.id,
            'name': org.name,
            'verification_status': org.verification_status,
            'rejection_reason': org.rejection_reason
        })


# ============================================================================
# 5. ORGANIZATION PORTAL, FLEET & CAPACITY MANAGEMENT
# ============================================================================

class OrganizationRegisterView(APIView):
    """
    POST /api/auth/register-org/
    Allows hospitals, fire stations, and police departments to register.
    Starts as PENDING until Admin approval.
    """
    def post(self, request):
        name = request.data.get('name', '').strip()
        org_type = request.data.get('org_type', '').upper()
        email = request.data.get('email', '').strip().lower()
        phone = request.data.get('phone', '').strip()
        address = request.data.get('address', '').strip()
        registration_number = request.data.get('registration_number', '').strip()
        contact_person = request.data.get('contact_person', '').strip()
        password = request.data.get('password', '').strip()

        if not name or not org_type or not email or not registration_number or not password:
            return Response({'error': 'All required organization registration fields must be filled.'}, status=400)

        try:
            normalized_phone = validate_and_normalize_indian_mobile(phone, field_label="Organization mobile number")
        except ValueError as ve:
            return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)

        if Organization.objects.filter(email=email).exists():
            return Response({'error': 'An organization with this official email already exists.'}, status=400)

        if Organization.objects.filter(registration_number=registration_number).exists():
            return Response({'error': 'An organization with this government registration number already exists.'}, status=400)

        org = Organization(
            name=name,
            org_type=org_type,
            email=email,
            phone=normalized_phone,
            address=address,
            registration_number=registration_number,
            contact_person=contact_person,
            verification_status='PENDING'
        )
        org.set_password(password)
        org.save()

        # Seed linked hospital profile if medical
        if org_type == 'HOSPITAL':
            Hospital.objects.create(
                organization=org,
                name=name,
                address=address,
                latitude=28.4700,
                longitude=77.5000,
                phone=normalized_phone,
                emergency_beds=15,
                icu_beds=5,
                has_trauma_center=True
            )

        return Response({
            'message': 'Organization registration submitted successfully. Your account is PENDING verification by the Admin Authority.',
            'organization_id': org.id,
            'name': org.name,
            'verification_status': org.verification_status
        }, status=status.HTTP_201_CREATED)


class OrganizationLoginView(APIView):
    """
    POST /api/auth/login-org/
    Authenticates organizations. Rejects login if status is PENDING, REJECTED, or SUSPENDED.
    """
    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        password = request.data.get('password', '').strip()

        try:
            org = Organization.objects.get(email=email)
        except Organization.DoesNotExist:
            return Response({'error': 'No organization found with this email.'}, status=404)

        if not org.check_password(password):
            return Response({'error': 'Invalid credentials. Password does not match.'}, status=401)

        if org.verification_status == 'PENDING':
            return Response({
                'error': 'Your organization account is PENDING approval by the Admin Authority. You cannot access dashboard features until verified.',
                'verification_status': 'PENDING'
            }, status=403)

        if org.verification_status == 'REJECTED':
            return Response({
                'error': f'Your organization registration was REJECTED by Admin. Reason: {org.rejection_reason or "Registration criteria not met."}',
                'verification_status': 'REJECTED'
            }, status=403)

        if org.verification_status == 'SUSPENDED':
            return Response({
                'error': 'Your organization account has been SUSPENDED by authorities.',
                'verification_status': 'SUSPENDED'
            }, status=403)

        token = generate_auth_token({
            'role': 'ORGANIZATION',
            'org_id': org.id,
            'name': org.name,
            'org_type': org.org_type,
            'email': org.email
        })
        if hasattr(request, 'session'):
            request.session['auth_token'] = token

        return Response({
            'message': 'Organization login successful.',
            'token': token,
            'role': 'ORGANIZATION',
            'organization_id': org.id,
            'name': org.name,
            'org_type': org.org_type,
            'verification_status': org.verification_status
        })


class OrganizationDashboardView(APIView):
    """
    GET /api/org/<id>/dashboard/
    Organization-specific fleet overview, incoming emergencies, and capacity metrics.
    Protected: Organization owner or Admin. Cross-organization access strictly prohibited.
    """
    def get(self, request, pk):
        try:
            org = Organization.objects.get(pk=pk)
        except Organization.DoesNotExist:
            return Response({'error': 'Organization not found'}, status=404)

        if org.verification_status != 'APPROVED':
            return Response({
                'error': f'Organization is not approved (Status: {org.verification_status}). Access denied.'
            }, status=403)

        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Please login to organization portal.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') == 'ADMIN':
            pass
        elif auth_user.get('role') != 'ORGANIZATION':
            return Response({'error': 'Access denied. Organization privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        elif auth_user.get('org_id') != org.id:
            return Response({'error': f'Access denied. Cross-organization access is prohibited.'}, status=status.HTTP_403_FORBIDDEN)

        vehicles = org.vehicles.all()
        v_data = [{
            'id': v.id,
            'vehicle_id': v.vehicle_id,
            'plate_number': v.plate_number,
            'type': v.get_vehicle_type_display(),
            'driver_name': v.driver_name,
            'driver_phone': v.driver_phone,
            'status': v.status,
            'current_speed_kmh': v.current_speed_kmh,
            'latitude': v.current_lat,
            'longitude': v.current_lon,
            'coords': [v.current_lat, v.current_lon],
            'location_accuracy_m': v.location_accuracy_m,
            'location_updated_at': v.location_updated_at.isoformat() if v.location_updated_at else None,
            'live_gps_active': v.location_updated_at is not None,
        } for v in vehicles]

        active_emergencies = EmergencyRequest.objects.filter(
            assigned_vehicle__in=vehicles
        ).exclude(
            status__in=EmergencyRequest.TERMINAL_STATUSES
        ).order_by('-created_at')

        emg_data = []
        for emg in active_emergencies:
            route_ok = len(emg.selected_route_coords or []) >= 2
            emg_data.append({
                'id': emg.id,
                'incident_type': emg.get_incident_type_display(),
                'priority': emg.priority,
                'location_name': emg.location_name,
                'status': emg.get_status_display(),
                'vehicle_id': emg.assigned_vehicle.vehicle_id if emg.assigned_vehicle else 'N/A',
                'route_available': route_ok,
                'eta_minutes': emg.selected_route_eta_min if route_ok else None,
                'distance_km': emg.selected_route_distance_km if route_ok else None,
                'contact_number': emg.contact_number,
                'created_at': emg.created_at.strftime('%Y-%m-%d %H:%M')
            })

        capacity_info = None
        if org.org_type == 'HOSPITAL':
            hosp = Hospital.objects.filter(organization=org).first()
            if hosp:
                capacity_info = {
                    'emergency_beds': hosp.emergency_beds,
                    'icu_beds': hosp.icu_beds,
                    'has_trauma_center': hosp.has_trauma_center
                }

        return Response({
            'organization': {
                'id': org.id,
                'name': org.name,
                'org_type': org.org_type,
                'org_type_display': org.get_org_type_display(),
                'email': org.email,
                'phone': org.phone,
                'address': org.address,
                'registration_number': org.registration_number,
                'contact_person': org.contact_person,
                'verification_status': org.verification_status
            },
            'fleet': v_data,
            'active_emergencies': emg_data,
            'capacity': capacity_info
        })


class OrganizationAddVehicleView(APIView):
    """
    POST /api/org/<id>/add-vehicle/
    Adds vehicle to fleet with atomic sequential unique ID allocation.
    Protected: Organization owner or Admin.
    """
    def post(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Organization credentials required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'ADMIN' and auth_user.get('org_id') != pk:
            return Response({'error': 'Access denied. You can only manage your own organization fleet.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            org = Organization.objects.get(pk=pk)
        except Organization.DoesNotExist:
            return Response({'error': 'Organization not found'}, status=404)

        if org.verification_status != 'APPROVED':
            return Response({'error': 'Organization is not approved to add fleet units.'}, status=403)

        if org.org_type == 'HOSPITAL':
            v_type = 'AMBULANCE'
        elif org.org_type == 'FIRE_SERVICE':
            v_type = 'FIRE_TRUCK'
        else:
            v_type = 'POLICE'

        driver_name = request.data.get('driver_name', '').strip()
        driver_phone = request.data.get('driver_phone', '').strip()
        plate_number = request.data.get('plate_number', '').strip()
        driver_pin = str(request.data.get('driver_pin') or '').strip()

        if not driver_name or not driver_phone:
            return Response({'error': 'Driver name and contact phone are required.'}, status=400)
        if not driver_pin or len(driver_pin) < 4:
            return Response({'error': 'A Driver PIN of at least 4 characters is required.'}, status=400)

        try:
            normalized_driver_phone = validate_and_normalize_indian_mobile(
                driver_phone,
                field_label="Driver mobile number"
            )
        except ValueError as ve:
            return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            assigned_id = EmergencyVehicle.generate_next_vehicle_id(v_type)
            vehicle = EmergencyVehicle(
                organization=org,
                vehicle_id=assigned_id,
                plate_number=plate_number,
                vehicle_type=v_type,
                driver_name=driver_name,
                driver_phone=normalized_driver_phone,
                current_lat=28.4680,
                current_lon=77.4990,
                status='AVAILABLE'
            )
            vehicle.set_driver_pin(driver_pin)
            vehicle.save()

        return Response({
            'message': f"Vehicle {vehicle.vehicle_id} registered successfully with unique ID.",
            'vehicle_id': vehicle.vehicle_id,
            'vehicle': {
                'id': vehicle.id,
                'vehicle_id': vehicle.vehicle_id,
                'plate_number': vehicle.plate_number,
                'type': vehicle.get_vehicle_type_display(),
                'driver_name': vehicle.driver_name,
                'driver_phone': vehicle.driver_phone,
                'status': vehicle.status
            }
        }, status=status.HTTP_201_CREATED)


class OrganizationVehicleStatusView(APIView):
    """
    POST /api/org/vehicle/<id>/status/
    Updates vehicle status between AVAILABLE, BUSY, and OFFLINE.
    Protected: Admin, Operator, or owning Organization. Prevents releasing vehicles with active dispatches.
    """
    def post(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Organization or authority authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            vehicle = EmergencyVehicle.objects.get(pk=pk)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': 'Vehicle not found'}, status=404)

        role = auth_user.get('role')
        if role == 'ORGANIZATION':
            if auth_user.get('org_id') != vehicle.organization_id:
                return Response({'error': 'Access denied. You can only manage your own fleet.'}, status=status.HTTP_403_FORBIDDEN)
        elif role not in ('ADMIN', 'OPERATOR'):
            return Response({'error': 'Access denied. Authorized organization or authority privileges required.'}, status=status.HTTP_403_FORBIDDEN)

        new_status = request.data.get('status', '').upper()
        if new_status not in ['AVAILABLE', 'BUSY', 'OFFLINE']:
            return Response({'error': 'Invalid status. Must be AVAILABLE, BUSY, or OFFLINE.'}, status=400)

        if new_status in ('AVAILABLE', 'OFFLINE'):
            has_active_req = EmergencyRequest.objects.filter(
                assigned_vehicle=vehicle
            ).exclude(status__in=EmergencyRequest.TERMINAL_STATUSES).exists()
            has_active_asgn = VehicleAssignment.objects.filter(
                vehicle=vehicle, is_active=True
            ).exclude(emergency__status__in=EmergencyRequest.TERMINAL_STATUSES).exists()
            if has_active_req or has_active_asgn:
                return Response({
                    'error': f"Vehicle {vehicle.vehicle_id} is linked to an active emergency dispatch. Complete or reassign that emergency first."
                }, status=status.HTTP_409_CONFLICT)
            # Clean up any stale assignment rows on already-terminal emergencies
            VehicleAssignment.objects.filter(
                vehicle=vehicle, is_active=True, emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
            ).update(is_active=False, released_at=timezone.now())

        vehicle.status = new_status
        vehicle.save(update_fields=['status', 'updated_at'])

        return Response({
            'message': f"Vehicle {vehicle.vehicle_id} status updated to {vehicle.status}.",
            'vehicle_id': vehicle.vehicle_id,
            'status': vehicle.status
        })


class OrganizationResetFleetView(APIView):
    """
    POST /api/org/<int:pk>/reset-fleet/
    Safely resets idle organization vehicles (no active emergencies) to AVAILABLE.
    Protected: Admin, Operator, or owning Organization.
    """
    def post(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Organization or authority authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            org = Organization.objects.get(pk=pk)
        except Organization.DoesNotExist:
            return Response({'error': 'Organization not found'}, status=404)

        role = auth_user.get('role')
        if role == 'ORGANIZATION':
            if auth_user.get('org_id') != org.id:
                return Response({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        elif role not in ('ADMIN', 'OPERATOR'):
            return Response({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)

        released_count = 0
        skipped = []
        with transaction.atomic():
            VehicleAssignment.objects.filter(
                vehicle__organization=org,
                is_active=True,
                emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
            ).update(is_active=False, released_at=timezone.now())

            for v in EmergencyVehicle.objects.filter(organization=org):
                has_active = EmergencyRequest.objects.filter(assigned_vehicle=v).exclude(
                    status__in=EmergencyRequest.TERMINAL_STATUSES
                ).exists() or VehicleAssignment.objects.filter(vehicle=v, is_active=True).exists()
                if has_active:
                    skipped.append(v.vehicle_id)
                elif v.status != 'AVAILABLE':
                    v.status = 'AVAILABLE'
                    v.save(update_fields=['status', 'updated_at'])
                    released_count += 1

        return Response({
            'message': f'Safely released {released_count} idle vehicle(s) in {org.name} to AVAILABLE.' + (
                f' Skipped {len(skipped)} vehicle(s) with active dispatches: {", ".join(skipped)}.' if skipped else ''
            ),
            'released_count': released_count,
            'skipped_active_vehicles': skipped,
        })


class AdminResetFleetView(APIView):
    """
    POST /api/admin/reset-fleet/
    Protected Admin endpoint: Safely cleans up stale completed/resolved VehicleAssignments and
    releases only idle BUSY vehicles that have zero genuine active dispatches.
    """
    def post(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Admin credentials required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'ADMIN':
            return Response({'error': 'Access denied. Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)

        released_count = 0
        cleaned_stale = 0
        skipped = []
        with transaction.atomic():
            cleaned_stale = VehicleAssignment.objects.filter(
                is_active=True,
                emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
            ).update(is_active=False, released_at=timezone.now())

            for v in EmergencyVehicle.objects.all():
                has_active = EmergencyRequest.objects.filter(assigned_vehicle=v).exclude(
                    status__in=EmergencyRequest.TERMINAL_STATUSES
                ).exists() or VehicleAssignment.objects.filter(vehicle=v, is_active=True).exists()
                if has_active:
                    skipped.append(v.vehicle_id)
                elif v.status != 'AVAILABLE':
                    v.status = 'AVAILABLE'
                    v.save(update_fields=['status', 'updated_at'])
                    released_count += 1

        return Response({
            'message': (
                f'Released {released_count} idle vehicle(s) and closed {cleaned_stale} stale assignment(s).'
                + (f' Preserved {len(skipped)} active dispatch unit(s): {", ".join(skipped)}.' if skipped else '')
            ),
            'released_count': released_count,
            'cleaned_stale_assignments': cleaned_stale,
            'skipped_active_vehicles': skipped,
        })


class OrganizationUpdateCapacityView(APIView):
    """
    POST /api/org/<int:pk>/update-capacity/
    Allows hospitals to update emergency and ICU bed availability.
    Protected: Hospital owner or Admin.
    """
    def post(self, request, pk):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Please login.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'ADMIN' and auth_user.get('org_id') != pk:
            return Response({'error': 'Access denied. You can only manage your own hospital capacity.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            org = Organization.objects.get(pk=pk)
        except Organization.DoesNotExist:
            return Response({'error': 'Organization not found.'}, status=404)

        hosp = Hospital.objects.filter(organization=org).first()
        if not hosp:
            return Response({'error': 'No hospital profile linked to this organization.'}, status=404)

        try:
            if 'emergency_beds' in request.data:
                hosp.emergency_beds = max(0, int(request.data['emergency_beds']))
            if 'icu_beds' in request.data:
                hosp.icu_beds = max(0, int(request.data['icu_beds']))
            hosp.save()
        except (ValueError, TypeError):
            return Response({'error': 'Invalid numeric values for bed counters.'}, status=400)

        return Response({
            'message': f"Capacity updated for {hosp.name}.",
            'emergency_beds': hosp.emergency_beds,
            'icu_beds': hosp.icu_beds,
            'has_trauma_center': hosp.has_trauma_center
        })


# ============================================================================
# 6. ML PREDICTION, METRICS & DIRECTORIES
# ============================================================================

class TrafficPredictView(APIView):
    """
    POST /api/traffic/predict/
    Returns road travel-time estimate from configured TrafficDataProvider.
    Clearly labels live traffic as unavailable when no external traffic API is configured.
    """
    def post(self, request):
        road_type = request.data.get('road_type', 'primary').lower()
        length_km = float(request.data.get('length_km', 2.0))
        speed_limit = float(request.data.get('speed_limit', 50.0))
        hour = int(request.data.get('hour', 9))
        day_of_week = int(request.data.get('day_of_week', 1))
        weather = request.data.get('weather', 'Clear')

        length_m = length_km * 1000.0
        pred_time_sec = TRAFFIC_PROVIDER.get_travel_time_sec(
            road_type=road_type,
            length_meters=length_m,
            speed_limit_kph=speed_limit,
            hour=hour,
            day_of_week=day_of_week,
            weather=weather
        )

        pred_time_min = round(pred_time_sec / 60.0, 1)
        pred_speed_kmh = round((length_km / max(0.01, pred_time_min / 60.0)), 1)
        provider_status = TRAFFIC_PROVIDER.get_provider_status()
        live_avail = bool(provider_status.get('live_traffic_available', False))

        return Response({
            'road_type': road_type,
            'length_km': length_km,
            'predicted_travel_time_min': pred_time_min,
            'predicted_speed_kmh': pred_speed_kmh,
            'live_traffic_available': live_avail,
            'traffic_level': ('Unavailable' if not live_avail else ('High' if pred_speed_kmh < 20.0 else ('Medium' if pred_speed_kmh < 38.0 else 'Low'))),
            'features_used': {
                'road_type': road_type,
                'length_meters': length_m,
                'speed_limit_kph': speed_limit,
                'hour': hour,
                'day_of_week': day_of_week,
                'weather': weather
            },
            'model_status': provider_status.get('description')
        })


class MLMetricsView(APIView):
    """
    GET /api/traffic/model-metrics/
    Returns evaluation metrics from model_metrics.json without fabricated fallback figures.
    """
    def get(self, request):
        metrics_file = os.path.join(CORE_DIR, "models", "model_metrics.json")
        if os.path.exists(metrics_file):
            try:
                with open(metrics_file, "r") as f:
                    data = json.load(f)
                data['available'] = True
                return Response(data)
            except Exception:
                pass

        return Response({
            'available': False,
            'model_name': None,
            'dataset': None,
            'is_synthetic': None,
            'mae_seconds': None,
            'rmse_seconds': None,
            'r2_score': None,
            'note': 'Model evaluation metrics unavailable (model_metrics.json missing or unreadable).'
        })


class TrafficAnalyticsView(APIView):
    """
    GET /api/traffic/analytics/
    Computes real operational metrics from PostgreSQL EmergencyRequest records.
    """
    def get(self, request):
        active_count = EmergencyRequest.objects.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES).count()
        total_count = EmergencyRequest.objects.count()
        available_vehicles = EmergencyVehicle.objects.filter(status='AVAILABLE').count()
        total_vehicles = EmergencyVehicle.objects.count()

        completed = list(EmergencyRequest.objects.filter(status__in=['COMPLETED', 'RESOLVED']).only('created_at', 'updated_at', 'selected_route_eta_min'))
        if completed:
            durations_min = [
                max(0.1, (er.updated_at - er.created_at).total_seconds() / 60.0)
                for er in completed
            ]
            avg_response_min = round(sum(durations_min) / len(durations_min), 1)
        else:
            avg_response_min = None

        return Response({
            'summary': {
                'avg_emergency_response_time_min': avg_response_min,
                'fleet_utilization_pct': round(((total_vehicles - available_vehicles) / max(1, total_vehicles)) * 100, 1),
                'active_emergencies': active_count,
                'total_emergencies_handled': total_count,
                'live_traffic_available': bool(TRAFFIC_PROVIDER.get_provider_status().get('live_traffic_available', False)),
            }
        })


class HospitalsListView(APIView):
    """
    GET /api/hospitals/?lat=28.4615&lon=77.4945
    Returns Greater Noida medical centers.
    """
    def get(self, request):
        ensure_initial_seed_data()
        lat = float(request.query_params.get('lat', 28.4615))
        lon = float(request.query_params.get('lon', 77.4945))

        hospitals = Hospital.objects.all()
        results = []
        for h in hospitals:
            dist_km = round(ROUTER.haversine_distance(lat, lon, h.latitude, h.longitude) / 1000.0, 1)
            eta_min = round((dist_km / 35.0) * 60.0, 1)
            results.append({
                'id': h.id,
                'name': h.name,
                'address': h.address,
                'phone': h.phone,
                'distance_km': dist_km,
                'estimated_eta_min': eta_min,
                'emergency_beds': h.emergency_beds,
                'icu_beds': h.icu_beds,
                'has_trauma_center': h.has_trauma_center
            })

        results.sort(key=lambda x: x['distance_km'])
        return Response(results)


class VehicleListView(APIView):
    """
    GET /api/vehicles/
    Returns fleet status and unique IDs.
    """
    def get(self, request):
        ensure_initial_seed_data()
        vehicles = EmergencyVehicle.objects.all()
        data = [{
            'id': v.id,
            'vehicle_id': v.vehicle_id,
            'plate_number': v.plate_number,
            'type': v.get_vehicle_type_display(),
            'organization': v.organization.name if v.organization else 'Emergency Services',
            'driver_name': v.driver_name,
            'driver_phone': v.driver_phone,
            'status': v.status,
            'current_speed_kmh': v.current_speed_kmh,
            'coords': [v.current_lat, v.current_lon],
            'location_accuracy_m': v.location_accuracy_m,
            'location_updated_at': v.location_updated_at.isoformat() if v.location_updated_at else None,
            'live_gps_active': v.location_updated_at is not None,
        } for v in vehicles]
        return Response(data)


# ============================================================================
# 7. CITIZEN MY REQUESTS, AUDIT TIMELINE & NEARBY RESOURCES DISCOVERY
# ============================================================================

class CitizenMyRequestsView(APIView):
    """
    GET /api/citizen/my-requests/
    Returns list of emergency calls raised by citizen or recent calls.
    """
    def get(self, request):
        auth_user = get_authenticated_user(request)
        if auth_user and auth_user.get('role') == 'CITIZEN':
            reqs = EmergencyRequest.objects.filter(citizen_id=auth_user.get('user_id')).order_by('-created_at')
        else:
            reqs = EmergencyRequest.objects.all().order_by('-created_at')[:25]

        data = []
        for r in reqs:
            v = r.assigned_vehicle
            h = r.assigned_hospital
            route_ok = len(r.selected_route_coords or []) >= 2
            data.append({
                'id': r.id,
                'request_uid': r.request_uid or f"EMG-{r.id:04d}",
                'incident_type': r.incident_type,
                'incident_type_display': r.get_incident_type_display(),
                'priority': r.priority,
                'auto_severity_score': r.auto_severity_score,
                'patient_condition': r.patient_condition,
                'people_affected': r.people_affected,
                'location_name': r.location_name,
                'latitude': r.latitude,
                'longitude': r.longitude,
                'status': r.status,
                'status_display': r.get_status_display(),
                'assigned_vehicle': {
                    'id': v.vehicle_id,
                    'type': v.get_vehicle_type_display(),
                    'driver_name': v.driver_name,
                    'driver_phone': v.driver_phone
                } if v else None,
                'assigned_hospital': {
                    'name': h.name,
                    'address': h.address
                } if h else None,
                'route_available': route_ok,
                'distance_km': r.selected_route_distance_km if route_ok else None,
                'eta_minutes': r.selected_route_eta_min if route_ok else None,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M')
            })
        return Response(data)


class EmergencyStatusHistoryView(APIView):
    """
    GET /api/emergency/<int:pk>/status-history/
    Returns chronological audit trail of status transitions for an emergency call.
    """
    def get(self, request, pk):
        try:
            er = EmergencyRequest.objects.get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        history = list(er.status_history.order_by('timestamp').values(
            'id', 'from_status', 'to_status', 'changed_by', 'comments', 'timestamp'
        ))
        return Response(history)


class NearbyResourcesDiscoveryView(APIView):
    """
    GET /api/emergency/nearby-resources/?lat=28.4615&lon=77.4945&type=MEDICAL
    Discovers nearby registered resources: ambulances, fire trucks, police units, and hospitals.
    Labels sample demo items clearly as DEMO.
    """
    def get(self, request):
        ensure_initial_seed_data()
        try:
            lat = float(request.query_params.get('lat', 28.4615))
            lon = float(request.query_params.get('lon', 77.4945))
        except (ValueError, TypeError):
            lat, lon = 28.4615, 77.4945

        req_type = request.query_params.get('type', 'MEDICAL').upper()

        vehicles = EmergencyVehicle.objects.all()
        vehicle_results = []
        for v in vehicles:
            dist_km = round(ROUTER.haversine_distance(lat, lon, v.current_lat, v.current_lon) / 1000.0, 2)
            eta_min = round((dist_km / 42.0) * 60.0, 1)
            vehicle_results.append({
                'id': v.id,
                'vehicle_id': v.vehicle_id,
                'type': v.get_vehicle_type_display(),
                'vehicle_type': v.vehicle_type,
                'status': v.status,
                'organization': v.organization.name if v.organization else 'Emergency Services',
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone,
                'distance_km': dist_km,
                'eta_minutes': eta_min,
                'coords': [v.current_lat, v.current_lon],
                'location_accuracy_m': v.location_accuracy_m,
                'location_updated_at': v.location_updated_at.isoformat() if v.location_updated_at else None,
            })
        vehicle_results.sort(key=lambda x: x['distance_km'])

        hospitals = Hospital.objects.all()
        hospital_results = []
        for h in hospitals:
            dist_km = round(ROUTER.haversine_distance(lat, lon, h.latitude, h.longitude) / 1000.0, 2)
            eta_min = round((dist_km / 35.0) * 60.0, 1)
            hospital_results.append({
                'id': h.id,
                'name': h.name,
                'address': h.address,
                'phone': h.phone,
                'emergency_beds': h.emergency_beds,
                'icu_beds': h.icu_beds,
                'has_trauma_center': h.has_trauma_center,
                'distance_km': dist_km,
                'eta_minutes': eta_min,
                'coords': [h.latitude, h.longitude],
            })
        hospital_results.sort(key=lambda x: x['distance_km'])

        return Response({
            'search_coordinates': [lat, lon],
            'emergency_type': req_type,
            'nearby_vehicles': vehicle_results,
            'nearby_hospitals': hospital_results,
            'notice': 'Live fleet & hospital availability retrieved from PostgreSQL database.'
        })


# ============================================================================
# 8. OPERATOR DASHBOARD, SEVERITY REVIEW, REASSIGNMENT & CLUSTER GOVERNANCE
# ============================================================================

class OperatorDashboardStatsView(APIView):
    """
    GET /api/operator/dashboard-stats/
    Returns operator KPI metrics, active dispatches, common incidents, and filterable emergency request records.
    """
    def get(self, request):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        ensure_initial_seed_data()
        total_requests = EmergencyRequest.objects.count()
        critical_high = EmergencyRequest.objects.filter(priority__in=['CRITICAL', 'HIGH']).count()
        pending = EmergencyRequest.objects.filter(status__in=['SUBMITTED', 'UNDER_ASSESSMENT', 'AWAITING_ASSIGNMENT']).count()
        assigned_vehicles = EmergencyVehicle.objects.filter(status='BUSY').count()
        available_vehicles = EmergencyVehicle.objects.filter(status='AVAILABLE').count()
        active_emergencies = EmergencyRequest.objects.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES).count()
        completed_emergencies = EmergencyRequest.objects.filter(status__in=['COMPLETED', 'RESOLVED']).count()

        # Query filter params
        p_filter = request.query_params.get('priority', '').upper()
        c_filter = request.query_params.get('category', '').upper()
        s_filter = request.query_params.get('status', '').upper()

        qs = EmergencyRequest.objects.select_related(
            'assigned_vehicle', 'assigned_hospital', 'incident_cluster', 'common_incident'
        ).prefetch_related('evidence_items').all().order_by('-created_at')
        if p_filter:
            qs = qs.filter(priority=p_filter)
        if c_filter:
            qs = qs.filter(incident_type=c_filter)
        if s_filter:
            if s_filter == 'ACTIVE':
                qs = qs.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES)
            else:
                qs = qs.filter(status=s_filter)

        requests_list = []
        for r in qs[:80]:
            v = r.assigned_vehicle
            h = r.assigned_hospital
            eff_p = compute_effective_priority(r)
            ev_items = list(r.evidence_items.all())
            requests_list.append({
                'id': r.id,
                'request_uid': r.request_uid or f"EMG-{r.id:04d}",
                'incident_type': r.incident_type,
                'incident_type_display': r.get_incident_type_display(),
                'priority': r.priority,
                'auto_severity_score': r.auto_severity_score,
                'effective_score': eff_p['effective_score'],
                'effective_priority': eff_p['effective_priority'],
                'waiting_minutes': eff_p['waiting_minutes'],
                'priority_override': r.priority_override,
                'priority_override_reason': r.priority_override_reason,
                'patient_condition': r.patient_condition,
                'people_affected': r.people_affected,
                'location_name': r.location_name,
                'latitude': r.latitude,
                'longitude': r.longitude,
                'contact_number': r.contact_number,
                'description': r.description,
                'evidence_notes': r.evidence_notes,
                'evidence_count': len(ev_items),
                'image_count': sum(1 for ev in ev_items if ev.media_type == 'IMAGE'),
                'video_count': sum(1 for ev in ev_items if ev.media_type == 'VIDEO'),
                'status': r.status,
                'status_display': r.get_status_display(),
                'assigned_vehicle': {
                    'id': v.vehicle_id,
                    'type': v.get_vehicle_type_display(),
                    'driver_name': v.driver_name,
                    'driver_phone': v.driver_phone,
                    'status': v.status
                } if v else None,
                'assigned_hospital': {
                    'id': h.id,
                    'name': h.name
                } if h else None,
                'cluster_code': r.incident_cluster.cluster_code if r.incident_cluster else None,
                'common_incident_pk': r.common_incident_id,
                'common_incident_id': r.common_incident.common_incident_id if r.common_incident else None,
                'route_available': len(r.selected_route_coords or []) >= 2,
                'distance_km': r.selected_route_distance_km if len(r.selected_route_coords or []) >= 2 else None,
                'eta_minutes': r.selected_route_eta_min if len(r.selected_route_coords or []) >= 2 else None,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M')
            })

        # Active clusters
        clusters = []
        for c in IncidentCluster.objects.all().order_by('-created_at')[:10]:
            clusters.append({
                'id': c.id,
                'cluster_code': c.cluster_code,
                'incident_type': c.incident_type,
                'centroid': [c.centroid_lat, c.centroid_lon],
                'total_affected': c.total_affected_estimated,
                'aggregate_severity': c.aggregate_severity,
                'is_verified': c.is_verified_by_operator,
                'emergency_count': c.emergency_requests.count(),
                'created_at': c.created_at.strftime('%Y-%m-%d %H:%M')
            })

        # Grouped Common Incidents
        common_incidents = []
        for inc in CommonIncident.objects.prefetch_related('emergency_requests__evidence_items').exclude(status='REJECTED').order_by('-created_at')[:20]:
            linked_reqs = list(inc.emergency_requests.all())
            if not linked_reqs:
                continue
            img_cnt = sum(1 for r in linked_reqs for ev in r.evidence_items.all() if ev.media_type == 'IMAGE')
            vid_cnt = sum(1 for r in linked_reqs for ev in r.evidence_items.all() if ev.media_type == 'VIDEO')
            common_incidents.append({
                'id': inc.id,
                'common_incident_id': inc.common_incident_id,
                'incident_type': inc.incident_type,
                'severity': inc.severity,
                'location_name': inc.location_name,
                'centroid': [inc.centroid_lat, inc.centroid_lon],
                'proximity_radius_meters': inc.proximity_radius_meters,
                'total_affected': inc.total_affected_estimated,
                'status': inc.status,
                'status_display': inc.get_status_display(),
                'report_count': len(linked_reqs),
                'image_count': img_cnt,
                'video_count': vid_cnt,
                'evidence_count': img_cnt + vid_cnt,
                'grouping_reason': inc.grouping_reason,
                'operator_notes': inc.operator_notes,
                'created_at': inc.created_at.strftime('%Y-%m-%d %H:%M'),
            })

        vehicles_payload = [{
            'id': v.id,
            'vehicle_id': v.vehicle_id,
            'type': v.get_vehicle_type_display(),
            'vehicle_type': v.vehicle_type,
            'driver_name': v.driver_name,
            'driver_phone': v.driver_phone,
            'status': v.status,
            'latitude': v.current_lat,
            'longitude': v.current_lon,
            'coords': [v.current_lat, v.current_lon],
            'current_speed_kmh': v.current_speed_kmh,
            'location_accuracy_m': v.location_accuracy_m,
            'location_updated_at': v.location_updated_at.isoformat() if v.location_updated_at else None,
            'live_gps_active': v.location_updated_at is not None,
        } for v in EmergencyVehicle.objects.all()]

        return Response({
            'kpis': {
                'total_requests': total_requests,
                'critical_high_count': critical_high,
                'pending_count': pending,
                'assigned_vehicles': assigned_vehicles,
                'available_vehicles': available_vehicles,
                'active_emergencies': active_emergencies,
                'completed_emergencies': completed_emergencies
            },
            'requests': requests_list,
            'clusters': clusters,
            'common_incidents': common_incidents,
            'vehicles': vehicles_payload,
            'traffic_status': TRAFFIC_PROVIDER.get_provider_status(),
        })


class OperatorPriorityOverrideView(APIView):
    """
    POST /api/operator/override-priority/
    Authorized operator/admin reviews and overrides suggested emergency priority with reason.
    """
    def post(self, request):
        err_resp, auth_user = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        emg_id = request.data.get('emergency_id')
        new_priority = str(request.data.get('new_priority', '')).upper()
        reason = request.data.get('override_reason', '').strip()

        if new_priority not in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']:
            return Response({'error': 'Invalid priority level. Must be CRITICAL, HIGH, MEDIUM, or LOW.'}, status=400)
        if not reason:
            return Response({'error': 'A mandatory justification reason must be provided for priority overrides.'}, status=400)

        try:
            er = EmergencyRequest.objects.get(pk=emg_id)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        old_p = er.priority
        er.priority = new_priority
        er.priority_override = new_priority
        er.priority_override_reason = reason
        er.priority_overridden_by = (auth_user.get('name') or auth_user.get('email') or 'Operator Authority') if auth_user else 'Operator Authority'
        er.save()

        # Update edge weights in routing engine
        ROUTER.update_all_edge_weights(priority=new_priority)

        record_status_transition(
            er, er.status, changed_by=er.priority_overridden_by,
            comments=f"Priority overridden from {old_p} to {new_priority}. Reason: {reason}"
        )

        return Response({
            'message': f"Emergency #{er.request_uid or er.id} priority updated to {new_priority}.",
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'priority': er.priority,
            'override_reason': er.priority_override_reason,
            'overridden_by': er.priority_overridden_by
        })


class OperatorReassignVehicleView(APIView):
    """
    POST /api/operator/reassign-vehicle/
    Allows authenticated Operator/Admin to manually reassign a vehicle to an emergency request.
    Atomically updates availability and generates new route.
    """
    def post(self, request):
        err_resp, auth_user = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        emg_id = request.data.get('emergency_id')
        target_vid = request.data.get('vehicle_id')
        reason = request.data.get('reason', 'Operator manual fleet intervention').strip()

        try:
            er = EmergencyRequest.objects.get(pk=emg_id)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        try:
            new_v = EmergencyVehicle.objects.get(vehicle_id=target_vid)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': f"Vehicle '{target_vid}' not found."}, status=404)

        with DISPATCH_LOCK, transaction.atomic():
            if er.status in EmergencyRequest.TERMINAL_STATUSES:
                return Response({'error': f"Cannot assign vehicle to a closed emergency ({er.status})."}, status=status.HTTP_400_BAD_REQUEST)

            if new_v.status == 'OFFLINE':
                return Response({'error': f"Vehicle '{new_v.vehicle_id}' is currently OFFLINE / in maintenance and cannot be assigned."}, status=status.HTTP_409_CONFLICT)

            active_on_other = EmergencyRequest.objects.filter(
                assigned_vehicle=new_v
            ).exclude(
                pk=er.id
            ).exclude(
                status__in=EmergencyRequest.TERMINAL_STATUSES
            ).exists()
            active_assignment_other = VehicleAssignment.objects.filter(
                vehicle=new_v,
                is_active=True
            ).exclude(
                emergency_id=er.id
            ).exclude(
                emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
            ).exists()
            if active_on_other or active_assignment_other:
                return Response({'error': f"Vehicle '{new_v.vehicle_id}' is currently assigned to another active emergency."}, status=409)

            # Clean up any stale assignment rows pointing to terminal requests for this vehicle
            VehicleAssignment.objects.filter(
                vehicle=new_v, is_active=True, emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
            ).update(is_active=False, released_at=timezone.now())

            # Release previous vehicle if any
            if er.assigned_vehicle and er.assigned_vehicle != new_v:
                old_v = er.assigned_vehicle
                VehicleAssignment.objects.filter(emergency=er, vehicle=old_v, is_active=True).update(
                    is_active=False,
                    released_at=timezone.now()
                )
                still_busy = EmergencyRequest.objects.filter(assigned_vehicle=old_v).exclude(
                    pk=er.id
                ).exclude(
                    status__in=EmergencyRequest.TERMINAL_STATUSES
                ).exists() or VehicleAssignment.objects.filter(vehicle=old_v, is_active=True).exists()
                if not still_busy and old_v.status != 'OFFLINE':
                    old_v.status = 'AVAILABLE'
                    old_v.save(update_fields=['status', 'updated_at'])

            # Assign new vehicle
            new_v.status = 'BUSY'
            new_v.save(update_fields=['status', 'updated_at'])
            er.assigned_vehicle = new_v

            # Recompute route from new vehicle position
            two_leg = compute_two_leg_route(
                ROUTER, ROAD_GRAPH,
                new_v.current_lat, new_v.current_lon,
                er.latitude, er.longitude,
                er.assigned_hospital.latitude if er.assigned_hospital else None,
                er.assigned_hospital.longitude if er.assigned_hospital else None,
                priority=er.priority
            )
            r = two_leg['leg1']
            route_ok = bool(r.get('route_available', False))
            er.selected_route_name = r['name']
            er.selected_route_distance_km = r['distance_km'] or 0.0
            er.selected_route_eta_min = r['eta_minutes'] or 0.0
            er.selected_route_coords = r['coordinates'] if route_ok else []
            er.selected_route_traffic = r.get('traffic_condition', 'Unavailable')
            er.current_node_index = 0
            er.save()

            VehicleAssignment.objects.create(
                emergency=er,
                vehicle=new_v,
                assigned_by='OPERATOR_MANUAL',
                notes=reason
            )

            record_status_transition(
                er, 'EN_ROUTE',
                changed_by=((auth_user.get('name') or auth_user.get('email') or 'Operator') if auth_user else 'Operator'),
                comments=f"Reassigned to {new_v.vehicle_id}. {reason}"
            )

        return Response({
            'message': f"Emergency successfully reassigned to {new_v.vehicle_id}.",
            'emergency_id': er.id,
            'assigned_vehicle': {
                'id': new_v.vehicle_id,
                'driver_name': new_v.driver_name,
                'driver_phone': new_v.driver_phone,
                'status': new_v.status
            },
            'route': {
                'route_available': route_ok,
                'distance_km': er.selected_route_distance_km if route_ok else None,
                'eta_minutes': er.selected_route_eta_min if route_ok else None,
                'coordinates': er.selected_route_coords,
                'route_error': r.get('route_error', ''),
            }
        })


class OperatorSelectHospitalView(APIView):
    """
    POST /api/operator/select-hospital/
    Designates destination hospital and re-optimizes second route leg.
    """
    def post(self, request):
        err_resp, auth_user = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        emg_id = request.data.get('emergency_id')
        hosp_id = request.data.get('hospital_id')

        try:
            er = EmergencyRequest.objects.get(pk=emg_id)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        try:
            h = Hospital.objects.get(pk=hosp_id)
        except Hospital.DoesNotExist:
            return Response({'error': 'Hospital not found.'}, status=404)

        er.assigned_hospital = h
        er.destination_name = h.name
        er.destination_lat = h.latitude
        er.destination_lon = h.longitude

        # Compute Leg 2 route from incident scene to selected hospital
        two_leg = compute_two_leg_route(
            ROUTER, ROAD_GRAPH,
            er.latitude, er.longitude,
            h.latitude, h.longitude,
            priority=er.priority
        )
        hosp_r = two_leg['leg1']
        hosp_route_ok = bool(hosp_r.get('route_available', False))
        er.hospital_route_distance_km = hosp_r.get('distance_km') or 0.0
        er.hospital_route_eta_min = hosp_r.get('eta_minutes') or 0.0
        er.hospital_route_coords = hosp_r.get('coordinates', []) if hosp_route_ok else []
        er.save()

        eta_comment = f"Hospital transit ETA: {hosp_r['eta_minutes']} min." if hosp_route_ok else "Hospital road-network route unavailable outside OSM coverage."
        record_status_transition(
            er, er.status,
            changed_by=((auth_user.get('name') or auth_user.get('email') or 'Operator') if auth_user else 'Operator'),
            comments=f"Destination hospital updated to {h.name}. {eta_comment}"
        )

        return Response({
            'message': f"Destination hospital set to {h.name}.",
            'hospital': {
                'id': h.id,
                'name': h.name,
                'address': h.address,
                'emergency_beds': h.emergency_beds,
                'icu_beds': h.icu_beds
            },
            'hospital_route': {
                'route_available': hosp_route_ok,
                'distance_km': er.hospital_route_distance_km if hosp_route_ok else None,
                'eta_minutes': er.hospital_route_eta_min if hosp_route_ok else None,
                'coordinates': er.hospital_route_coords,
                'route_error': hosp_r.get('route_error', ''),
            }
        })


class OperatorIncidentClustersView(APIView):
    """
    GET /api/operator/incident-clusters/
    Returns list of detected incident clusters with their grouped calls.
    """
    def get(self, request):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        clusters = IncidentCluster.objects.all().order_by('-created_at')
        data = []
        for c in clusters:
            reqs = c.emergency_requests.all()
            data.append({
                'id': c.id,
                'cluster_code': c.cluster_code,
                'incident_type': c.incident_type,
                'centroid': [c.centroid_lat, c.centroid_lon],
                'total_affected': c.total_affected_estimated,
                'aggregate_severity': c.aggregate_severity,
                'is_verified': c.is_verified_by_operator,
                'operator_notes': c.operator_notes,
                'calls': [{
                    'id': r.id,
                    'request_uid': r.request_uid,
                    'priority': r.priority,
                    'location_name': r.location_name,
                    'contact_number': r.contact_number,
                    'patient_condition': r.patient_condition,
                    'people_affected': r.people_affected,
                    'status': r.get_status_display(),
                    'vehicle_id': r.assigned_vehicle.vehicle_id if r.assigned_vehicle else 'None'
                } for r in reqs]
            })
        return Response(data)


class OperatorClusterActionView(APIView):
    """
    POST /api/operator/cluster-action/
    Allows operator to verify cluster, add notes, or dispatch additional resources.
    """
    def post(self, request):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        cluster_id = request.data.get('cluster_id')
        action = request.data.get('action', '').upper()
        notes = request.data.get('notes', '').strip()

        try:
            c = IncidentCluster.objects.get(pk=cluster_id)
        except IncidentCluster.DoesNotExist:
            return Response({'error': 'Incident cluster not found.'}, status=404)

        if action == 'VERIFY':
            c.is_verified_by_operator = True
            if notes:
                c.operator_notes = notes
            c.save()
            msg = f"Cluster {c.cluster_code} verified by operator."
        elif action == 'DISPATCH_ADDITIONAL':
            v_type = 'FIRE_TRUCK' if c.incident_type == 'FIRE' else ('POLICE' if c.incident_type == 'CRIME' else 'AMBULANCE')
            with DISPATCH_LOCK, transaction.atomic():
                active_busy_ids = set(
                    EmergencyRequest.objects.exclude(
                        status__in=EmergencyRequest.TERMINAL_STATUSES
                    ).exclude(
                        assigned_vehicle__isnull=True
                    ).values_list('assigned_vehicle_id', flat=True)
                )
                active_busy_ids.update(
                    VehicleAssignment.objects.filter(is_active=True).exclude(
                        emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
                    ).values_list('vehicle_id', flat=True)
                )
                extra_v = EmergencyVehicle.objects.select_for_update().filter(
                    vehicle_type=v_type, status='AVAILABLE'
                ).exclude(id__in=active_busy_ids).first()
                if not extra_v:
                    return Response({'error': f'No additional available {v_type} units in fleet.'}, status=404)
                extra_v.status = 'BUSY'
                extra_v.save(update_fields=['status', 'updated_at'])
                first_req = c.emergency_requests.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES).first() or c.emergency_requests.first()
                if first_req:
                    VehicleAssignment.objects.create(
                        emergency=first_req,
                        vehicle=extra_v,
                        assigned_by='MULTI_UNIT_DISPATCH',
                        notes=f"Reinforcement unit assigned to major cluster {c.cluster_code}"
                    )
                msg = f"Additional unit {extra_v.vehicle_id} dispatched to Cluster {c.cluster_code}."
        else:
            return Response({'error': 'Invalid cluster action.'}, status=400)

        return Response({
            'message': msg,
            'cluster_code': c.cluster_code,
            'is_verified': c.is_verified_by_operator
        })


class OperatorCommonIncidentsView(APIView):
    """
    GET /api/operator/common-incidents/
    Lists grouped CommonIncident records with report counts and evidence indicators.
    Protected: Authorized Operator/Admin only.
    """
    def get(self, request):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        status_filter = request.query_params.get('status', '').upper()
        qs = CommonIncident.objects.prefetch_related('emergency_requests__evidence_items').all().order_by('-created_at')
        if status_filter:
            qs = qs.filter(status=status_filter)

        results = []
        for inc in qs:
            linked_reqs = list(inc.emergency_requests.all())
            img_cnt = sum(1 for r in linked_reqs for ev in r.evidence_items.all() if ev.media_type == 'IMAGE')
            vid_cnt = sum(1 for r in linked_reqs for ev in r.evidence_items.all() if ev.media_type == 'VIDEO')
            results.append({
                'id': inc.id,
                'common_incident_id': inc.common_incident_id,
                'incident_type': inc.incident_type,
                'severity': inc.severity,
                'location_name': inc.location_name,
                'centroid': [inc.centroid_lat, inc.centroid_lon],
                'proximity_radius_meters': inc.proximity_radius_meters,
                'total_affected': inc.total_affected_estimated,
                'status': inc.status,
                'status_display': inc.get_status_display(),
                'report_count': len(linked_reqs),
                'image_count': img_cnt,
                'video_count': vid_cnt,
                'evidence_count': img_cnt + vid_cnt,
                'grouping_reason': inc.grouping_reason,
                'operator_notes': inc.operator_notes,
                'reviewed_by': inc.reviewed_by,
                'created_at': inc.created_at.strftime('%Y-%m-%d %H:%M'),
            })
        return Response(results)


class OperatorCommonIncidentDetailView(APIView):
    """
    GET /api/operator/common-incidents/<int:pk>/
    Returns complete Common Incident Details & Evidence Gallery across all related reports.
    Protected: Authorized Operator/Admin only.
    """
    def get(self, request, pk):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        try:
            inc = CommonIncident.objects.prefetch_related(
                'emergency_requests__citizen',
                'emergency_requests__assigned_vehicle',
                'emergency_requests__evidence_items'
            ).get(pk=pk)
        except CommonIncident.DoesNotExist:
            return Response({'error': 'Common incident not found.'}, status=404)

        linked_reqs = list(inc.emergency_requests.all().order_by('created_at'))
        reports_data = []
        all_evidence = []

        for r in linked_reqs:
            ev_list = [serialize_evidence_item(ev) for ev in r.evidence_items.all().order_by('uploaded_at')]
            all_evidence.extend(ev_list)

            reporter_ref = r.citizen.full_name if r.citizen else 'Citizen Reporter (Unregistered)'
            reports_data.append({
                'id': r.id,
                'request_uid': r.request_uid or f"EMG-{r.id:04d}",
                'incident_type': r.incident_type,
                'incident_type_display': r.get_incident_type_display(),
                'priority': r.priority,
                'auto_severity_score': r.auto_severity_score,
                'patient_condition': r.patient_condition,
                'people_affected': r.people_affected,
                'location_name': r.location_name,
                'latitude': r.latitude,
                'longitude': r.longitude,
                'description': r.description,
                'evidence_notes': r.evidence_notes,
                'contact_number': r.contact_number,
                'reporter_reference': reporter_ref,
                'status': r.status,
                'status_display': r.get_status_display(),
                'assigned_vehicle_id': r.assigned_vehicle.vehicle_id if r.assigned_vehicle else None,
                'grouping_metadata': r.grouping_metadata or {},
                'evidence_count': len(ev_list),
                'evidence_items': ev_list,
                'created_at': r.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            })

        return Response({
            'id': inc.id,
            'common_incident_id': inc.common_incident_id,
            'incident_type': inc.incident_type,
            'severity': inc.severity,
            'location_name': inc.location_name,
            'centroid_lat': inc.centroid_lat,
            'centroid_lon': inc.centroid_lon,
            'proximity_radius_meters': inc.proximity_radius_meters,
            'total_affected': inc.total_affected_estimated,
            'status': inc.status,
            'status_display': inc.get_status_display(),
            'report_count': len(reports_data),
            'evidence_count': len(all_evidence),
            'image_count': sum(1 for e in all_evidence if e['media_type'] == 'IMAGE'),
            'video_count': sum(1 for e in all_evidence if e['media_type'] == 'VIDEO'),
            'grouping_reason': inc.grouping_reason,
            'operator_notes': inc.operator_notes,
            'reviewed_by': inc.reviewed_by,
            'reviewed_at': inc.reviewed_at.strftime('%Y-%m-%d %H:%M:%S') if inc.reviewed_at else None,
            'created_at': inc.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'reports': reports_data,
            'all_evidence': all_evidence,
        })


class OperatorCommonIncidentActionView(APIView):
    """
    POST /api/operator/common-incidents/<int:pk>/action/
    Allows operator to CONFIRM, REJECT, SEPARATE_REPORT, or UPDATE_INFO without
    losing or overwriting any original user's EmergencyRequest record.
    """
    def post(self, request, pk):
        err_resp, auth_user = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        try:
            inc = CommonIncident.objects.get(pk=pk)
        except CommonIncident.DoesNotExist:
            return Response({'error': 'Common incident not found.'}, status=404)

        action = str(request.data.get('action', '')).upper().strip()
        notes = str(request.data.get('operator_notes', request.data.get('notes', ''))).strip()
        operator_name = auth_user.get('name') or auth_user.get('email') or 'Operator Authority'

        if action == 'CONFIRM':
            inc.status = 'CONFIRMED'
            if notes:
                inc.operator_notes = notes
            if request.data.get('severity') in ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW'):
                inc.severity = request.data.get('severity')
            if request.data.get('location_name'):
                inc.location_name = str(request.data.get('location_name')).strip()[:200]
            inc.reviewed_by = operator_name
            inc.reviewed_at = timezone.now()
            inc.save()
            msg = f"Common Incident {inc.common_incident_id} confirmed."

        elif action == 'REJECT':
            with transaction.atomic():
                inc.status = 'REJECTED'
                if notes:
                    inc.operator_notes = notes
                inc.reviewed_by = operator_name
                inc.reviewed_at = timezone.now()
                inc.save()

                for req in inc.emergency_requests.all():
                    excl = list(req.excluded_common_incidents or [])
                    if inc.id not in excl:
                        excl.append(inc.id)
                    req.excluded_common_incidents = excl
                    req.common_incident = None
                    req.save(update_fields=['common_incident', 'excluded_common_incidents'])
            msg = f"Common Incident {inc.common_incident_id} rejected. All individual reports preserved."

        elif action == 'SEPARATE_REPORT':
            emg_id = request.data.get('emergency_id')
            try:
                req = EmergencyRequest.objects.get(pk=emg_id, common_incident=inc)
            except EmergencyRequest.DoesNotExist:
                return Response({'error': 'Specified emergency report is not linked to this common incident.'}, status=404)

            with transaction.atomic():
                excl = list(req.excluded_common_incidents or [])
                if inc.id not in excl:
                    excl.append(inc.id)
                req.excluded_common_incidents = excl
                req.common_incident = None
                req.save(update_fields=['common_incident', 'excluded_common_incidents'])

                remaining = list(inc.emergency_requests.all())
                if len(remaining) < 2:
                    for rem in remaining:
                        rem_excl = list(rem.excluded_common_incidents or [])
                        if inc.id not in rem_excl:
                            rem_excl.append(inc.id)
                        rem.excluded_common_incidents = rem_excl
                        rem.common_incident = None
                        rem.save(update_fields=['common_incident', 'excluded_common_incidents'])
                    inc.status = 'REJECTED'
                    inc.operator_notes = notes or f"Separated report {req.request_uid}; fewer than 2 reports remained."
                    inc.reviewed_by = operator_name
                    inc.reviewed_at = timezone.now()
                    inc.save()
                else:
                    recalculate_common_incident_aggregates(inc)

            msg = f"Report {req.request_uid or req.id} separated from {inc.common_incident_id} without data loss."

        elif action == 'UPDATE_INFO':
            if 'location_name' in request.data and str(request.data.get('location_name')).strip():
                inc.location_name = str(request.data.get('location_name')).strip()[:200]
            if request.data.get('severity') in ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW'):
                inc.severity = request.data.get('severity')
            if 'operator_notes' in request.data or 'notes' in request.data:
                inc.operator_notes = notes
            inc.reviewed_by = operator_name
            inc.reviewed_at = timezone.now()
            inc.save()
            msg = f"Updated metadata for {inc.common_incident_id}. Original reports unchanged."

        else:
            return Response({'error': 'Invalid action. Use CONFIRM, REJECT, SEPARATE_REPORT, or UPDATE_INFO.'}, status=400)

        return Response({
            'message': msg,
            'id': inc.id,
            'common_incident_id': inc.common_incident_id,
            'status': inc.status,
            'severity': inc.severity,
            'location_name': inc.location_name,
            'operator_notes': inc.operator_notes,
            'report_count': inc.emergency_requests.count(),
        })


# ============================================================================
# 9. DRIVER MODULE & AUTHENTICATED RESPONSE DISPATCH
# ============================================================================

class DriverLoginView(APIView):
    """
    POST /api/driver/login/
    Authenticates emergency vehicle driver strictly using Vehicle ID and hashed Driver PIN.
    Mobile number alone cannot authenticate a driver.
    """
    def post(self, request):
        vehicle_id = str(request.data.get('vehicle_id') or '').strip().upper()
        raw_pin = str(
            request.data.get('pin')
            or request.data.get('driver_pin')
            or request.data.get('phone_or_pin')
            or ''
        ).strip()

        if not vehicle_id or not raw_pin:
            return Response({'error': 'Vehicle ID and Driver PIN are required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            v = EmergencyVehicle.objects.get(vehicle_id=vehicle_id)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': f"Vehicle '{vehicle_id}' not found in registry."}, status=404)

        if not v.check_driver_pin(raw_pin):
            return Response({'error': 'Invalid driver credentials.'}, status=401)

        token = generate_auth_token({
            'role': 'DRIVER',
            'vehicle_id': v.vehicle_id,
            'driver_name': v.driver_name,
            'vehicle_pk': v.id
        })

        return Response({
            'message': f"Driver authentication successful for {v.vehicle_id}.",
            'token': token,
            'role': 'DRIVER',
            'driver': {
                'vehicle_id': v.vehicle_id,
                'vehicle_type': v.get_vehicle_type_display(),
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone,
                'status': v.status,
                'current_coords': [v.current_lat, v.current_lon]
            }
        })


class DriverMyDispatchView(APIView):
    """
    GET /api/driver/my-dispatch/
    Returns active emergency call assigned to authenticated driver's vehicle.
    """
    def get(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Driver authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'DRIVER':
            return Response({'error': 'Access denied. Driver credentials required.'}, status=status.HTTP_403_FORBIDDEN)

        vehicle_id = auth_user.get('vehicle_id')
        vehicle_pk = auth_user.get('vehicle_pk')

        try:
            v = EmergencyVehicle.objects.get(vehicle_id=vehicle_id)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': 'Vehicle not found.'}, status=404)

        if vehicle_pk is not None and vehicle_pk != v.id:
            return Response({'error': 'Access denied. Driver session mismatch.'}, status=status.HTTP_403_FORBIDDEN)

        active_er = EmergencyRequest.objects.filter(
            assigned_vehicle=v
        ).exclude(
            status__in=EmergencyRequest.TERMINAL_STATUSES
        ).order_by('-created_at').first()

        if not active_er:
            return Response({
                'has_active_dispatch': False,
                'vehicle': {
                    'vehicle_id': v.vehicle_id,
                    'type': v.get_vehicle_type_display(),
                    'status': v.status,
                    'coords': [v.current_lat, v.current_lon]
                },
                'message': 'No active emergency dispatch assigned to this unit.'
            })

        h = active_er.assigned_hospital
        return Response({
            'has_active_dispatch': True,
            'emergency': {
                'id': active_er.id,
                'request_uid': active_er.request_uid or f"EMG-{active_er.id:04d}",
                'incident_type': active_er.get_incident_type_display(),
                'priority': active_er.priority,
                'patient_condition': active_er.patient_condition,
                'people_affected': active_er.people_affected,
                'location_name': active_er.location_name,
                'latitude': active_er.latitude,
                'longitude': active_er.longitude,
                'contact_number': active_er.contact_number,
                'description': active_er.description,
                'evidence_notes': active_er.evidence_notes,
                'status': active_er.status,
                'status_display': active_er.get_status_display(),
                'route': {
                    'name': active_er.selected_route_name,
                    'route_available': len(active_er.selected_route_coords or []) >= 2,
                    'distance_km': active_er.selected_route_distance_km if len(active_er.selected_route_coords or []) >= 2 else None,
                    'eta_minutes': active_er.selected_route_eta_min if len(active_er.selected_route_coords or []) >= 2 else None,
                    'traffic_condition': active_er.selected_route_traffic or 'Unavailable',
                    'coordinates': active_er.selected_route_coords or []
                },
                'hospital_route': {
                    'route_available': len(active_er.hospital_route_coords or []) >= 2,
                    'distance_km': active_er.hospital_route_distance_km if len(active_er.hospital_route_coords or []) >= 2 else None,
                    'eta_minutes': active_er.hospital_route_eta_min if len(active_er.hospital_route_coords or []) >= 2 else None,
                    'coordinates': active_er.hospital_route_coords or []
                } if active_er.hospital_route_coords else None,
                'hospital': {
                    'id': h.id,
                    'name': h.name,
                    'address': h.address,
                    'phone': h.phone,
                    'emergency_beds': h.emergency_beds,
                    'icu_beds': h.icu_beds
                } if h else None
            },
            'vehicle': {
                'vehicle_id': v.vehicle_id,
                'driver_name': v.driver_name,
                'status': v.status,
                'coords': [v.current_lat, v.current_lon],
                'location_accuracy_m': v.location_accuracy_m,
                'location_updated_at': v.location_updated_at.isoformat() if v.location_updated_at else None,
            }
        })


class DriverUpdateStatusView(APIView):
    """
    POST /api/driver/update-status/
    Driver updates response status: ARRIVED, TRANSPORTING_PATIENT, or COMPLETED.
    Only the authenticated assigned driver can update their emergency call.
    """
    def post(self, request):
        auth_user = get_authenticated_user(request)
        if not auth_user:
            return Response({'error': 'Unauthorized. Driver authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        if auth_user.get('role') != 'DRIVER':
            return Response({'error': 'Access denied. Driver credentials required.'}, status=status.HTTP_403_FORBIDDEN)

        emg_id = request.data.get('emergency_id')
        new_status = request.data.get('new_status', '').upper()
        comments = request.data.get('comments', '')

        try:
            er = EmergencyRequest.objects.get(pk=emg_id)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        if not er.assigned_vehicle or er.assigned_vehicle.vehicle_id != auth_user.get('vehicle_id'):
            return Response({'error': 'Unauthorized: You are not assigned to this emergency.'}, status=403)

        if er.status in EmergencyRequest.TERMINAL_STATUSES:
            return Response({'error': f"Emergency {er.request_uid or er.id} is already closed ({er.status})."}, status=400)

        valid_transitions = {
            'EN_ROUTE': ['DISPATCHED', 'VEHICLE_ASSIGNED', 'ASSIGNED', 'SUBMITTED'],
            'ARRIVED': ['EN_ROUTE', 'DISPATCHED', 'VEHICLE_ASSIGNED', 'ASSIGNED', 'SUBMITTED'],
            'TRANSPORTING_PATIENT': ['ARRIVED', 'EN_ROUTE', 'DISPATCHED'],
            'COMPLETED': ['TRANSPORTING_PATIENT', 'ARRIVED', 'EN_ROUTE', 'DISPATCHED', 'VEHICLE_ASSIGNED', 'ASSIGNED']
        }

        if new_status not in valid_transitions:
            return Response({'error': f"Invalid status '{new_status}'. Allowed: EN_ROUTE, ARRIVED, TRANSPORTING_PATIENT, COMPLETED."}, status=400)

        if er.status not in valid_transitions[new_status]:
            return Response({
                'error': f"Invalid lifecycle transition from {er.status} to {new_status}."
            }, status=400)

        record_status_transition(
            er, new_status,
            changed_by=(f"Driver: {er.assigned_vehicle.driver_name}" if er.assigned_vehicle else "Driver"),
            comments=comments or f"Driver updated status to {new_status}."
        )

        return Response({
            'message': f"Emergency status successfully updated to {er.get_status_display()}.",
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'status': er.get_status_display(),
            'status_code': er.status,
            'vehicle_status': er.assigned_vehicle.status if er.assigned_vehicle else 'AVAILABLE'
        })


# ============================================================================
# 10. OPERATOR DETAIL / LIFECYCLE & ADMIN GOVERNANCE / SAFE CLOSURE APIS
# ============================================================================

def require_admin_only(request):
    """Enforces strictly authenticated ADMIN role; returns (error_response, auth_user)."""
    auth_user = get_authenticated_user(request)
    if not auth_user:
        return Response({'error': 'Unauthorized. Admin credentials required.'}, status=status.HTTP_401_UNAUTHORIZED), None
    if auth_user.get('role') != 'ADMIN':
        return Response({'error': 'Access denied. Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN), None
    return None, auth_user


class OperatorEmergencyDetailView(APIView):
    """
    GET /api/operator/emergencies/<int:pk>/
    Returns comprehensive emergency inspection data for authorized Operators and Admins.
    """
    def get(self, request, pk):
        err_resp, _ = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        try:
            er = EmergencyRequest.objects.select_related(
                'assigned_vehicle', 'assigned_hospital', 'citizen', 'common_incident', 'incident_cluster'
            ).prefetch_related('evidence_items', 'status_history', 'notifications', 'assignments__vehicle').get(pk=pk)
        except EmergencyRequest.DoesNotExist:
            return Response({'error': 'Emergency request not found.'}, status=404)

        v = er.assigned_vehicle
        h = er.assigned_hospital
        route_ok = len(er.selected_route_coords or []) >= 2
        hosp_route_ok = len(er.hospital_route_coords or []) >= 2

        return Response({
            'id': er.id,
            'request_uid': er.request_uid or f"EMG-{er.id:04d}",
            'incident_type': er.incident_type,
            'incident_type_display': er.get_incident_type_display(),
            'priority': er.priority,
            'auto_severity_score': er.auto_severity_score,
            'priority_override': er.priority_override,
            'priority_override_reason': er.priority_override_reason,
            'patient_condition': er.patient_condition,
            'people_affected': er.people_affected,
            'location_name': er.location_name,
            'latitude': er.latitude,
            'longitude': er.longitude,
            'contact_number': er.contact_number,
            'description': er.description,
            'evidence_notes': er.evidence_notes,
            'status': er.status,
            'status_display': er.get_status_display(),
            'is_terminal': er.status in EmergencyRequest.TERMINAL_STATUSES,
            'citizen_name': er.citizen.full_name if er.citizen else 'Guest / Unregistered Caller',
            'assigned_vehicle': {
                'id': v.id,
                'vehicle_id': v.vehicle_id,
                'type': v.get_vehicle_type_display(),
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone,
                'status': v.status,
                'live_gps_active': v.location_updated_at is not None,
                'location_accuracy_m': v.location_accuracy_m,
            } if v else None,
            'assigned_hospital': {
                'id': h.id,
                'name': h.name,
                'address': h.address,
                'phone': h.phone,
            } if h else None,
            'route': {
                'route_available': route_ok,
                'distance_km': er.selected_route_distance_km if route_ok else None,
                'eta_minutes': er.selected_route_eta_min if route_ok else None,
                'traffic_condition': er.selected_route_traffic or 'Unavailable',
            },
            'hospital_route': {
                'route_available': hosp_route_ok,
                'distance_km': er.hospital_route_distance_km if hosp_route_ok else None,
                'eta_minutes': er.hospital_route_eta_min if hosp_route_ok else None,
            },
            'assignments': [{
                'id': a.id,
                'vehicle_id': a.vehicle.vehicle_id,
                'assigned_by': a.assigned_by,
                'is_active': a.is_active,
                'assigned_at': a.assigned_at.strftime('%Y-%m-%d %H:%M:%S'),
                'released_at': a.released_at.strftime('%Y-%m-%d %H:%M:%S') if a.released_at else None,
            } for a in er.assignments.all()],
            'status_history': [{
                'id': s.id,
                'from_status': s.from_status,
                'to_status': s.to_status,
                'changed_by': s.changed_by,
                'comments': s.comments,
                'timestamp': s.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            } for s in er.status_history.order_by('timestamp')],
            'evidence_items': [serialize_evidence_item(ev) for ev in er.evidence_items.all()],
            'created_at': er.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': er.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
        })


class OperatorEmergencyTransitionView(APIView):
    """
    POST /api/operator/emergencies/<int:pk>/transition/
    Authorized Operator/Admin transitions emergency status cleanly, recording StatusHistory
    and releasing vehicles/assignments automatically upon reaching COMPLETED, RESOLVED, or CANCELLED.
    """
    ALLOWED_STATUSES = [
        'UNDER_ASSESSMENT', 'EN_ROUTE', 'ARRIVED',
        'TRANSPORTING_PATIENT', 'COMPLETED', 'RESOLVED', 'CANCELLED'
    ]

    def post(self, request, pk):
        err_resp, auth_user = require_operator_or_admin(request)
        if err_resp:
            return err_resp

        new_status = str(request.data.get('new_status') or '').strip().upper()
        comments = str(request.data.get('comments') or request.data.get('reason') or '').strip()

        if new_status not in self.ALLOWED_STATUSES:
            return Response({
                'error': f"Invalid status '{new_status}'. Allowed: {', '.join(self.ALLOWED_STATUSES)}."
            }, status=status.HTTP_400_BAD_REQUEST)

        with DISPATCH_LOCK, transaction.atomic():
            try:
                er = EmergencyRequest.objects.select_for_update(of=('self',)).select_related('assigned_vehicle').get(pk=pk)
            except EmergencyRequest.DoesNotExist:
                return Response({'error': 'Emergency request not found.'}, status=404)

            if er.status in EmergencyRequest.TERMINAL_STATUSES:
                return Response({
                    'error': f"Emergency {er.request_uid or er.id} is already closed ({er.status})."
                }, status=status.HTTP_400_BAD_REQUEST)

            actor = auth_user.get('name') or auth_user.get('email') or auth_user.get('role')
            record_status_transition(
                er, new_status,
                changed_by=f"{auth_user.get('role', 'OPERATOR').title()}: {actor}",
                comments=comments or f"Status transitioned to {new_status} by {auth_user.get('role', 'OPERATOR').title()}."
            )

        er.refresh_from_db()
        return Response({
            'message': f"Emergency {er.request_uid or er.id} transitioned to {er.get_status_display()}.",
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'status': er.status,
            'status_display': er.get_status_display(),
            'vehicle_released': er.status in EmergencyRequest.TERMINAL_STATUSES,
            'assigned_vehicle_status': er.assigned_vehicle.status if er.assigned_vehicle else None,
        })


class AdminOverviewView(APIView):
    """
    GET /api/admin/overview/
    Protected Admin governance endpoint returning fleet state, emergency records, and audit history.
    """
    def get(self, request):
        err_resp, _ = require_admin_only(request)
        if err_resp:
            return err_resp

        status_filter = str(request.query_params.get('status') or '').strip().upper()

        vehicles = EmergencyVehicle.objects.select_related('organization').all().order_by('vehicle_id')
        vehicles_data = []
        for v in vehicles:
            active_reqs = list(
                EmergencyRequest.objects.filter(assigned_vehicle=v)
                .exclude(status__in=EmergencyRequest.TERMINAL_STATUSES)
                .values('id', 'request_uid', 'status')
            )
            active_asgns_count = VehicleAssignment.objects.filter(
                vehicle=v, is_active=True
            ).exclude(emergency__status__in=EmergencyRequest.TERMINAL_STATUSES).count()

            vehicles_data.append({
                'id': v.id,
                'vehicle_id': v.vehicle_id,
                'plate_number': v.plate_number,
                'vehicle_type': v.vehicle_type,
                'type_display': v.get_vehicle_type_display(),
                'organization': v.organization.name if v.organization else 'Unassigned',
                'driver_name': v.driver_name,
                'driver_phone': v.driver_phone,
                'status': v.status,
                'latitude': v.current_lat,
                'longitude': v.current_lon,
                'location_accuracy_m': v.location_accuracy_m,
                'location_updated_at': v.location_updated_at.strftime('%Y-%m-%d %H:%M:%S') if v.location_updated_at else None,
                'live_gps_active': v.location_updated_at is not None,
                'active_emergencies': active_reqs,
                'active_assignments_count': active_asgns_count,
                'can_safely_release': (len(active_reqs) == 0 and active_asgns_count == 0),
            })

        emg_qs = EmergencyRequest.objects.select_related('assigned_vehicle', 'assigned_hospital').all().order_by('-created_at')
        if status_filter == 'ACTIVE':
            emg_qs = emg_qs.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES)
        elif status_filter and status_filter != 'ALL':
            emg_qs = emg_qs.filter(status=status_filter)

        emergencies_data = []
        for e in emg_qs[:80]:
            hosp_name = e.assigned_hospital.name if e.assigned_hospital else ''
            loc_lower = (e.location_name or '').lower()
            desc_lower = (e.description or '').lower()
            is_test_candidate = (
                hosp_name == 'E2E Test Hospital'
                or '[test]' in desc_lower
                or 'e2e' in desc_lower
                or 'smoke test' in loc_lower
            )
            emergencies_data.append({
                'id': e.id,
                'request_uid': e.request_uid or f"EMG-{e.id:04d}",
                'incident_type': e.incident_type,
                'priority': e.priority,
                'status': e.status,
                'status_display': e.get_status_display(),
                'is_terminal': e.status in EmergencyRequest.TERMINAL_STATUSES,
                'location_name': e.location_name,
                'assigned_vehicle_id': e.assigned_vehicle.vehicle_id if e.assigned_vehicle else None,
                'assigned_hospital_name': hosp_name or None,
                'contact_number': e.contact_number,
                'is_test_candidate': is_test_candidate,
                'created_at': e.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            })

        recent_audit = [{
            'id': s.id,
            'emergency_id': s.emergency_id,
            'request_uid': s.emergency.request_uid or f"EMG-{s.emergency_id:04d}",
            'from_status': s.from_status,
            'to_status': s.to_status,
            'changed_by': s.changed_by,
            'comments': s.comments,
            'timestamp': s.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
        } for s in StatusHistory.objects.select_related('emergency').order_by('-timestamp')[:25]]

        return Response({
            'fleet_summary': {
                'total_vehicles': len(vehicles_data),
                'available_vehicles': sum(1 for v in vehicles_data if v['status'] == 'AVAILABLE'),
                'busy_vehicles': sum(1 for v in vehicles_data if v['status'] == 'BUSY'),
                'offline_vehicles': sum(1 for v in vehicles_data if v['status'] == 'OFFLINE'),
                'active_emergencies': EmergencyRequest.objects.exclude(status__in=EmergencyRequest.TERMINAL_STATUSES).count(),
                'closed_emergencies': EmergencyRequest.objects.filter(status__in=EmergencyRequest.TERMINAL_STATUSES).count(),
            },
            'vehicles': vehicles_data,
            'emergencies': emergencies_data,
            'audit_history': recent_audit,
        })


class AdminCloseEmergencyView(APIView):
    """
    POST /api/admin/emergencies/<int:pk>/close/
    Protected Admin-only endpoint to safely close a single emergency (default RESOLVED),
    preserve audit trail via StatusHistory, and release assigned vehicles/assignments.
    """
    def post(self, request, pk):
        err_resp, auth_user = require_admin_only(request)
        if err_resp:
            return err_resp

        target_status = str(request.data.get('status') or 'RESOLVED').strip().upper()
        if target_status not in ('RESOLVED', 'COMPLETED', 'CANCELLED'):
            return Response({'error': 'Close status must be RESOLVED, COMPLETED, or CANCELLED.'}, status=400)

        reason = str(request.data.get('reason') or '').strip()

        with DISPATCH_LOCK, transaction.atomic():
            try:
                er = EmergencyRequest.objects.select_for_update(of=('self',)).select_related('assigned_vehicle').get(pk=pk)
            except EmergencyRequest.DoesNotExist:
                return Response({'error': 'Emergency request not found.'}, status=404)

            if er.status in EmergencyRequest.TERMINAL_STATUSES:
                return Response({'error': f"Emergency {er.request_uid or er.id} is already closed ({er.status})."}, status=409)

            admin_label = auth_user.get('email') or auth_user.get('name') or 'Admin'
            record_status_transition(
                er, target_status,
                changed_by=f"Admin: {admin_label}",
                comments=reason or f"Safely closed as {target_status} by Admin governance."
            )

        er.refresh_from_db()
        return Response({
            'message': f"Emergency {er.request_uid or er.id} safely closed as {er.status}.",
            'emergency_id': er.id,
            'request_uid': er.request_uid,
            'status': er.status,
            'assigned_vehicle_id': er.assigned_vehicle.vehicle_id if er.assigned_vehicle else None,
            'assigned_vehicle_status': er.assigned_vehicle.status if er.assigned_vehicle else None,
        })


class AdminBulkCloseTestEmergenciesView(APIView):
    """
    POST /api/admin/emergencies/bulk-close-test/
    Protected Admin-only endpoint for safe bulk closure of explicitly confirmed test emergencies.
    Never closes non-test records unless explicitly listed in confirmed_ids with confirm_test_cleanup=True,
    never deletes history, and safely releases vehicles & VehicleAssignments.
    """
    def post(self, request):
        err_resp, auth_user = require_admin_only(request)
        if err_resp:
            return err_resp

        if not bool(request.data.get('confirm_test_cleanup')):
            return Response({'error': 'Explicit confirm_test_cleanup=true confirmation is required.'}, status=400)

        emergency_ids = request.data.get('emergency_ids')
        reason = str(request.data.get('reason') or 'Bulk closure of confirmed test/demo emergencies').strip()

        if not isinstance(emergency_ids, list) or len(emergency_ids) == 0:
            return Response({'error': 'Provide a non-empty list of emergency_ids to close.'}, status=400)

        try:
            clean_ids = [int(x) for x in emergency_ids]
        except (TypeError, ValueError):
            return Response({'error': 'emergency_ids must be integer primary keys.'}, status=400)

        closed = []
        skipped = []
        admin_label = auth_user.get('email') or auth_user.get('name') or 'Admin'

        with DISPATCH_LOCK, transaction.atomic():
            reqs = list(
                EmergencyRequest.objects.select_for_update(of=('self',))
                .select_related('assigned_vehicle', 'assigned_hospital')
                .filter(pk__in=clean_ids)
                .order_by('pk')
            )
            found_ids = {r.id for r in reqs}
            for req_id in clean_ids:
                if req_id not in found_ids:
                    skipped.append({'id': req_id, 'reason': 'Not found'})

            for er in reqs:
                if er.status in EmergencyRequest.TERMINAL_STATUSES:
                    skipped.append({'id': er.id, 'request_uid': er.request_uid, 'reason': f'Already {er.status}'})
                    continue

                hosp_name = er.assigned_hospital.name if er.assigned_hospital else ''
                desc_lower = (er.description or '').lower()
                loc_lower = (er.location_name or '').lower()
                notes_lower = (er.evidence_notes or '').lower()
                is_verified_test = (
                    hosp_name == 'E2E Test Hospital'
                    or '[test]' in desc_lower
                    or 'e2e' in desc_lower
                    or 'e2e' in loc_lower
                    or '[test]' in notes_lower
                )
                if not is_verified_test and not bool(request.data.get('allow_selected_non_e2e')):
                    skipped.append({
                        'id': er.id,
                        'request_uid': er.request_uid,
                        'reason': 'Not flagged as a confirmed test record (pass allow_selected_non_e2e=true only for explicitly verified test items).'
                    })
                    continue

                record_status_transition(
                    er, 'RESOLVED',
                    changed_by=f"Admin Bulk Cleanup: {admin_label}",
                    comments=reason
                )
                closed.append({
                    'id': er.id,
                    'request_uid': er.request_uid,
                    'vehicle_id': er.assigned_vehicle.vehicle_id if er.assigned_vehicle else None,
                })

        return Response({
            'message': f"Safely closed {len(closed)} test emergency record(s) as RESOLVED.",
            'closed_count': len(closed),
            'closed': closed,
            'skipped': skipped,
        })


class AdminVehicleManageView(APIView):
    """
    POST /api/admin/vehicles/<int:pk>/status/
    Protected Admin-only vehicle management endpoint. Allows updating status (AVAILABLE/BUSY/OFFLINE)
    while strictly blocking release of vehicles tied to active non-terminal dispatches (409 Conflict).
    """
    def post(self, request, pk):
        err_resp, _ = require_admin_only(request)
        if err_resp:
            return err_resp

        try:
            vehicle = EmergencyVehicle.objects.get(pk=pk)
        except EmergencyVehicle.DoesNotExist:
            return Response({'error': 'Vehicle not found.'}, status=404)

        new_status = str(request.data.get('status') or '').strip().upper()
        if new_status not in ('AVAILABLE', 'BUSY', 'OFFLINE'):
            return Response({'error': 'Invalid status. Must be AVAILABLE, BUSY, or OFFLINE.'}, status=400)

        with DISPATCH_LOCK, transaction.atomic():
            vehicle = EmergencyVehicle.objects.select_for_update().get(pk=pk)
            if new_status in ('AVAILABLE', 'OFFLINE'):
                active_req = EmergencyRequest.objects.filter(assigned_vehicle=vehicle).exclude(
                    status__in=EmergencyRequest.TERMINAL_STATUSES
                ).first()
                active_asgn = VehicleAssignment.objects.filter(vehicle=vehicle, is_active=True).exclude(
                    emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
                ).first()
                if active_req or active_asgn:
                    active_uid = (active_req.request_uid if active_req else active_asgn.emergency.request_uid) or 'active dispatch'
                    return Response({
                        'error': f"Cannot set {vehicle.vehicle_id} to {new_status}: linked to open emergency {active_uid}. Close or reassign that emergency first."
                    }, status=status.HTTP_409_CONFLICT)

                VehicleAssignment.objects.filter(
                    vehicle=vehicle, is_active=True, emergency__status__in=EmergencyRequest.TERMINAL_STATUSES
                ).update(is_active=False, released_at=timezone.now())

            vehicle.status = new_status
            vehicle.save(update_fields=['status', 'updated_at'])

        return Response({
            'message': f"Vehicle {vehicle.vehicle_id} updated to {vehicle.status}.",
            'vehicle_id': vehicle.vehicle_id,
            'status': vehicle.status,
        })