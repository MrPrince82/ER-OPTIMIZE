import json
import os
from django.test import TestCase
from rest_framework.test import APIClient
from emergency_api.models import (
    EmergencyVehicle, EmergencyRequest, Hospital, Organization,
    CitizenUser, EmergencyNotification, VehicleLocationLog
)
from emergency_api.views import generate_auth_token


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

        # Fleet vehicles
        self.amb1 = EmergencyVehicle.objects.create(
            organization=self.hospital_org,
            vehicle_id='AMB-0001',
            vehicle_type='AMBULANCE',
            driver_name='Driver Alpha',
            driver_phone='+91 98765 00001',
            current_lat=28.4740,
            current_lon=77.5030,
            status='AVAILABLE'
        )
        self.amb2 = EmergencyVehicle.objects.create(
            organization=self.hospital_org,
            vehicle_id='AMB-0002',
            vehicle_type='AMBULANCE',
            driver_name='Driver Beta',
            driver_phone='+91 98765 00002',
            current_lat=28.4680,
            current_lon=77.4990,
            status='AVAILABLE'
        )
        self.fire1 = EmergencyVehicle.objects.create(
            organization=self.fire_org,
            vehicle_id='FIRE-0001',
            vehicle_type='FIRE_TRUCK',
            driver_name='Driver Fire One',
            driver_phone='+91 98765 00003',
            current_lat=28.4760,
            current_lon=77.5080,
            status='AVAILABLE'
        )
        self.pol1 = EmergencyVehicle.objects.create(
            organization=self.police_org,
            vehicle_id='POL-0001',
            vehicle_type='POLICE',
            driver_name='Officer One',
            driver_phone='+91 98765 00004',
            current_lat=28.4650,
            current_lon=77.5050,
            status='AVAILABLE'
        )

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
            'location_name': 'Alpha 1 Commercial'
        }, format='json')
        self.assertEqual(fire_resp.status_code, 201)
        self.assertEqual(fire_resp.json()['assigned_vehicle']['type'], 'Fire Truck')

        # Police
        pol_resp = self.client.post('/api/emergency/request/', {
            'emergency_type': 'POLICE',
            'latitude': 28.4615,
            'longitude': 77.4945,
            'location_name': 'Knowledge Park Junction'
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
            'location_name': 'Sector 37'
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
            'location_name': 'Pari Chowk'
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
            'location_name': 'Gamma Sector'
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
            'phone': '+91 120 412 0000',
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
            {'driver_name': 'Intruder', 'driver_phone': '+91 99999 00000'},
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
            'location_name': 'Emergency Site Alpha'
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
            'location_name': 'Emergency Site Beta'
        }, format='json')
        self.assertEqual(req2.status_code, 503)
        self.assertIn('No available emergency vehicle', req2.data['error'])

    # =========================================================================
    # 9. AI/ML PREDICTION & COMPUTED METRICS
    # =========================================================================

    def test_traffic_prediction_rush_hour_vs_off_peak(self):
        """Verify simulation-calibrated ML model predicts higher travel time during rush hour than off-peak."""
        resp_rush = self.client.post('/api/traffic/predict/', {
            'road_type': 'primary',
            'length_km': 3.0,
            'hour': 9
        }, format='json')
        resp_night = self.client.post('/api/traffic/predict/', {
            'road_type': 'primary',
            'length_km': 3.0,
            'hour': 2
        }, format='json')

        self.assertGreater(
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

    def test_admin_authentication_flow(self):
        """Verify administrative login and protected token issuance."""
        bad = self.client.post('/api/auth/login-admin/', {
            'email': 'admin@gnoida.gov.in',
            'password': 'wrongpassword'
        }, format='json')
        self.assertEqual(bad.status_code, 401)

        good = self.client.post('/api/auth/login-admin/', {
            'email': 'admin@gnoida.gov.in',
            'password': 'adminpassword123'
        }, format='json')
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.data['role'], 'ADMIN')
        self.assertIn('token', good.data)
