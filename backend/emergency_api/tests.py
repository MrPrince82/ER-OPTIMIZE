import json
import os
import shutil
import tempfile
from django.contrib.auth.hashers import identify_hasher, make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from emergency_api.models import (
    EmergencyVehicle, EmergencyRequest, Hospital, Organization,
    CitizenUser, EmergencyNotification, VehicleLocationLog,
    CommonIncident, EmergencyEvidence, VehicleAssignment, StatusHistory
)
from emergency_api.views import generate_auth_token, ensure_initial_seed_data


class EROptimizeSystemTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Approved hospital organization
        self.hospital_org = Organization.objects.create(
            name='Sharda Hospital Test Center',
            org_type='HOSPITAL',
            email='test.sharda@gnoida.gov.in',
            phone='+91 120 232 1000',
            address='Knowledge Park III',
            city='Greater Noida',
            registration_number='UP-HOSP-TEST-001',
            contact_person='Dr. Test Incharge',
            verification_status='APPROVED'
        )
        self.hospital_org.set_password('testpassword')
        self.hospital_org.save()

        # Approved fire service organization
        self.fire_org = Organization.objects.create(
            name='Surajpur Fire Base',
            org_type='FIRE_SERVICE',
            email='test.fire@gnoida.gov.in',
            phone='+91 120 232 2000',
            address='Industrial Area, Surajpur',
            city='Greater Noida',
            registration_number='UP-FS-TEST-001',
            contact_person='Chief Test Fire',
            verification_status='APPROVED'
        )
        self.fire_org.set_password('testpassword')
        self.fire_org.save()

        # Approved police department organization
        self.police_org = Organization.objects.create(
            name='Knowledge Park Police Post',
            org_type='POLICE',
            email='test.police@gnoida.gov.in',
            phone='+91 120 232 3000',
            address='Knowledge Park II',
            city='Greater Noida',
            registration_number='UP-POL-TEST-001',
            contact_person='Inspector Test SHO',
            verification_status='APPROVED'
        )
        self.police_org.set_password('testpassword')
        self.police_org.save()

        # Fleet vehicles (set hashed driver PINs via set_driver_pin)
        self.amb1 = EmergencyVehicle(
            organization=self.hospital_org,
            vehicle_id='AMB-0001',
            vehicle_type='AMBULANCE',
            driver_name='Driver Alpha',
            driver_phone='+91 98765 00001',
            current_lat=28.4740,
            current_lon=77.5030,
            status='AVAILABLE'
        )
        self.amb1.set_driver_pin('7421')
        self.amb1.save()

        self.amb2 = EmergencyVehicle(
            organization=self.hospital_org,
            vehicle_id='AMB-0002',
            vehicle_type='AMBULANCE',
            driver_name='Driver Beta',
            driver_phone='+91 98765 00002',
            current_lat=28.4680,
            current_lon=77.4990,
            status='AVAILABLE'
        )
        self.amb2.set_driver_pin('8532')
        self.amb2.save()

        self.fire1 = EmergencyVehicle(
            organization=self.fire_org,
            vehicle_id='FIRE-0001',
            vehicle_type='FIRE_TRUCK',
            driver_name='Driver Fire One',
            driver_phone='+91 98765 00003',
            current_lat=28.4760,
            current_lon=77.5080,
            status='AVAILABLE'
        )
        self.fire1.set_driver_pin('9643')
        self.fire1.save()

        self.pol1 = EmergencyVehicle(
            organization=self.police_org,
            vehicle_id='POL-0001',
            vehicle_type='POLICE',
            driver_name='Officer One',
            driver_phone='+91 98765 00004',
            current_lat=28.4650,
            current_lon=77.5050,
            status='AVAILABLE'
        )
        self.pol1.set_driver_pin('1597')
        self.pol1.save()

        # Hospital Profile
        self.hospital = Hospital.objects.create(
            organization=self.hospital_org,
            name='Sharda Hospital Medical Center',
            address='Knowledge Park III, Greater Noida',
            latitude=28.4735,
            longitude=77.4830,
            phone='+91 120 111 2222',
            emergency_beds=20,
            icu_beds=5,
            has_trauma_center=True
        )

        # Citizen User
        self.citizen = CitizenUser(
            full_name='Rohan Verma',
            email='rohan.verma@example.com',
            phone='+91 98765 44332'
        )
        self.citizen.set_password('rohanPass123')
        self.citizen.save()

        # Tokens
        self.admin_token = generate_auth_token({
            'role': 'ADMIN',
            'name': 'Emergency Governance Administrator',
            'email': 'admin@gnoida.gov.in'
        })
        self.hospital_token = generate_auth_token({
            'role': 'ORGANIZATION',
            'org_id': self.hospital_org.id,
            'org_type': 'HOSPITAL',
            'name': self.hospital_org.name,
            'email': self.hospital_org.email
        })
        self.citizen_token = generate_auth_token({
            'role': 'CITIZEN',
            'user_id': self.citizen.id,
            'name': self.citizen.full_name,
            'email': self.citizen.email
        })

    # =========================================================================
    # 1. CITIZEN AUTHENTICATION, PASSWORD HASHING & OTP VERIFICATION
    # =========================================================================

    def test_citizen_registration_login_profile_and_password_hashing(self):
        """Verify citizen registration, PBKDF2 password hashing, login, and profile RBAC."""
        reg_resp = self.client.post('/api/auth/register-citizen/', {
            'full_name': 'Aarav Sharma',
            'email': 'aarav.sharma@example.com',
            'phone': '+91 98765 99887',
            'password': 'securePassword123'
        }, format='json')
        self.assertEqual(reg_resp.status_code, 201)
        self.assertEqual(reg_resp.data['role'], 'CITIZEN')
        self.assertIn('token', reg_resp.data)

        # Verify password is NOT stored as plaintext in DB
        citizen_in_db = CitizenUser.objects.get(email='aarav.sharma@example.com')
        self.assertNotEqual(citizen_in_db.password, 'securePassword123')
        self.assertTrue(citizen_in_db.password.startswith('pbkdf2_'))
        self.assertTrue(citizen_in_db.check_password('securePassword123'))

        # Login with bad password
        bad_login = self.client.post('/api/auth/login-citizen/', {
            'email': 'aarav.sharma@example.com',
            'password': 'wrongpassword'
        }, format='json')
        self.assertEqual(bad_login.status_code, 401)

        # Login with correct password
        good_login = self.client.post('/api/auth/login-citizen/', {
            'email': 'aarav.sharma@example.com',
            'password': 'securePassword123'
        }, format='json')
        self.assertEqual(good_login.status_code, 200)
        token = good_login.data['token']

        # Access profile
        prof_resp = self.client.get('/api/citizen/profile/', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(prof_resp.status_code, 200)
        self.assertEqual(prof_resp.data['citizen']['full_name'], 'Aarav Sharma')

        # Unauthenticated request fails
        client_unauth = APIClient()
        unauth_prof = client_unauth.get('/api/citizen/profile/')
        self.assertEqual(unauth_prof.status_code, 401)

    def test_citizen_otp_verification_flow(self):
        """Verify Citizen OTP dispatch and verification architecture."""
        # Request OTP
        send_resp = self.client.post('/api/auth/send-verification-otp/', {
            'type': 'PHONE'
        }, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json')
        self.assertEqual(send_resp.status_code, 200)
        self.assertIn('otp', send_resp.data)
        generated_otp = send_resp.data['otp']

        # Verify with wrong OTP
        bad_verify = self.client.post('/api/auth/verify-otp/', {
            'otp': '000000',
            'type': 'PHONE'
        }, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json')
        self.assertEqual(bad_verify.status_code, 400)

        # Verify with correct OTP
        good_verify = self.client.post('/api/auth/verify-otp/', {
            'otp': generated_otp,
            'type': 'PHONE'
        }, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json')
        self.assertEqual(good_verify.status_code, 200)
        self.assertTrue(good_verify.data['is_phone_verified'])

        self.citizen.refresh_from_db()
        self.assertTrue(self.citizen.is_phone_verified)

    # =========================================================================
    # 2. LIVE CITIZEN GPS LOCATION STREAMING
    # =========================================================================

    def test_citizen_live_location_update(self):
        """Verify live GPS coordinate updates with accuracy from browser watchPosition."""
        resp = self.client.post('/api/citizen/location/', {
            'latitude': 28.4615,
            'longitude': 77.4945,
            'accuracy': 8.5
        }, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json')
        self.assertEqual(resp.status_code, 200)

        self.citizen.refresh_from_db()
        self.assertAlmostEqual(self.citizen.latest_latitude, 28.4615, places=4)
        self.assertAlmostEqual(self.citizen.latest_longitude, 77.4945, places=4)
        self.assertEqual(self.citizen.location_accuracy_m, 8.5)
        self.assertIsNotNone(self.citizen.location_updated_at)

        # Unauthenticated rejected
        unauth = self.client.post('/api/citizen/location/', {'latitude': 28.46, 'longitude': 77.49}, format='json')
        self.assertEqual(unauth.status_code, 401)

    # =========================================================================
    # 3. EMERGENCY CREATION, AUTOMATIC DISPATCH & NOTIFICATIONS
    # =========================================================================

    def test_citizen_emergency_flow_and_auto_dispatch(self):
        """Verify citizen emergency flow: auto-assigns vehicle, creates notifications, and sets status."""
        resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37, Greater Noida',
            'contact_number': '+91 98765 43210'
        }, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json')

        self.assertEqual(resp.status_code, 201)
        data = resp.json()

        self.assertIn('assigned_vehicle', data)
        assigned_id = data['assigned_vehicle']['id']
        self.assertTrue(assigned_id.startswith('AMB-'))
        self.assertEqual(data['status_code'], 'DISPATCHED')
        self.assertEqual(data['status'], 'Dispatched')
        self.assertIn('selected_route', data)
        self.assertGreater(data['selected_route']['distance_km'], 0)
        self.assertGreater(data['selected_route']['eta_minutes'], 0)

        # Vehicle status should be changed to BUSY
        v = EmergencyVehicle.objects.get(vehicle_id=assigned_id)
        self.assertEqual(v.status, 'BUSY')

        # Check in-app notification was generated
        er = EmergencyRequest.objects.get(id=data['emergency_id'])
        self.assertTrue(er.notifications.filter(notification_type='VEHICLE_ASSIGNED').exists())

    def test_automatic_vehicle_assignment_by_type(self):
        """Verify system auto-assigns correct vehicle type: Medical->Ambulance, Fire->Fire Truck, Police->Police."""
        # Fire
        fire_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'FIRE',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Alpha 1 Commercial',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(fire_resp.status_code, 201)
        self.assertEqual(fire_resp.json()['assigned_vehicle']['type'], 'Fire Truck')

        # Police
        pol_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'POLICE',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Knowledge Park Junction',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(pol_resp.status_code, 201)
        self.assertEqual(pol_resp.json()['assigned_vehicle']['type'], 'Police Patrol')

    def test_no_vehicle_available_error_handling(self):
        """Verify system handles no vehicle available with graceful 503 and 112 guidance."""
        EmergencyVehicle.objects.filter(vehicle_type='POLICE').update(status='OFFLINE')

        resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'POLICE',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37',
            'contact_number': '+91 98765 43210'
        }, format='json')

        self.assertEqual(resp.status_code, 503)
        self.assertIn('112', resp.json()['error'])

    def test_sequential_unique_vehicle_ids(self):
        """Verify collision-free sequential unique vehicle ID generation."""
        next_amb = EmergencyVehicle.generate_next_vehicle_id('AMBULANCE')
        self.assertEqual(next_amb, 'AMB-0003')

        next_fire = EmergencyVehicle.generate_next_vehicle_id('FIRE_TRUCK')
        self.assertEqual(next_fire, 'FIRE-0002')

        next_pol = EmergencyVehicle.generate_next_vehicle_id('POLICE')
        self.assertEqual(next_pol, 'POL-0002')

    # =========================================================================
    # 4. VEHICLE LOCATION TELEMETRY & TRACKING ARCHITECTURE
    # =========================================================================

    def test_vehicle_location_telemetry_endpoint(self):
        """Verify POST /api/vehicles/<vehicle_id>/location/ updates telemetry and logs location."""
        resp = self.client.post('/api/vehicles/AMB-0001/location/', {
            'latitude': 28.4720,
            'longitude': 77.5010,
            'speed_kmh': 45.5
        }, HTTP_AUTHORIZATION=f'Bearer {self.hospital_token}', format='json')

        self.assertEqual(resp.status_code, 200)
        self.amb1.refresh_from_db()
        self.assertAlmostEqual(self.amb1.current_lat, 28.4720, places=4)
        self.assertAlmostEqual(self.amb1.current_lon, 77.5010, places=4)
        self.assertEqual(self.amb1.current_speed_kmh, 45.5)

        # Verify Location Log
        log_entry = VehicleLocationLog.objects.filter(vehicle=self.amb1).first()
        self.assertIsNotNone(log_entry)
        self.assertAlmostEqual(log_entry.latitude, 28.4720, places=4)

    def test_emergency_tracking_and_notifications_endpoint(self):
        """Verify GET /api/emergencies/<id>/tracking/ and /api/emergency/<id>/notifications/."""
        # Create emergency
        create_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Pari Chowk',
            'contact_number': '+91 98765 43210'
        }, format='json')
        er_id = create_resp.data['emergency_id']

        # Tracking endpoint
        track_resp = self.client.get(f'/api/emergencies/{er_id}/tracking/')
        self.assertEqual(track_resp.status_code, 200)
        self.assertEqual(track_resp.data['emergency_id'], er_id)
        self.assertIn('assigned_vehicle', track_resp.data)
        self.assertIn('remaining_distance_km', track_resp.data)

        # Notifications endpoint
        notif_resp = self.client.get(f'/api/emergency/{er_id}/notifications/')
        self.assertEqual(notif_resp.status_code, 200)
        self.assertGreaterEqual(len(notif_resp.data), 1)
        self.assertEqual(notif_resp.data[0]['notification_type'], 'VEHICLE_ASSIGNED')

    def test_dynamic_route_recalculation(self):
        """Verify dynamic route recalculation endpoint POST /api/emergency/<id>/recalculate-route/."""
        create_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Gamma Sector',
            'contact_number': '+91 98765 43210'
        }, format='json')
        er_id = create_resp.data['emergency_id']

        recalc_resp = self.client.post(f'/api/emergency/{er_id}/recalculate-route/', {
            'hour': 18,
            'weather': 'Rain'
        }, format='json')
        self.assertEqual(recalc_resp.status_code, 200)
        self.assertIn('is_rerouted', recalc_resp.data)
        self.assertIn('message', recalc_resp.data)

    # =========================================================================
    # 5. HOSPITAL CAPACITY MANAGEMENT
    # =========================================================================

    def test_hospital_capacity_update_and_rbac(self):
        """Verify hospital owner can update bed capacity; cross-org and citizen denied."""
        # Hospital updates own beds
        up_resp = self.client.post(
            f'/api/org/{self.hospital_org.id}/update-capacity/',
            {'emergency_beds': 35, 'icu_beds': 12},
            HTTP_AUTHORIZATION=f'Bearer {self.hospital_token}',
            format='json'
        )
        self.assertEqual(up_resp.status_code, 200)
        self.hospital.refresh_from_db()
        self.assertEqual(self.hospital.emergency_beds, 35)
        self.assertEqual(self.hospital.icu_beds, 12)

        # Citizen denied
        cit_resp = self.client.post(
            f'/api/org/{self.hospital_org.id}/update-capacity/',
            {'emergency_beds': 99},
            HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}',
            format='json'
        )
        self.assertEqual(cit_resp.status_code, 403)

    # =========================================================================
    # 6. ABSENCE OF HAZARD & WATERLOGGING ENDPOINTS (404 CHECK)
    # =========================================================================

    def test_hazard_endpoints_completely_removed_404(self):
        """Verify that all hazard & waterlogging endpoints return 404 (strictly removed)."""
        resp1 = self.client.post('/api/hazards/report/', {'hazard_type': 'POTHOLE'}, format='json')
        self.assertEqual(resp1.status_code, 404)

        resp2 = self.client.get('/api/hazards/verified/')
        self.assertEqual(resp2.status_code, 404)

        resp3 = self.client.post('/api/admin/verify-hazard/', {'hazard_id': 1}, format='json')
        self.assertEqual(resp3.status_code, 404)

    # =========================================================================
    # 7. ORGANIZATION LIFECYCLE & ADMIN GOVERNANCE
    # =========================================================================

    def test_organization_registration_and_admin_approval(self):
        """Verify organization registration lifecycle: PENDING -> Blocked Login -> Admin Approve -> Approved Login."""
        reg_resp = self.client.post('/api/auth/register-org/', {
            'name': 'Jaypee Hospital Sector 128',
            'org_type': 'HOSPITAL',
            'email': 'jaypee.test@gnoida.gov.in',
            'phone': '+91 98111 20000',
            'address': 'Sector 128',
            'city': 'Greater Noida',
            'registration_number': 'UP-HOSP-JP-999',
            'contact_person': 'Dr. Jaypee Chief',
            'password': 'secretpassword123'
        }, format='json')
        self.assertEqual(reg_resp.status_code, 201)
        self.assertEqual(reg_resp.data['verification_status'], 'PENDING')
        org_id = reg_resp.data['organization_id']

        # Blocked login while PENDING
        login_resp = self.client.post('/api/auth/login-org/', {
            'email': 'jaypee.test@gnoida.gov.in',
            'password': 'secretpassword123'
        }, format='json')
        self.assertEqual(login_resp.status_code, 403)

        # Admin approves
        admin_resp = self.client.post('/api/admin/verify-org/', {
            'organization_id': org_id,
            'action': 'APPROVE'
        }, HTTP_AUTHORIZATION=f'Bearer {self.admin_token}', format='json')
        self.assertEqual(admin_resp.status_code, 200)

        # Login allowed now
        login_success = self.client.post('/api/auth/login-org/', {
            'email': 'jaypee.test@gnoida.gov.in',
            'password': 'secretpassword123'
        }, format='json')
        self.assertEqual(login_success.status_code, 200)
        self.assertIn('token', login_success.data)

    def test_organization_rejection_and_suspension(self):
        """Verify organization rejection with reason and suspension lifecycle."""
        org = Organization.objects.create(
            name='Temporary Clinic',
            org_type='HOSPITAL',
            email='temp.clinic@example.com',
            phone='+91 120 123 4567',
            address='Sector 1',
            registration_number='UP-HOSP-TMP-01',
            contact_person='Doctor Temp',
            verification_status='PENDING'
        )
        org.set_password('pass123')
        org.save()

        # Admin rejects
        rej_resp = self.client.post('/api/admin/verify-org/', {
            'organization_id': org.id,
            'action': 'REJECT',
            'reason': 'Incomplete medical council certification.'
        }, HTTP_AUTHORIZATION=f'Bearer {self.admin_token}', format='json')
        self.assertEqual(rej_resp.status_code, 200)

        # Login returns 403 with rejection reason
        log_rej = self.client.post('/api/auth/login-org/', {
            'email': 'temp.clinic@example.com',
            'password': 'pass123'
        }, format='json')
        self.assertEqual(log_rej.status_code, 403)
        self.assertIn('Incomplete medical council certification', log_rej.data['error'])

        # Admin suspends approved org
        susp_resp = self.client.post('/api/admin/verify-org/', {
            'organization_id': self.hospital_org.id,
            'action': 'SUSPEND',
            'reason': 'Annual safety inspection pending.'
        }, HTTP_AUTHORIZATION=f'Bearer {self.admin_token}', format='json')
        self.assertEqual(susp_resp.status_code, 200)

        # Suspended org login returns 403
        log_susp = self.client.post('/api/auth/login-org/', {
            'email': self.hospital_org.email,
            'password': 'testpassword'
        }, format='json')
        self.assertEqual(log_susp.status_code, 403)

    # =========================================================================
    # 8. RBAC & CONCURRENCY
    # =========================================================================

    def test_role_access_control_citizen_denied_admin(self):
        """Verify citizen cannot access protected Admin APIs (401/403)."""
        resp = self.client.get('/api/admin/organizations/', HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}')
        self.assertEqual(resp.status_code, 403)

        unauth_resp = self.client.get('/api/admin/organizations/')
        self.assertEqual(unauth_resp.status_code, 401)

    def test_cross_organization_access_denied(self):
        """Verify Hospital cannot view or modify Police organization dashboard or fleet."""
        cross_resp = self.client.get(
            f'/api/org/{self.police_org.id}/dashboard/',
            HTTP_AUTHORIZATION=f'Bearer {self.hospital_token}'
        )
        self.assertEqual(cross_resp.status_code, 403)

        cross_add = self.client.post(
            f'/api/org/{self.police_org.id}/add-vehicle/',
            {'driver_name': 'Intruder', 'driver_phone': '+91 99999 00000', 'driver_pin': '9876'},
            HTTP_AUTHORIZATION=f'Bearer {self.hospital_token}',
            format='json'
        )
        self.assertEqual(cross_add.status_code, 403)

    def test_concurrent_emergency_requests_no_double_assignment(self):
        """Verify concurrency safety: when only 1 ambulance is available, 2 simultaneous requests cannot book the same unit."""
        self.amb2.status = 'BUSY'
        self.amb2.save()

        # Emergency 1
        req1 = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Emergency Site Alpha',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(req1.status_code, 201)
        self.assertEqual(req1.data['assigned_vehicle']['id'], 'AMB-0001')

        # Verify amb1 is now BUSY in database
        self.amb1.refresh_from_db()
        self.assertEqual(self.amb1.status, 'BUSY')

        # Emergency 2 immediately following must not double-assign amb1
        req2 = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4620,
            'longitude': 77.4950,
            'location_name': 'Emergency Site Beta',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(req2.status_code, 503)
        self.assertIn('No available emergency vehicle', req2.data['error'])

    # =========================================================================
    # 9. TRAFFIC PROVIDER HONESTY & COMPUTED METRICS
    # =========================================================================

    def test_traffic_prediction_rush_hour_vs_off_peak(self):
        """Verify OSMFreeFlowTrafficProvider reports live_traffic_available=False and deterministic free-flow estimate."""
        resp_rush = self.client.post('/api/traffic/predict/', {
            'road_type': 'primary',
            'length_km': 3.0,
            'speed_limit': 60.0,
            'hour': 9
        }, format='json')
        resp_night = self.client.post('/api/traffic/predict/', {
            'road_type': 'primary',
            'length_km': 3.0,
            'speed_limit': 60.0,
            'hour': 2
        }, format='json')

        self.assertEqual(resp_rush.status_code, 200)
        self.assertFalse(resp_rush.data['live_traffic_available'])
        self.assertEqual(resp_rush.data['traffic_level'], 'Unavailable')
        self.assertEqual(
            resp_rush.data['predicted_travel_time_min'],
            resp_night.data['predicted_travel_time_min']
        )

    def test_ml_model_metrics_endpoint(self):
        """Verify GET /api/traffic/model-metrics/ returns computed evaluation metrics."""
        resp = self.client.get('/api/traffic/model-metrics/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('r2_score', resp.data)
        self.assertIn('mae_seconds', resp.data)
        self.assertIn('rmse_seconds', resp.data)
        self.assertGreater(resp.data['r2_score'], 0.90)

    @override_settings(ADMIN_EMAIL='admin@gnoida.gov.in', ADMIN_PASSWORD='test-admin-password')
    def test_admin_authentication_flow(self):
        """Verify administrative login and protected token issuance."""
        bad = self.client.post('/api/auth/login-admin/', {
            'email': 'admin@gnoida.gov.in',
            'password': 'wrongpassword'
        }, format='json')
        self.assertEqual(bad.status_code, 401)

        good = self.client.post('/api/auth/login-admin/', {
            'email': 'admin@gnoida.gov.in',
            'password': 'test-admin-password'
        }, format='json')
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.data['role'], 'ADMIN')
        self.assertIn('token', good.data)

    def test_clinical_condition_severity_triage(self):
        """Scenario 1 & 2: Patient condition (UNCONSCIOUS) escalates severity to CRITICAL."""
        resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'patient_condition': 'UNCONSCIOUS',
            'people_affected': 2,
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Alpha 1 Commercial Belt',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['priority'], 'CRITICAL')
        self.assertGreaterEqual(resp.data['severity_score'], 5.5)
        self.assertIn('severity_factors', resp.data)

    def test_two_leg_route_generation(self):
        """Scenario 4: Two-leg route generated (Leg 1 vehicle->scene, Leg 2 scene->hospital)."""
        resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'patient_condition': 'SERIOUS_INJURY',
            'people_affected': 1,
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Knowledge Park II',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertIn('selected_route', resp.data)
        self.assertIn('hospital_route', resp.data)
        self.assertIsNotNone(resp.data['hospital_route'])
        self.assertGreater(resp.data['hospital_route']['distance_km'], 0)
        self.assertGreater(resp.data['hospital_route']['eta_minutes'], 0)
        self.assertGreater(len(resp.data['hospital_route']['coordinates']), 0)

    def test_incident_cluster_detection_and_reinforcement(self):
        """Scenario 7, 8, 9: Proximity clustering for calls within 400m and operator multi-unit dispatch."""
        # Call 1
        resp1 = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'patient_condition': 'SERIOUS_INJURY',
            'people_affected': 2,
            'latitude': 28.4650,
            'longitude': 77.4980,
            'location_name': 'Pari Chowk Junction A',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(resp1.status_code, 201)

        # Call 2 within 100m
        resp2 = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'patient_condition': 'UNCONSCIOUS',
            'people_affected': 2,
            'latitude': 28.4655,
            'longitude': 77.4985,
            'location_name': 'Pari Chowk Junction B',
            'contact_number': '+91 98765 43211'
        }, format='json')
        self.assertEqual(resp2.status_code, 201)
        self.assertIsNotNone(resp2.data.get('incident_cluster'))

        # Operator views cluster
        admin_token = generate_auth_token({'role': 'ADMIN', 'email': 'admin@gnoida.gov.in'})
        c_resp = self.client.get('/api/operator/incident-clusters/', HTTP_AUTHORIZATION=f'Bearer {admin_token}')
        self.assertEqual(c_resp.status_code, 200)
        self.assertGreaterEqual(len(c_resp.data), 1)

        cluster_id = c_resp.data[0]['id']
        # Operator verifies cluster
        v_resp = self.client.post('/api/operator/cluster-action/', {
            'cluster_id': cluster_id,
            'action': 'VERIFY',
            'notes': 'Verified major multi-vehicle pileup'
        }, HTTP_AUTHORIZATION=f'Bearer {admin_token}', format='json')
        self.assertEqual(v_resp.status_code, 200)
        self.assertTrue(v_resp.data['is_verified'])

    def test_operator_priority_override_and_reassignment(self):
        """Scenario 6, 9: Operator priority override with mandatory reason and vehicle reassignment."""
        req = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='LOW',
            auto_severity_score=1.8,
            latitude=28.4615,
            longitude=77.4945,
            location_name='Test Sector 37'
        )
        admin_token = generate_auth_token({'role': 'ADMIN', 'email': 'admin@gnoida.gov.in'})

        # Priority override without reason rejected (400)
        bad_override = self.client.post('/api/operator/override-priority/', {
            'emergency_id': req.id,
            'new_priority': 'CRITICAL',
            'override_reason': ''
        }, HTTP_AUTHORIZATION=f'Bearer {admin_token}', format='json')
        self.assertEqual(bad_override.status_code, 400)

        # Priority override with reason accepted
        good_override = self.client.post('/api/operator/override-priority/', {
            'emergency_id': req.id,
            'new_priority': 'CRITICAL',
            'override_reason': 'Patient condition rapidly deteriorating to respiratory failure'
        }, HTTP_AUTHORIZATION=f'Bearer {admin_token}', format='json')
        self.assertEqual(good_override.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.priority, 'CRITICAL')
        self.assertEqual(req.priority_override, 'CRITICAL')

        # Reassignment to an available ambulance
        reassign_resp = self.client.post('/api/operator/reassign-vehicle/', {
            'emergency_id': req.id,
            'vehicle_id': self.amb1.vehicle_id,
            'reason': 'Fastest unit rerouted'
        }, HTTP_AUTHORIZATION=f'Bearer {admin_token}', format='json')
        self.assertEqual(reassign_resp.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.assigned_vehicle_id, self.amb1.id)

    def test_driver_portal_workflow_and_lifecycle(self):
        """Scenario 10: Driver authentication, dispatch query, and status update progression."""
        # Create request assigned to amb1
        req = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Gamma II Market',
            status='DISPATCHED',
            assigned_vehicle=self.amb1
        )
        self.amb1.status = 'BUSY'
        self.amb1.save()

        # Driver login with hashed PIN
        login_resp = self.client.post('/api/driver/login/', {
            'vehicle_id': self.amb1.vehicle_id,
            'pin': '7421'
        }, format='json')
        self.assertEqual(login_resp.status_code, 200)
        self.assertNotIn('driver_pin', login_resp.data)
        self.assertNotIn('driver_pin', login_resp.data.get('driver', {}))
        driver_token = login_resp.data['token']

        # Driver queries active dispatch
        disp_resp = self.client.get(f'/api/driver/my-dispatch/?vehicle_id={self.amb1.vehicle_id}', HTTP_AUTHORIZATION=f'Bearer {driver_token}')
        self.assertEqual(disp_resp.status_code, 200)
        self.assertTrue(disp_resp.data['has_active_dispatch'])
        self.assertEqual(disp_resp.data['emergency']['id'], req.id)

        # Driver updates status: ARRIVED
        step1 = self.client.post('/api/driver/update-status/', {
            'emergency_id': req.id,
            'new_status': 'ARRIVED'
        }, HTTP_AUTHORIZATION=f'Bearer {driver_token}', format='json')
        self.assertEqual(step1.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, 'ARRIVED')

        # Driver updates status: TRANSPORTING_PATIENT
        step2 = self.client.post('/api/driver/update-status/', {
            'emergency_id': req.id,
            'new_status': 'TRANSPORTING_PATIENT'
        }, HTTP_AUTHORIZATION=f'Bearer {driver_token}', format='json')
        self.assertEqual(step2.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, 'TRANSPORTING_PATIENT')

        # Driver marks COMPLETED -> vehicle freed to AVAILABLE
        step3 = self.client.post('/api/driver/update-status/', {
            'emergency_id': req.id,
            'new_status': 'COMPLETED'
        }, HTTP_AUTHORIZATION=f'Bearer {driver_token}', format='json')
        self.assertEqual(step3.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, 'COMPLETED')
        self.amb1.refresh_from_db()
        self.assertEqual(self.amb1.status, 'AVAILABLE')

    def test_citizen_my_requests_access_control(self):
        """Scenario 15: Citizen my-requests endpoint security and user privacy."""
        cit1 = CitizenUser.objects.create(full_name='Citizen One', email='c1@example.com', phone='+91 99999 11111')
        cit2 = CitizenUser.objects.create(full_name='Citizen Two', email='c2@example.com', phone='+91 99999 22222')

        r1 = EmergencyRequest.objects.create(citizen=cit1, incident_type='MEDICAL', latitude=28.46, longitude=77.49)
        r2 = EmergencyRequest.objects.create(citizen=cit2, incident_type='FIRE', latitude=28.47, longitude=77.50)

        t1 = generate_auth_token({'role': 'CITIZEN', 'user_id': cit1.id})
        t2 = generate_auth_token({'role': 'CITIZEN', 'user_id': cit2.id})

        resp1 = self.client.get('/api/citizen/my-requests/', HTTP_AUTHORIZATION=f'Bearer {t1}')
        self.assertEqual(resp1.status_code, 200)
        ids1 = [item['id'] for item in resp1.data]
        self.assertIn(r1.id, ids1)
        self.assertNotIn(r2.id, ids1)

        resp2 = self.client.get('/api/citizen/my-requests/', HTTP_AUTHORIZATION=f'Bearer {t2}')
        self.assertEqual(resp2.status_code, 200)
        ids2 = [item['id'] for item in resp2.data]
        self.assertIn(r2.id, ids2)
        self.assertNotIn(r1.id, ids2)


TEST_MEDIA_DIR = tempfile.mkdtemp(prefix='er_opt_test_media_')


@override_settings(MEDIA_ROOT=TEST_MEDIA_DIR)
class EvidenceUploadAndCommonIncidentTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA_DIR, ignore_errors=True)

    def setUp(self):
        self.client = APIClient()

        self.hosp_org = Organization.objects.create(
            name='Test Trauma Hospital',
            org_type='HOSPITAL',
            email='hosp.ev@gnoida.gov.in',
            phone='+91 120 555 0001',
            address='Knowledge Park III',
            registration_number='UP-HOSP-EV-01',
            contact_person='Dr. Evidence',
            verification_status='APPROVED'
        )
        self.fire_org = Organization.objects.create(
            name='Test Fire Dept',
            org_type='FIRE_SERVICE',
            email='fire.ev@gnoida.gov.in',
            phone='+91 120 555 0002',
            address='Surajpur',
            registration_number='UP-FIRE-EV-01',
            contact_person='Chief Fire',
            verification_status='APPROVED'
        )
        self.pol_org = Organization.objects.create(
            name='Test Police Dept',
            org_type='POLICE',
            email='pol.ev@gnoida.gov.in',
            phone='+91 120 555 0003',
            address='Sector 37',
            registration_number='UP-POL-EV-01',
            contact_person='Inspector Pol',
            verification_status='APPROVED'
        )

        for idx in range(1, 5):
            EmergencyVehicle.objects.create(
                organization=self.hosp_org,
                vehicle_id=f'AMB-EV-{idx:02d}',
                vehicle_type='AMBULANCE',
                driver_name=f'Amb Driver {idx}',
                driver_phone=f'+91 98000 0000{idx}',
                current_lat=28.4700,
                current_lon=77.5000,
                status='AVAILABLE'
            )
        EmergencyVehicle.objects.create(
            organization=self.fire_org,
            vehicle_id='FIRE-EV-01',
            vehicle_type='FIRE_TRUCK',
            driver_name='Fire Driver',
            driver_phone='+91 98000 10001',
            current_lat=28.4720,
            current_lon=77.5010,
            status='AVAILABLE'
        )
        EmergencyVehicle.objects.create(
            organization=self.pol_org,
            vehicle_id='POL-EV-01',
            vehicle_type='POLICE',
            driver_name='Pol Driver',
            driver_phone='+91 98000 20001',
            current_lat=28.4690,
            current_lon=77.4990,
            status='AVAILABLE'
        )
        Hospital.objects.create(
            organization=self.hosp_org,
            name='Test Trauma Hospital',
            address='Knowledge Park III',
            latitude=28.4735,
            longitude=77.4830,
            phone='+91 120 111 2222',
            emergency_beds=20,
            icu_beds=8,
            has_trauma_center=True
        )

        self.users = []
        self.user_tokens = []
        for idx in range(1, 4):
            u = CitizenUser(
                full_name=f'Reporter User {idx}',
                email=f'reporter{idx}@example.com',
                phone=f'+91 99111 0000{idx}'
            )
            u.set_password('secret123')
            u.save()
            self.users.append(u)
            self.user_tokens.append(generate_auth_token({
                'role': 'CITIZEN',
                'user_id': u.id,
                'name': u.full_name,
                'email': u.email
            }))

        self.admin_token = generate_auth_token({
            'role': 'ADMIN',
            'name': 'Operator Authority',
            'email': 'admin@gnoida.gov.in'
        })

    def _make_jpg(self, name='photo.jpg'):
        return SimpleUploadedFile(name, b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9', content_type='image/jpeg')

    def _make_png(self, name='scene.png'):
        return SimpleUploadedFile(name, b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00', content_type='image/png')

    def _make_mp4(self, name='clip.mp4'):
        return SimpleUploadedFile(name, b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x08mdat', content_type='video/mp4')

    def test_1_user_submits_emergency_with_two_images(self):
        """Scenario 1: One user submits an emergency with 2 images."""
        resp = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'ACCIDENT',
                'patient_condition': 'SERIOUS_INJURY',
                'people_affected': '2',
                'latitude': '28.4615',
                'longitude': '77.4945',
                'location_name': 'Sector 37 Crossing',
                'description': 'Two car collision near crossing',
                'contact_number': '+91 99111 00001',
                'evidence_files': [self._make_jpg('crash1.jpg'), self._make_png('crash2.png')]
            },
            HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[0]}',
            format='multipart'
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(len(data['uploaded_evidence']), 2)
        er = EmergencyRequest.objects.get(pk=data['emergency_id'])
        self.assertEqual(er.evidence_items.count(), 2)
        for ev in er.evidence_items.all():
            self.assertEqual(ev.uploaded_by_id, self.users[0].id)
            self.assertEqual(ev.media_type, 'IMAGE')
            self.assertTrue(ev.file.storage.exists(ev.file.name))

        # Owner can download own evidence, unrelated citizen receives 403, unauthenticated receives 401
        ev_id = data['uploaded_evidence'][0]['id']
        self.assertEqual(self.client.get(f'/api/evidence/{ev_id}/file/').status_code, 401)
        self.assertEqual(
            self.client.get(f'/api/evidence/{ev_id}/file/', HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[1]}').status_code,
            403
        )
        owner_dl = self.client.get(f'/api/evidence/{ev_id}/file/', HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[0]}')
        self.assertEqual(owner_dl.status_code, 200)

    def test_2_user_submits_emergency_with_video(self):
        """Scenario 2: One user submits an emergency with a video."""
        resp = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'FIRE',
                'people_affected': '1',
                'latitude': '28.4630',
                'longitude': '77.4960',
                'location_name': 'Knowledge Park Market',
                'description': 'Smoke from warehouse roof',
                'evidence_files': [self._make_mp4('fire_smoke.mp4')]
            },
            HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[0]}',
            format='multipart'
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(len(data['uploaded_evidence']), 1)
        self.assertEqual(data['uploaded_evidence'][0]['media_type'], 'VIDEO')
        self.assertEqual(data['uploaded_evidence'][0]['mime_type'], 'video/mp4')

    def test_3_4_5_9_three_users_same_location_grouping_gallery_and_intact_reports(self):
        """Scenarios 3, 4, 5, 9: Three users report from ~same location (<=100m), grouped into one CommonIncident, gallery shows all media, original reports remain intact."""
        r1 = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'ACCIDENT',
                'patient_condition': 'SERIOUS_INJURY',
                'people_affected': '1',
                'latitude': '28.46500',
                'longitude': '77.49800',
                'location_name': 'Pari Chowk Roundabout',
                'description': 'Multi-vehicle collision near roundabout',
                'evidence_notes': 'Front car damaged',
                'contact_number': '+91 99111 00001',
                'evidence_files': [self._make_jpg('user1_front.jpg')]
            },
            HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[0]}',
            format='multipart'
        )
        self.assertEqual(r1.status_code, 201)

        # User 2 ~35m away
        r2 = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'ACCIDENT',
                'patient_condition': 'UNCONSCIOUS',
                'people_affected': '2',
                'latitude': '28.46525',
                'longitude': '77.49820',
                'location_name': 'Pari Chowk Bus Stop',
                'description': 'Two people trapped in car after crash',
                'evidence_notes': 'Need ambulance urgently',
                'contact_number': '+91 99111 00002',
                'evidence_files': [self._make_png('user2_scene.png')]
            },
            HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[1]}',
            format='multipart'
        )
        self.assertEqual(r2.status_code, 201)
        self.assertIsNotNone(r2.json().get('common_incident'))
        inc_pk = r2.json()['common_incident']['id']

        # User 3 ~50m away with video
        r3 = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'ACCIDENT',
                'patient_condition': 'MINOR_INJURY',
                'people_affected': '1',
                'latitude': '28.46480',
                'longitude': '77.49830',
                'location_name': 'Pari Chowk Gate',
                'description': 'Road collision blocking lane',
                'contact_number': '+91 99111 00003',
                'evidence_files': [self._make_mp4('user3_clip.mp4')]
            },
            HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[2]}',
            format='multipart'
        )
        self.assertEqual(r3.status_code, 201)
        self.assertEqual(r3.json()['common_incident']['id'], inc_pk)
        self.assertEqual(r3.json()['common_incident']['report_count'], 3)

        # Verify all 3 original EmergencyRequest records remain intact and distinct
        req1 = EmergencyRequest.objects.get(pk=r1.json()['emergency_id'])
        req2 = EmergencyRequest.objects.get(pk=r2.json()['emergency_id'])
        req3 = EmergencyRequest.objects.get(pk=r3.json()['emergency_id'])
        self.assertEqual(req1.common_incident_id, inc_pk)
        self.assertEqual(req2.common_incident_id, inc_pk)
        self.assertEqual(req3.common_incident_id, inc_pk)
        self.assertEqual(req1.description, 'Multi-vehicle collision near roundabout')
        self.assertEqual(req2.description, 'Two people trapped in car after crash')
        self.assertEqual(req3.description, 'Road collision blocking lane')
        self.assertEqual(req1.citizen_id, self.users[0].id)
        self.assertEqual(req2.citizen_id, self.users[1].id)
        self.assertEqual(req3.citizen_id, self.users[2].id)

        # Citizen cannot access Operator Common Incident Gallery (403); unauthenticated (401)
        self.assertEqual(self.client.get(f'/api/operator/common-incidents/{inc_pk}/').status_code, 401)
        self.assertEqual(
            self.client.get(f'/api/operator/common-incidents/{inc_pk}/', HTTP_AUTHORIZATION=f'Bearer {self.user_tokens[0]}').status_code,
            403
        )

        # Operator opens Common Incident Gallery and sees all 3 reports + all 3 evidence files
        gal = self.client.get(f'/api/operator/common-incidents/{inc_pk}/', HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
        self.assertEqual(gal.status_code, 200)
        gal_data = gal.json()
        self.assertEqual(gal_data['report_count'], 3)
        self.assertEqual(gal_data['evidence_count'], 3)
        self.assertEqual(gal_data['image_count'], 2)
        self.assertEqual(gal_data['video_count'], 1)
        filenames = {e['original_filename'] for e in gal_data['all_evidence']}
        self.assertEqual(filenames, {'user1_front.jpg', 'user2_scene.png', 'user3_clip.mp4'})

        # Operator can view/download every evidence item via protected endpoint
        for item in gal_data['all_evidence']:
            dl = self.client.get(item['download_url'], HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
            self.assertEqual(dl.status_code, 200)

    def test_6_different_location_and_unrelated_emergencies_not_grouped(self):
        """Scenario 6: Far report (>100m) AND close unrelated emergencies are NOT grouped."""
        # Base accident at Sector 37
        r_base = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'patient_condition': 'SERIOUS_INJURY',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37 Road',
            'description': 'Bike crash on main road',
            'contact_number': '+91 99111 00001'
        }, format='json')
        self.assertEqual(r_base.status_code, 201)

        # Far accident (~1.5km away) -> NOT grouped
        r_far = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'patient_condition': 'SERIOUS_INJURY',
            'latitude': 28.4750,
            'longitude': 77.5050,
            'location_name': 'Alpha 1 Crossing',
            'description': 'Car crash at Alpha 1',
            'contact_number': '+91 99111 00002'
        }, format='json')
        self.assertEqual(r_far.status_code, 201)
        self.assertIsNone(r_far.json().get('common_incident'))

        # Unrelated CRIME at exact same coordinates (0m away) -> NOT grouped
        r_crime = self.client.post('/api/emergency/request/', {
            'emergency_type': 'CRIME',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37 ATM',
            'description': 'Robbery near ATM booth',
            'contact_number': '+91 99111 00003'
        }, format='json')
        self.assertEqual(r_crime.status_code, 201)
        self.assertIsNone(r_crime.json().get('common_incident'))

        # Unrelated clinical cardiac arrest MEDICAL at exact same coordinates -> NOT grouped with ACCIDENT crash
        r_cardiac = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'patient_condition': 'UNCONSCIOUS',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37 Flat 204',
            'description': 'Elderly man having cardiac arrest chest pain inside flat 204',
            'contact_number': '+91 99111 00001'
        }, format='json')
        self.assertEqual(r_cardiac.status_code, 201)
        self.assertIsNone(r_cardiac.json().get('common_incident'))
        self.assertEqual(CommonIncident.objects.count(), 0)

    def test_7_operator_confirm_update_separate_and_reject_common_incident(self):
        """Scenario 7 & 9: Operator confirms, updates info, separates a report, and rejects without losing individual reports."""
        ids = []
        for idx in range(3):
            res = self.client.post('/api/emergency/request/', {
                'emergency_type': 'ACCIDENT',
                'patient_condition': 'SERIOUS_INJURY',
                'latitude': 28.4680 + idx * 0.0001,
                'longitude': 77.4990,
                'location_name': f'KP2 Spot {idx + 1}',
                'description': f'Highway crash report {idx + 1}',
                'contact_number': f'+91 99111 0000{idx + 1}'
            }, format='json')
            self.assertEqual(res.status_code, 201)
            ids.append(res.json()['emergency_id'])

        inc = CommonIncident.objects.first()
        self.assertIsNotNone(inc)
        self.assertEqual(inc.emergency_requests.count(), 3)

        # Operator confirms common incident
        c_resp = self.client.post(
            f'/api/operator/common-incidents/{inc.id}/action/',
            {'action': 'CONFIRM', 'operator_notes': 'Confirmed multi-caller highway accident'},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(c_resp.status_code, 200)
        self.assertEqual(c_resp.json()['status'], 'CONFIRMED')

        # Operator updates incident metadata -> original reports remain untouched
        u_resp = self.client.post(
            f'/api/operator/common-incidents/{inc.id}/action/',
            {'action': 'UPDATE_INFO', 'location_name': 'KP2 Expressway Corridor', 'severity': 'CRITICAL'},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(u_resp.status_code, 200)
        self.assertEqual(u_resp.json()['location_name'], 'KP2 Expressway Corridor')
        self.assertEqual(EmergencyRequest.objects.get(pk=ids[0]).location_name, 'KP2 Spot 1')

        # Operator separates report 3 -> 2 remain in group, report 3 preserved & excluded from re-grouping
        s_resp = self.client.post(
            f'/api/operator/common-incidents/{inc.id}/action/',
            {'action': 'SEPARATE_REPORT', 'emergency_id': ids[2]},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(s_resp.status_code, 200)
        self.assertEqual(s_resp.json()['report_count'], 2)
        req3 = EmergencyRequest.objects.get(pk=ids[2])
        self.assertIsNone(req3.common_incident)
        self.assertIn(inc.id, req3.excluded_common_incidents)

        # Operator rejects entire remaining group -> both original reports preserved
        rej_resp = self.client.post(
            f'/api/operator/common-incidents/{inc.id}/action/',
            {'action': 'REJECT', 'operator_notes': 'Separate minor incidents'},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(rej_resp.status_code, 200)
        self.assertEqual(rej_resp.json()['status'], 'REJECTED')
        for emg_id in ids:
            self.assertTrue(EmergencyRequest.objects.filter(pk=emg_id).exists())

    def test_8_invalid_and_oversized_evidence_files_rejected(self):
        """Scenario 8: Invalid file types, spoofed headers, and oversized files are rejected with 400."""
        # 1. Invalid extension (.exe / .txt)
        bad_ext = SimpleUploadedFile('malware.exe', b'MZ\x90\x00', content_type='application/octet-stream')
        r_ext = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'MEDICAL',
                'latitude': '28.4615',
                'longitude': '77.4945',
                'location_name': 'Sector 37',
                'contact_number': '+91 99111 00001',
                'evidence_files': [bad_ext]
            },
            format='multipart'
        )
        self.assertEqual(r_ext.status_code, 400)
        self.assertIn('Unsupported file type', r_ext.json()['error'])

        # 2. Spoofed .jpg containing plain text
        fake_jpg = SimpleUploadedFile('fake.jpg', b'not a real jpeg image', content_type='image/jpeg')
        r_fake = self.client.post(
            '/api/emergency/request/',
            {
                'emergency_type': 'MEDICAL',
                'latitude': '28.4615',
                'longitude': '77.4945',
                'location_name': 'Sector 37',
                'contact_number': '+91 99111 00001',
                'evidence_files': [fake_jpg]
            },
            format='multipart'
        )
        self.assertEqual(r_fake.status_code, 400)
        self.assertIn('failed content validation', r_fake.json()['error'])

        # 3. Oversized image (> 10 MB limit, or override small limit)
        with override_settings(EVIDENCE_MAX_IMAGE_SIZE_BYTES=1024):
            oversized = SimpleUploadedFile(
                'big.jpg',
                b'\xff\xd8\xff\xe0' + (b'A' * 2048),
                content_type='image/jpeg'
            )
            r_big = self.client.post(
                '/api/emergency/request/',
                {
                    'emergency_type': 'MEDICAL',
                    'latitude': '28.4615',
                    'longitude': '77.4945',
                    'location_name': 'Sector 37',
                    'contact_number': '+91 99111 00001',
                    'evidence_files': [oversized]
                },
                format='multipart'
            )
            self.assertEqual(r_big.status_code, 400)
            self.assertIn('exceeds', r_big.json()['error'])

        # Confirm zero evidence records were created by rejected uploads
        self.assertEqual(EmergencyEvidence.objects.count(), 0)


class IndianMobileValidationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hosp_org = Organization.objects.create(
            name='Validation Test Hospital',
            org_type='HOSPITAL',
            email='val.hosp@gnoida.gov.in',
            phone='+919811100001',
            address='Knowledge Park I',
            registration_number='UP-HOSP-VAL-01',
            contact_person='Dr. Val',
            verification_status='APPROVED'
        )
        EmergencyVehicle.objects.create(
            organization=self.hosp_org,
            vehicle_id='AMB-VAL-01',
            vehicle_type='AMBULANCE',
            driver_name='Driver Val',
            driver_phone='+919811100002',
            current_lat=28.4700,
            current_lon=77.5000,
            status='AVAILABLE'
        )
        Hospital.objects.create(
            organization=self.hosp_org,
            name='Validation Test Hospital',
            address='Knowledge Park I',
            latitude=28.4735,
            longitude=77.4830,
            phone='+919811100001',
            emergency_beds=10,
            icu_beds=4
        )
        self.org_token = generate_auth_token({
            'role': 'ORGANIZATION',
            'org_id': self.hosp_org.id,
            'org_type': 'HOSPITAL',
            'name': self.hosp_org.name,
            'email': self.hosp_org.email
        })

    def test_valid_indian_mobile_prefixes_6_7_8_9_and_e164_normalization(self):
        """Valid 10-digit numbers starting with 6, 7, 8, 9 normalize to +91XXXXXXXXXX in DB and API."""
        # Prefix 6 -> Citizen Registration
        r6 = self.client.post('/api/auth/register-citizen/', {
            'full_name': 'User Six',
            'email': 'u6@example.com',
            'phone': '+91 61234 56789',
            'password': 'password123'
        }, format='json')
        self.assertEqual(r6.status_code, 201)
        self.assertEqual(r6.data['user']['phone'], '+916123456789')
        cit = CitizenUser.objects.get(email='u6@example.com')
        self.assertEqual(cit.phone, '+916123456789')
        cit_token = r6.data['token']

        # Prefix 7 -> Citizen Profile Update
        r7 = self.client.put('/api/citizen/profile/', {
            'full_name': 'User Seven',
            'phone': '+91 70123 45678'
        }, HTTP_AUTHORIZATION=f'Bearer {cit_token}', format='json')
        self.assertEqual(r7.status_code, 200)
        self.assertEqual(r7.data['citizen']['phone'], '+917012345678')
        cit.refresh_from_db()
        self.assertEqual(cit.phone, '+917012345678')

        # Prefix 8 -> Organization Registration
        r8 = self.client.post('/api/auth/register-org/', {
            'name': 'Org Eight Clinic',
            'org_type': 'HOSPITAL',
            'email': 'org8@example.com',
            'phone': '+91 81234 56789',
            'address': 'Sector 18',
            'registration_number': 'UP-VAL-888',
            'contact_person': 'Dr. Eight',
            'password': 'password123'
        }, format='json')
        self.assertEqual(r8.status_code, 201)
        self.assertEqual(Organization.objects.get(email='org8@example.com').phone, '+918123456789')

        # Prefix 9 -> Emergency Request + Driver Registration
        r9_emg = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37',
            'contact_number': '+91 98765 43210'
        }, format='json')
        self.assertEqual(r9_emg.status_code, 201)
        emg = EmergencyRequest.objects.get(pk=r9_emg.data['emergency_id'])
        self.assertEqual(emg.contact_number, '+919876543210')

        r9_drv = self.client.post(
            f'/api/org/{self.hosp_org.id}/add-vehicle/',
            {'driver_name': 'Driver Nine', 'driver_phone': '+91 99887 76655', 'plate_number': 'UP 16 AB 9999', 'driver_pin': '5678'},
            HTTP_AUTHORIZATION=f'Bearer {self.org_token}',
            format='json'
        )
        self.assertEqual(r9_drv.status_code, 201)
        self.assertEqual(r9_drv.data['vehicle']['driver_phone'], '+919988776655')
        self.assertNotIn('driver_pin', r9_drv.data['vehicle'])

    def test_invalid_indian_mobile_formats_rejected_across_all_endpoints(self):
        """Reject starting with 1/5/0, landlines, short/long lengths, letters, special chars, wrong CC, empty."""
        cit_reg = self.client.post('/api/auth/register-citizen/', {
            'full_name': 'Valid Citizen',
            'email': 'valid.cit@example.com',
            'phone': '+91 9876543210',
            'password': 'password123'
        }, format='json')
        cit_token = cit_reg.data['token']

        invalid_samples = [
            '+91 1234567890',    # starts with 1
            '+91 5123456789',    # starts with 5
            '+91 0987654321',    # starts with 0
            '+91 120 232 1000',  # landline
            '+91 987654321',     # 9 digits
            '+91 98765432100',   # 11 digits
            '+91 ABCDE12345',    # alphabetic
            '+91 98765@4321',    # special chars
            '+1 9876543210',     # non-India country code
            '',                  # empty
        ]

        for bad in invalid_samples:
            # 1. Citizen registration
            res_reg = self.client.post('/api/auth/register-citizen/', {
                'full_name': 'Bad Citizen',
                'email': f'bad_{len(bad)}@example.com',
                'phone': bad,
                'password': 'password123'
            }, format='json')
            self.assertEqual(res_reg.status_code, 400, f"Citizen register failed to reject {bad!r}")

            # 2. Citizen profile update
            res_prof = self.client.put('/api/citizen/profile/', {
                'phone': bad
            }, HTTP_AUTHORIZATION=f'Bearer {cit_token}', format='json')
            self.assertEqual(res_prof.status_code, 400, f"Profile update failed to reject {bad!r}")

            # 3. Emergency request
            res_emg = self.client.post('/api/emergency/request/', {
                'emergency_type': 'MEDICAL',
                'latitude': 28.4615,
                'longitude': 77.4945,
                'location_name': 'Sector 37',
                'contact_number': bad
            }, format='json')
            self.assertEqual(res_emg.status_code, 400, f"Emergency create failed to reject {bad!r}")

            # 4. Organization registration
            res_org = self.client.post('/api/auth/register-org/', {
                'name': 'Bad Org',
                'org_type': 'HOSPITAL',
                'email': 'badorg@example.com',
                'phone': bad,
                'address': 'Sector 1',
                'registration_number': 'UP-BAD-01',
                'contact_person': 'Dr. Bad',
                'password': 'password123'
            }, format='json')
            self.assertEqual(res_org.status_code, 400, f"Org register failed to reject {bad!r}")

            # 5. Driver registration
            res_drv = self.client.post(
                f'/api/org/{self.hosp_org.id}/add-vehicle/',
                {'driver_name': 'Bad Driver', 'driver_phone': bad, 'driver_pin': '5678'},
                HTTP_AUTHORIZATION=f'Bearer {self.org_token}',
                format='json'
            )
            self.assertEqual(res_drv.status_code, 400, f"Add vehicle failed to reject {bad!r}")


@override_settings(MEDIA_ROOT=TEST_MEDIA_DIR)
class MandatoryEvidenceForMultipleInjuredTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.hosp_org = Organization.objects.create(
            name='Injured Test Hospital',
            org_type='HOSPITAL',
            email='inj.hosp@gnoida.gov.in',
            phone='+919811100010',
            address='Knowledge Park III',
            registration_number='UP-HOSP-INJ-01',
            contact_person='Dr. Inj',
            verification_status='APPROVED'
        )
        for idx in range(1, 6):
            EmergencyVehicle.objects.create(
                organization=self.hosp_org,
                vehicle_id=f'AMB-INJ-{idx:02d}',
                vehicle_type='AMBULANCE',
                driver_name=f'Driver Inj {idx}',
                driver_phone=f'+91981110001{idx}',
                current_lat=28.4700,
                current_lon=77.5000,
                status='AVAILABLE'
            )
        Hospital.objects.create(
            organization=self.hosp_org,
            name='Injured Test Hospital',
            address='Knowledge Park III',
            latitude=28.4735,
            longitude=77.4830,
            phone='+919811100010',
            emergency_beds=15,
            icu_beds=5
        )

    def _make_jpg(self, name='injured.jpg'):
        return SimpleUploadedFile(name, b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9', content_type='image/jpeg')

    def _make_png(self, name='injured2.png'):
        return SimpleUploadedFile(name, b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00', content_type='image/png')

    def _make_mp4(self, name='injured.mp4'):
        return SimpleUploadedFile(name, b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x08mdat', content_type='video/mp4')

    def test_0_1_2_injured_without_evidence_allowed(self):
        """Cases 1 & 2: 0, 1, or 2 injured people without evidence are allowed."""
        for count in (0, 1, 2):
            resp = self.client.post('/api/emergency/request/', {
                'emergency_type': 'ACCIDENT',
                'injured_people_count': count,
                'latitude': 28.4615,
                'longitude': 77.4945,
                'location_name': f'Sector 37 ({count} injured)',
                'contact_number': '+919876543210'
            }, format='json')
            self.assertEqual(resp.status_code, 201, f"Expected 201 for {count} injured without evidence")
            er = EmergencyRequest.objects.get(pk=resp.data['emergency_id'])
            self.assertEqual(er.people_affected, count)

    def test_3_injured_without_evidence_rejected_via_multipart_and_direct_json_api(self):
        """Cases 3 & 8: 3 injured people without evidence rejected via both multipart and direct JSON API."""
        # Case 3: multipart without files
        r_multi = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'people_affected': '3',
            'latitude': '28.4615',
            'longitude': '77.4945',
            'location_name': 'Sector 37',
            'contact_number': '+919876543210'
        }, format='multipart')
        self.assertEqual(r_multi.status_code, 400)
        self.assertIn('more than 2 injured people', r_multi.json()['error'])

        # Case 8: direct JSON API request with 3 injured people and no evidence
        r_json = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'injured_people_count': 3,
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37',
            'contact_number': '+919876543210'
        }, format='json')
        self.assertEqual(r_json.status_code, 400)
        self.assertIn('more than 2 injured people', r_json.json()['error'])

        # Negative injured count also rejected
        r_neg = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'injured_people_count': -1,
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37',
            'contact_number': '+919876543210'
        }, format='json')
        self.assertEqual(r_neg.status_code, 400)

    def test_3_and_4_injured_with_image_video_or_multiple_images_allowed(self):
        """Cases 4, 5, 6: 3+ injured allowed with 1 image, 1 video, or multiple images."""
        # Case 4: 3 injured with 1 image
        r_img = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'people_affected': '3',
            'latitude': '28.4615',
            'longitude': '77.4945',
            'location_name': 'Sector 37',
            'contact_number': '+919876543210',
            'evidence_files': [self._make_jpg('one.jpg')]
        }, format='multipart')
        self.assertEqual(r_img.status_code, 201)
        self.assertEqual(len(r_img.json()['uploaded_evidence']), 1)

        # Case 5: 3 injured with 1 video
        r_vid = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'people_affected': '3',
            'latitude': '28.4630',
            'longitude': '77.4960',
            'location_name': 'Sector 37 B',
            'contact_number': '+919876543210',
            'evidence_files': [self._make_mp4('one.mp4')]
        }, format='multipart')
        self.assertEqual(r_vid.status_code, 201)
        self.assertEqual(r_vid.json()['uploaded_evidence'][0]['media_type'], 'VIDEO')

        # Case 6: 4 injured with multiple images
        r_multi = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'injured_people_count': '4',
            'latitude': '28.4645',
            'longitude': '77.4975',
            'location_name': 'Sector 37 C',
            'contact_number': '+919876543210',
            'evidence_files': [self._make_jpg('m1.jpg'), self._make_png('m2.png')]
        }, format='multipart')
        self.assertEqual(r_multi.status_code, 201)
        self.assertEqual(len(r_multi.json()['uploaded_evidence']), 2)

    def test_invalid_file_format_for_3_injured_rejected(self):
        """Case 7: Invalid file format with 3 injured people is rejected with 400."""
        bad_file = SimpleUploadedFile('notes.txt', b'plain text not media', content_type='text/plain')
        r_bad = self.client.post('/api/emergency/request/', {
            'emergency_type': 'ACCIDENT',
            'people_affected': '3',
            'latitude': '28.4615',
            'longitude': '77.4945',
            'location_name': 'Sector 37',
            'contact_number': '+919876543210',
            'evidence_files': [bad_file]
        }, format='multipart')
        self.assertEqual(r_bad.status_code, 400)
        self.assertIn('Unsupported file type', r_bad.json()['error'])


class SecurityRoutingAndLiveGPSTests(TestCase):
    """Comprehensive verification of driver PIN hashing, GPS RBAC, OSM coverage honesty, and demo seed gating."""

    def setUp(self):
        self.client = APIClient()
        self.hosp_org = Organization.objects.create(
            name='Security Test Hospital',
            org_type='HOSPITAL',
            email='sec.hosp@gnoida.gov.in',
            phone='+919811199001',
            address='Knowledge Park III',
            registration_number='UP-HOSP-SEC-01',
            contact_person='Dr. Security',
            verification_status='APPROVED'
        )
        self.hosp_org.set_password('orgpass123')
        self.hosp_org.save()

        self.hospital = Hospital.objects.create(
            organization=self.hosp_org,
            name='Security Test Hospital',
            address='Knowledge Park III',
            latitude=28.4735,
            longitude=77.4830,
            phone='+919811199001',
            emergency_beds=15,
            icu_beds=5,
            has_trauma_center=True
        )

        self.v1 = EmergencyVehicle(
            organization=self.hosp_org,
            vehicle_id='AMB-SEC-01',
            vehicle_type='AMBULANCE',
            driver_name='Driver One',
            driver_phone='+919811100101',
            current_lat=28.4740,
            current_lon=77.5030,
            status='AVAILABLE'
        )
        self.v1.set_driver_pin('4829')
        self.v1.save()

        self.v2 = EmergencyVehicle(
            organization=self.hosp_org,
            vehicle_id='AMB-SEC-02',
            vehicle_type='AMBULANCE',
            driver_name='Driver Two',
            driver_phone='+919811100102',
            current_lat=28.4680,
            current_lon=77.4990,
            status='AVAILABLE'
        )
        self.v2.set_driver_pin('9153')
        self.v2.save()

        self.citizen = CitizenUser(
            full_name='Citizen Test',
            email='sec.citizen@example.com',
            phone='+919811100201'
        )
        self.citizen.set_password('citpass123')
        self.citizen.save()
        self.citizen_token = generate_auth_token({
            'role': 'CITIZEN',
            'user_id': self.citizen.id,
            'name': self.citizen.full_name,
            'email': self.citizen.email
        })
        self.org_token = generate_auth_token({
            'role': 'ORGANIZATION',
            'org_id': self.hosp_org.id,
            'org_type': 'HOSPITAL',
            'name': self.hosp_org.name,
            'email': self.hosp_org.email
        })
        self.operator_token = generate_auth_token({
            'role': 'OPERATOR',
            'name': 'Test Operator',
            'email': 'op@gnoida.gov.in'
        })

    def test_driver_pin_security_and_mobile_only_rejected(self):
        """Driver login succeeds only with hashed PIN, rejects wrong/missing PIN, and never allows mobile-only auth."""
        # Stored PIN is a valid Django hash, not plaintext
        self.assertNotEqual(self.v1.driver_pin, '4829')
        self.assertEqual(identify_hasher(self.v1.driver_pin).algorithm, 'pbkdf2_sha256')
        self.assertTrue(self.v1.check_driver_pin('4829'))

        # Correct PIN succeeds & never exposes driver_pin
        ok = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01', 'pin': '4829'}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertIn('token', ok.data)
        self.assertNotIn('driver_pin', json.dumps(ok.data))

        # Incorrect PIN fails (401)
        bad_pin = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01', 'pin': '1234'}, format='json')
        self.assertEqual(bad_pin.status_code, 401)

        # Missing PIN fails (400)
        no_pin = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01'}, format='json')
        self.assertEqual(no_pin.status_code, 400)

        # Mobile number alone must NEVER authenticate driver (even via phone_or_pin field)
        phone_only = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01', 'phone_or_pin': '+919811100101'}, format='json')
        self.assertEqual(phone_only.status_code, 401)
        phone_digits = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01', 'pin': '9811100101'}, format='json')
        self.assertEqual(phone_digits.status_code, 401)

        # Plaintext DB PIN value is rejected by check_driver_pin
        EmergencyVehicle.objects.filter(pk=self.v2.pk).update(driver_pin='9153')
        self.v2.refresh_from_db()
        self.assertFalse(self.v2.check_driver_pin('9153'))

    def test_add_vehicle_hashes_pin_and_never_exposes_it(self):
        """Adding a vehicle requires and hashes driver_pin without exposing it in API responses."""
        missing_pin = self.client.post(
            f'/api/org/{self.hosp_org.id}/add-vehicle/',
            {'driver_name': 'New Driver', 'driver_phone': '+919811100303'},
            HTTP_AUTHORIZATION=f'Bearer {self.org_token}',
            format='json'
        )
        self.assertEqual(missing_pin.status_code, 400)

        created = self.client.post(
            f'/api/org/{self.hosp_org.id}/add-vehicle/',
            {'driver_name': 'New Driver', 'driver_phone': '+919811100303', 'plate_number': 'UP16AB5555', 'driver_pin': '6789'},
            HTTP_AUTHORIZATION=f'Bearer {self.org_token}',
            format='json'
        )
        self.assertEqual(created.status_code, 201)
        self.assertNotIn('driver_pin', json.dumps(created.data))
        new_v = EmergencyVehicle.objects.get(vehicle_id=created.data['vehicle_id'])
        self.assertNotEqual(new_v.driver_pin, '6789')
        self.assertTrue(new_v.check_driver_pin('6789'))

        # Public/operator vehicle endpoints never expose driver_pin
        v_list = self.client.get('/api/vehicles/')
        self.assertEqual(v_list.status_code, 200)
        self.assertNotIn('driver_pin', json.dumps(v_list.data))

    def test_driver_gps_rbac_and_status_isolation(self):
        """Driver GPS updates and status updates enforce auth and block cross-vehicle tampering (403)."""
        login1 = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-01', 'pin': '4829'}, format='json')
        d1_token = login1.data['token']
        login2 = self.client.post('/api/driver/login/', {'vehicle_id': 'AMB-SEC-02', 'pin': '9153'}, format='json')
        d2_token = login2.data['token']

        # Unauthenticated GPS update -> 401
        unauth = self.client.post('/api/vehicles/AMB-SEC-01/location/', {'latitude': 28.46, 'longitude': 77.49}, format='json')
        self.assertEqual(unauth.status_code, 401)

        # Citizen GPS update -> 403
        cit_gps = self.client.post(
            '/api/vehicles/AMB-SEC-01/location/',
            {'latitude': 28.46, 'longitude': 77.49},
            HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}',
            format='json'
        )
        self.assertEqual(cit_gps.status_code, 403)

        # Driver 1 attempting to spoof Driver 2 GPS -> 403
        cross_gps = self.client.post(
            '/api/vehicles/AMB-SEC-02/location/',
            {'latitude': 28.46, 'longitude': 77.49},
            HTTP_AUTHORIZATION=f'Bearer {d1_token}',
            format='json'
        )
        self.assertEqual(cross_gps.status_code, 403)

        # Driver 1 updates own GPS with accuracy -> 200 and persisted in VehicleLocationLog
        own_gps = self.client.post(
            '/api/vehicles/AMB-SEC-01/location/',
            {'latitude': 28.4622, 'longitude': 77.4955, 'accuracy_m': 14.5, 'speed_kmh': 42.0},
            HTTP_AUTHORIZATION=f'Bearer {d1_token}',
            format='json'
        )
        self.assertEqual(own_gps.status_code, 200)
        self.v1.refresh_from_db()
        self.assertAlmostEqual(self.v1.current_lat, 28.4622, places=4)
        self.assertEqual(self.v1.location_accuracy_m, 14.5)
        self.assertIsNotNone(self.v1.location_updated_at)
        log = VehicleLocationLog.objects.filter(vehicle=self.v1).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.accuracy_m, 14.5)
        self.assertEqual(log.recorded_by_driver, 'Driver One')

        # Dispatch emergency on v1; Driver 2 cannot update Driver 1's dispatch status -> 403
        er = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Sector 37 Crossing',
            contact_number='+919811100201',
            status='DISPATCHED',
            assigned_vehicle=self.v1
        )
        cross_status = self.client.post(
            '/api/driver/update-status/',
            {'emergency_id': er.id, 'new_status': 'ARRIVED'},
            HTTP_AUTHORIZATION=f'Bearer {d2_token}',
            format='json'
        )
        self.assertEqual(cross_status.status_code, 403)

        # Unauthenticated dispatch/status -> 401
        self.assertEqual(self.client.get('/api/driver/my-dispatch/').status_code, 401)
        self.assertEqual(self.client.post('/api/driver/update-status/', {'emergency_id': er.id, 'new_status': 'ARRIVED'}, format='json').status_code, 401)

    def test_missing_coordinates_active_vehicle_exclusion_and_step_disabled(self):
        """Missing coords return 400, active vehicles are excluded from auto-dispatch, and /step/ returns 410."""
        no_coords = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'location_name': 'Unknown Place',
            'contact_number': '+919811100201'
        }, format='json')
        self.assertEqual(no_coords.status_code, 400)

        # Mark v1 as assigned on an active emergency even if status column says AVAILABLE
        EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Existing Active Scene',
            contact_number='+919811100201',
            status='DISPATCHED',
            assigned_vehicle=self.v1
        )
        req_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4620,
            'longitude': 77.4950,
            'location_name': 'New Scene',
            'contact_number': '+919811100201'
        }, format='json')
        self.assertEqual(req_resp.status_code, 201)
        # Must pick v2, never double-assign v1
        self.assertEqual(req_resp.data['assigned_vehicle']['id'], 'AMB-SEC-02')

        # Simulated /step/ endpoint permanently disabled (410 Gone)
        er_id = req_resp.data['emergency_id']
        step_resp = self.client.post(f'/api/emergency/{er_id}/step/', {'step_size': 2}, format='json')
        self.assertEqual(step_resp.status_code, 410)

    def test_osm_coverage_in_and_out_of_bounds_and_traffic_unavailable(self):
        """In-coverage routes return real OSM road coordinates; out-of-coverage routes return Unavailable without fake lines."""
        # Inside Greater Noida OSM graph
        in_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Greater Noida Center',
            'contact_number': '+919811100201'
        }, format='json')
        self.assertEqual(in_resp.status_code, 201)
        in_data = in_resp.json()
        self.assertTrue(in_data['selected_route']['route_available'])
        self.assertGreaterEqual(len(in_data['selected_route']['coordinates']), 2)
        self.assertFalse(in_data['traffic_status']['live_traffic_available'])
        self.assertEqual(in_data['selected_route']['traffic_condition'], 'Unavailable')

        # Far outside Greater Noida OSM graph (e.g., Bengaluru) -> route_available=False, None ETA/dist, [] coords
        out_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 12.9716,
            'longitude': 77.5946,
            'location_name': 'MG Road, Bengaluru',
            'contact_number': '+919811100201'
        }, format='json')
        self.assertEqual(out_resp.status_code, 201)
        out_data = out_resp.json()
        self.assertFalse(out_data['selected_route']['route_available'])
        self.assertIsNone(out_data['selected_route']['distance_km'])
        self.assertIsNone(out_data['selected_route']['eta_minutes'])
        self.assertEqual(out_data['selected_route']['coordinates'], [])
        self.assertEqual(out_data['selected_route']['traffic_condition'], 'Unavailable')

        # Recalculate route on out-of-coverage emergency also refuses straight-line fabrication
        out_er_id = out_data['emergency_id']
        recalc_out = self.client.post(f'/api/emergency/{out_er_id}/recalculate-route/', {}, format='json')
        self.assertEqual(recalc_out.status_code, 200)
        self.assertFalse(recalc_out.data['route_available'])
        self.assertEqual(recalc_out.data['selected_route']['coordinates'], [])
        self.assertIsNone(recalc_out.data['selected_route']['eta_minutes'])

        # Operator dashboard reflects live traffic unavailable & includes vehicle lat/lon
        op_stats = self.client.get('/api/operator/dashboard-stats/', HTTP_AUTHORIZATION=f'Bearer {self.operator_token}')
        self.assertEqual(op_stats.status_code, 200)
        self.assertFalse(op_stats.data['traffic_status']['live_traffic_available'])
        self.assertTrue(all('latitude' in veh and 'longitude' in veh for veh in op_stats.data['vehicles']))

    @override_settings(ENABLE_DEMO_SEED=False)
    def test_demo_seeding_blocked_when_flag_disabled(self):
        """ensure_initial_seed_data() must not insert demo vehicles or organizations when ENABLE_DEMO_SEED=False."""
        EmergencyVehicle.objects.all().delete()
        Hospital.objects.all().delete()
        Organization.objects.all().delete()

        ensure_initial_seed_data()
        self.assertEqual(EmergencyVehicle.objects.count(), 0)
        self.assertEqual(Hospital.objects.count(), 0)
        self.assertEqual(Organization.objects.count(), 0)


class RegressionAndGovernanceTests(TestCase):
    """Regression coverage for Task 1-9 bug fixes: duplicate protection, RESOLVED exclusion, RBAC, and safe closure."""

    def setUp(self):
        self.client = APIClient()
        self.hosp_org = Organization.objects.create(
            name='Governance Test Hospital',
            org_type='HOSPITAL',
            email='gov.hosp@gnoida.gov.in',
            phone='+919811100901',
            address='Knowledge Park III',
            registration_number='UP-HOSP-GOV-01',
            contact_person='Dr. Gov',
            verification_status='APPROVED'
        )
        self.hospital = Hospital.objects.create(
            organization=self.hosp_org,
            name='Governance Test Hospital',
            address='Knowledge Park III',
            latitude=28.4735,
            longitude=77.4830,
            phone='+919811100901',
            emergency_beds=20,
            icu_beds=5,
            has_trauma_center=True
        )
        self.e2e_hosp = Hospital.objects.create(
            organization=self.hosp_org,
            name='E2E Test Hospital',
            address='Knowledge Park III',
            latitude=28.4736,
            longitude=77.4831,
            phone='+919811100902',
            emergency_beds=10,
            icu_beds=2
        )

        self.amb1 = EmergencyVehicle(
            organization=self.hosp_org,
            vehicle_id='AMB-GOV-01',
            vehicle_type='AMBULANCE',
            driver_name='Gov Driver 1',
            driver_phone='+919811100911',
            current_lat=28.4740,
            current_lon=77.5030,
            status='AVAILABLE'
        )
        self.amb1.set_driver_pin('4321')
        self.amb1.save()

        self.amb2 = EmergencyVehicle(
            organization=self.hosp_org,
            vehicle_id='AMB-GOV-02',
            vehicle_type='AMBULANCE',
            driver_name='Gov Driver 2',
            driver_phone='+919811100912',
            current_lat=28.4680,
            current_lon=77.4990,
            status='AVAILABLE'
        )
        self.amb2.set_driver_pin('8765')
        self.amb2.save()

        self.citizen = CitizenUser(
            full_name='Gov Citizen',
            email='gov.citizen@example.com',
            phone='+919811100920'
        )
        self.citizen.set_password('citpass123')
        self.citizen.save()

        self.admin_token = generate_auth_token({'role': 'ADMIN', 'name': 'Gov Admin', 'email': 'admin@gnoida.gov.in'})
        self.operator_token = generate_auth_token({'role': 'OPERATOR', 'name': 'Gov Operator', 'email': 'op@gnoida.gov.in'})
        self.citizen_token = generate_auth_token({'role': 'CITIZEN', 'user_id': self.citizen.id, 'email': self.citizen.email})
        self.org_token = generate_auth_token({'role': 'ORGANIZATION', 'org_id': self.hosp_org.id, 'org_type': 'HOSPITAL'})

    def test_duplicate_emergency_submission_blocked_with_409(self):
        """Identical rapid emergency double-submission within 15s returns 409 Conflict instead of creating a duplicate dispatch."""
        payload = {
            'emergency_type': 'MEDICAL',
            'patient_condition': 'SERIOUS_INJURY',
            'injured_people_count': 1,
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Sector 37 Gate',
            'description': 'Double click test emergency',
            'contact_number': '+919876543210',
        }
        r1 = self.client.post('/api/emergency/request/', payload, format='json')
        self.assertEqual(r1.status_code, 201)

        r2 = self.client.post('/api/emergency/request/', payload, format='json')
        self.assertEqual(r2.status_code, 409)
        self.assertTrue(r2.data['duplicate_detected'])
        self.assertEqual(r2.data['existing_emergency_id'], r1.data['emergency_id'])
        self.assertEqual(EmergencyRequest.objects.count(), 1)

    def test_resolved_status_excluded_and_offline_or_busy_vehicle_protected(self):
        """Vehicles tied to RESOLVED requests are free; OFFLINE or MULTI_UNIT_DISPATCH units cannot be reassigned."""
        # Historical RESOLVED emergency still pointing assigned_vehicle=self.amb1 should NOT block self.amb1
        EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Old Resolved Case',
            status='RESOLVED',
            assigned_vehicle=self.amb1
        )
        self.amb2.status = 'OFFLINE'
        self.amb2.save()

        # Auto-dispatch must still see amb1 as free despite linked RESOLVED record, and ignore OFFLINE amb2
        req = self.client.post('/api/emergency/request/', {
            'emergency_type': 'MEDICAL',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Pari Chowk Active',
            'contact_number': '+919876543210',
        }, format='json')
        self.assertEqual(req.status_code, 201)
        self.assertEqual(req.data['assigned_vehicle']['id'], 'AMB-GOV-01')

        # Reassigning to OFFLINE amb2 must be rejected with 409
        reassign_off = self.client.post(
            '/api/operator/reassign-vehicle/',
            {'emergency_id': req.data['emergency_id'], 'vehicle_id': 'AMB-GOV-02', 'reason': 'Test offline check'},
            HTTP_AUTHORIZATION=f'Bearer {self.operator_token}',
            format='json'
        )
        self.assertEqual(reassign_off.status_code, 409)

    def test_operator_detail_lifecycle_transition_and_assignment_release(self):
        """Operator can view details, transition emergency to COMPLETED/RESOLVED, and release ALL active VehicleAssignments."""
        er = EmergencyRequest.objects.create(
            incident_type='ACCIDENT',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Alpha 1 Intersection',
            status='DISPATCHED',
            assigned_vehicle=self.amb1,
            assigned_hospital=self.hospital
        )
        self.amb1.status = 'BUSY'
        self.amb1.save()
        self.amb2.status = 'BUSY'
        self.amb2.save()

        # Primary + multi-unit reinforcement VehicleAssignments
        VehicleAssignment.objects.create(emergency=er, vehicle=self.amb1, assigned_by='AUTO_DISPATCH', is_active=True)
        VehicleAssignment.objects.create(emergency=er, vehicle=self.amb2, assigned_by='MULTI_UNIT_DISPATCH', is_active=True)

        # Citizen denied detail & transition (403); unauth denied (401)
        self.assertEqual(self.client.get(f'/api/operator/emergencies/{er.id}/').status_code, 401)
        self.assertEqual(
            self.client.get(f'/api/operator/emergencies/{er.id}/', HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}').status_code,
            403
        )

        # Operator fetches details
        det = self.client.get(f'/api/operator/emergencies/{er.id}/', HTTP_AUTHORIZATION=f'Bearer {self.operator_token}')
        self.assertEqual(det.status_code, 200)
        self.assertEqual(len(det.data['assignments']), 2)

        # Operator completes emergency -> BOTH amb1 and amb2 assignments deactivated & vehicles released
        tr = self.client.post(
            f'/api/operator/emergencies/{er.id}/transition/',
            {'new_status': 'COMPLETED', 'comments': 'All units cleared scene safely'},
            HTTP_AUTHORIZATION=f'Bearer {self.operator_token}',
            format='json'
        )
        self.assertEqual(tr.status_code, 200)
        self.assertTrue(tr.data['vehicle_released'])
        er.refresh_from_db()
        self.amb1.refresh_from_db()
        self.amb2.refresh_from_db()
        self.assertEqual(er.status, 'COMPLETED')
        self.assertEqual(self.amb1.status, 'AVAILABLE')
        self.assertEqual(self.amb2.status, 'AVAILABLE')
        self.assertEqual(VehicleAssignment.objects.filter(emergency=er, is_active=True).count(), 0)
        self.assertTrue(StatusHistory.objects.filter(emergency=er, from_status='DISPATCHED', to_status='COMPLETED').exists())

    def test_reassign_preserves_genuine_from_status_in_audit_history(self):
        """Reassigning a DISPATCHED emergency records DISPATCHED -> EN_ROUTE in StatusHistory instead of EN_ROUTE -> EN_ROUTE."""
        er = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4615,
            longitude=77.4945,
            location_name='KP2 Test',
            status='DISPATCHED',
            assigned_vehicle=self.amb1,
            assigned_hospital=self.hospital
        )
        self.amb1.status = 'BUSY'
        self.amb1.save()
        VehicleAssignment.objects.create(emergency=er, vehicle=self.amb1, is_active=True)

        resp = self.client.post(
            '/api/operator/reassign-vehicle/',
            {'emergency_id': er.id, 'vehicle_id': self.amb2.vehicle_id, 'reason': 'Closer backup unit'},
            HTTP_AUTHORIZATION=f'Bearer {self.operator_token}',
            format='json'
        )
        self.assertEqual(resp.status_code, 200)
        hist = StatusHistory.objects.filter(emergency=er, to_status='EN_ROUTE').last()
        self.assertIsNotNone(hist)
        self.assertEqual(hist.from_status, 'DISPATCHED')
        self.amb1.refresh_from_db()
        self.amb2.refresh_from_db()
        self.assertEqual(self.amb1.status, 'AVAILABLE')
        self.assertEqual(self.amb2.status, 'BUSY')

    def test_rbac_enforcement_on_fixed_fleet_priority_and_admin_endpoints(self):
        """Unauthenticated, citizen, driver, and non-admin tokens are strictly rejected on privileged endpoints."""
        er = EmergencyRequest.objects.create(
            incident_type='MEDICAL', priority='HIGH', latitude=28.4615, longitude=77.4945, location_name='RBAC Test'
        )
        driver_login = self.client.post('/api/driver/login/', {'vehicle_id': self.amb1.vehicle_id, 'pin': '4321'}, format='json')
        driver_token = driver_login.data['token']

        protected_posts = [
            ('/api/admin/reset-fleet/', {}),
            (f'/api/org/{self.hosp_org.id}/reset-fleet/', {}),
            (f'/api/org/vehicle/{self.amb1.id}/status/', {'status': 'AVAILABLE'}),
            ('/api/operator/override-priority/', {'emergency_id': er.id, 'new_priority': 'CRITICAL', 'override_reason': 'test'}),
            (f'/api/admin/emergencies/{er.id}/close/', {'status': 'RESOLVED'}),
            ('/api/admin/emergencies/bulk-close-test/', {'emergency_ids': [er.id], 'confirm_test_cleanup': True}),
            (f'/api/admin/vehicles/{self.amb1.id}/status/', {'status': 'OFFLINE'}),
        ]
        for url, body in protected_posts:
            # Unauthenticated -> 401
            self.assertEqual(self.client.post(url, body, format='json').status_code, 401, f"Unauth allowed on {url}")
            # Citizen -> 403
            self.assertEqual(
                self.client.post(url, body, HTTP_AUTHORIZATION=f'Bearer {self.citizen_token}', format='json').status_code,
                403, f"Citizen allowed on {url}"
            )
            # Driver -> 403
            self.assertEqual(
                self.client.post(url, body, HTTP_AUTHORIZATION=f'Bearer {driver_token}', format='json').status_code,
                403, f"Driver allowed on {url}"
            )

        # Operator cannot call Admin-only closure / overview / reset-fleet
        self.assertEqual(
            self.client.get('/api/admin/overview/', HTTP_AUTHORIZATION=f'Bearer {self.operator_token}').status_code,
            403
        )
        self.assertEqual(
            self.client.post('/api/admin/reset-fleet/', {}, HTTP_AUTHORIZATION=f'Bearer {self.operator_token}', format='json').status_code,
            403
        )

    def test_admin_safe_closure_bulk_cleanup_and_active_vehicle_release_guard(self):
        """Admin cannot release a vehicle with an active dispatch (409), can bulk-close confirmed test records, and preserves history."""
        genuine_er = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='CRITICAL',
            latitude=28.4615,
            longitude=77.4945,
            location_name='Real Sector 37 Case',
            status='DISPATCHED',
            assigned_vehicle=self.amb1,
            assigned_hospital=self.hospital
        )
        self.amb1.status = 'BUSY'
        self.amb1.save()
        VehicleAssignment.objects.create(emergency=genuine_er, vehicle=self.amb1, is_active=True)

        test_er = EmergencyRequest.objects.create(
            incident_type='MEDICAL',
            priority='HIGH',
            latitude=28.4740,
            longitude=77.5030,
            location_name='Pari Chowk, Greater Noida',
            status='DISPATCHED',
            assigned_vehicle=self.amb2,
            assigned_hospital=self.e2e_hosp
        )
        self.amb2.status = 'BUSY'
        self.amb2.save()
        VehicleAssignment.objects.create(emergency=test_er, vehicle=self.amb2, is_active=True)

        # Trying to force-release amb1 while genuine_er is DISPATCHED returns 409 Conflict
        lock_resp = self.client.post(
            f'/api/admin/vehicles/{self.amb1.id}/status/',
            {'status': 'AVAILABLE'},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(lock_resp.status_code, 409)

        # Admin reset-fleet preserves BOTH active dispatches rather than wiping active BUSY units
        reset_resp = self.client.post('/api/admin/reset-fleet/', {}, HTTP_AUTHORIZATION=f'Bearer {self.admin_token}', format='json')
        self.assertEqual(reset_resp.status_code, 200)
        self.assertEqual(set(reset_resp.data['skipped_active_vehicles']), {'AMB-GOV-01', 'AMB-GOV-02'})

        # Bulk-close test emergencies closes test_er (E2E Test Hospital) but skips genuine_er
        bulk_resp = self.client.post(
            '/api/admin/emergencies/bulk-close-test/',
            {'emergency_ids': [genuine_er.id, test_er.id], 'confirm_test_cleanup': True},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(bulk_resp.status_code, 200)
        self.assertEqual(bulk_resp.data['closed_count'], 1)
        self.assertEqual(bulk_resp.data['closed'][0]['id'], test_er.id)
        test_er.refresh_from_db()
        genuine_er.refresh_from_db()
        self.amb2.refresh_from_db()
        self.amb1.refresh_from_db()
        self.assertEqual(test_er.status, 'RESOLVED')
        self.assertEqual(self.amb2.status, 'AVAILABLE')
        self.assertEqual(genuine_er.status, 'DISPATCHED')
        self.assertEqual(self.amb1.status, 'BUSY')

        # Now safely close genuine_er individually via Admin endpoint -> preserves record & releases amb1
        close_resp = self.client.post(
            f'/api/admin/emergencies/{genuine_er.id}/close/',
            {'status': 'RESOLVED', 'reason': 'Verified completion'},
            HTTP_AUTHORIZATION=f'Bearer {self.admin_token}',
            format='json'
        )
        self.assertEqual(close_resp.status_code, 200)
        genuine_er.refresh_from_db()
        self.amb1.refresh_from_db()
        self.assertEqual(genuine_er.status, 'RESOLVED')
        self.assertEqual(self.amb1.status, 'AVAILABLE')
        self.assertEqual(VehicleAssignment.objects.filter(is_active=True).count(), 0)
        self.assertTrue(StatusHistory.objects.filter(emergency=genuine_er, to_status='RESOLVED').exists())

    def test_driver_rejects_transitions_on_already_closed_emergency(self):
        """Driver cannot mutate a COMPLETED/RESOLVED emergency, preventing stale status regressions."""
        driver_login = self.client.post('/api/driver/login/', {'vehicle_id': self.amb1.vehicle_id, 'pin': '4321'}, format='json')
        d_token = driver_login.data['token']
        er = EmergencyRequest.objects.create(
            incident_type='MEDICAL', priority='HIGH', latitude=28.4615, longitude=77.4945,
            location_name='Closed Site', status='RESOLVED', assigned_vehicle=self.amb1
        )
        resp = self.client.post(
            '/api/driver/update-status/',
            {'emergency_id': er.id, 'new_status': 'ARRIVED'},
            HTTP_AUTHORIZATION=f'Bearer {d_token}',
            format='json'
        )
        self.assertEqual(resp.status_code, 400)





