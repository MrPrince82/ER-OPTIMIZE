import os
import uuid
from django.db import models
from django.utils import timezone
from django.contrib.auth.hashers import make_password, check_password, identify_hasher


class CitizenUser(models.Model):
    full_name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30)
    password = models.CharField(max_length=256)
    
    # Email & Phone Verification Architecture
    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)
    verification_otp = models.CharField(max_length=6, blank=True, default="")
    otp_created_at = models.DateTimeField(null=True, blank=True)

    # Live Citizen GPS Location (Latest position captured via browser watchPosition)
    latest_latitude = models.FloatField(null=True, blank=True)
    latest_longitude = models.FloatField(null=True, blank=True)
    location_accuracy_m = models.FloatField(null=True, blank=True)
    location_updated_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        if self.password.startswith('pbkdf2_') or self.password.startswith('argon2') or self.password.startswith('bcrypt'):
            return check_password(raw_password, self.password)
        return self.password == raw_password

    def __str__(self):
        return f"Citizen: {self.full_name} ({self.email})"


class Organization(models.Model):
    ORG_TYPES = [
        ('HOSPITAL', 'Hospital / Medical Service'),
        ('FIRE_SERVICE', 'Fire Station / Service'),
        ('POLICE', 'Police Department')
    ]
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('SUSPENDED', 'Suspended')
    ]

    name = models.CharField(max_length=150)
    org_type = models.CharField(max_length=30, choices=ORG_TYPES)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80, default="Greater Noida")
    registration_number = models.CharField(max_length=80, unique=True)
    contact_person = models.CharField(max_length=100)
    password = models.CharField(max_length=256)
    verification_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    rejection_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        if self.password.startswith('pbkdf2_') or self.password.startswith('argon2') or self.password.startswith('bcrypt'):
            return check_password(raw_password, self.password)
        return self.password == raw_password

    def __str__(self):
        return f"{self.name} ({self.get_org_type_display()}) - [{self.verification_status}]"


class EmergencyVehicle(models.Model):
    VEHICLE_TYPES = [
        ('AMBULANCE', 'Ambulance'),
        ('FIRE_TRUCK', 'Fire Truck'),
        ('POLICE', 'Police Patrol')
    ]
    STATUS_CHOICES = [
        ('AVAILABLE', 'Available'),
        ('BUSY', 'Busy / On Call'),
        ('OFFLINE', 'Maintenance / Offline')
    ]

    organization = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.CASCADE, related_name='vehicles')
    vehicle_id = models.CharField(max_length=20, unique=True)  # Sequential: e.g. AMB-0001
    plate_number = models.CharField(max_length=30, blank=True, default="")
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES, default='AMBULANCE')
    driver_name = models.CharField(max_length=80, default="")
    driver_phone = models.CharField(max_length=25, blank=True, default="")
    driver_pin = models.CharField(max_length=256, blank=True, default="")
    current_lat = models.FloatField()
    current_lon = models.FloatField()
    location_accuracy_m = models.FloatField(null=True, blank=True)
    location_updated_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')
    current_speed_kmh = models.FloatField(default=0.0)
    updated_at = models.DateTimeField(auto_now=True)

    def set_driver_pin(self, raw_pin):
        """Hashes and stores a driver PIN using Django's password hasher (never stores plaintext)."""
        raw = str(raw_pin or '').strip()
        self.driver_pin = make_password(raw) if raw else ""

    def check_driver_pin(self, raw_pin):
        """Verifies a candidate driver PIN strictly against a Django password hash."""
        raw = str(raw_pin or '').strip()
        if not raw or not self.driver_pin:
            return False
        try:
            identify_hasher(self.driver_pin)
        except (ValueError, TypeError):
            return False
        return check_password(raw, self.driver_pin)

    @classmethod
    def generate_next_vehicle_id(cls, vehicle_type):
        """Generates sequential unique IDs atomically: AMB-0001, FIRE-0001, POL-0001."""
        prefix_map = {
            'AMBULANCE': 'AMB-',
            'FIRE_TRUCK': 'FIRE-',
            'POLICE': 'POL-'
        }
        prefix = prefix_map.get(vehicle_type, 'EMG-')
        existing_ids = cls.objects.filter(vehicle_id__startswith=prefix).values_list('vehicle_id', flat=True)
        max_num = 0
        for vid in existing_ids:
            try:
                num_part = int(vid.split('-')[1])
                if num_part > max_num:
                    max_num = num_part
            except (IndexError, ValueError):
                continue
        return f"{prefix}{max_num + 1:04d}"

    def __str__(self):
        return f"{self.vehicle_id} ({self.get_vehicle_type_display()}) - {self.status}"


class Hospital(models.Model):
    organization = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name='hospital_profiles')
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    latitude = models.FloatField()
    longitude = models.FloatField()
    phone = models.CharField(max_length=25)
    emergency_beds = models.IntegerField(default=15)
    icu_beds = models.IntegerField(default=6)
    has_trauma_center = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class IncidentCluster(models.Model):
    cluster_code = models.CharField(max_length=30, unique=True)
    incident_type = models.CharField(max_length=30, default='ACCIDENT')
    centroid_lat = models.FloatField()
    centroid_lon = models.FloatField()
    total_affected_estimated = models.IntegerField(default=1)
    aggregate_severity = models.CharField(max_length=20, default='HIGH')
    is_verified_by_operator = models.BooleanField(default=False)
    operator_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def generate_next_cluster_code(cls):
        date_str = timezone.now().strftime("%Y%m%d")
        prefix = f"CLUST-{date_str}-"
        count = cls.objects.filter(cluster_code__startswith=prefix).count()
        return f"{prefix}{count + 1:03d}"

    def __str__(self):
        return f"Cluster {self.cluster_code} ({self.incident_type}) - Severity: {self.aggregate_severity}"


class CommonIncident(models.Model):
    """
    Represents a confirmed or candidate real-world emergency incident grouping multiple
    related citizen reports within configured proximity, time, type, and detail criteria.
    Individual EmergencyRequest rows always remain preserved and unmerged.
    """
    STATUS_CHOICES = [
        ('PENDING_REVIEW', 'Pending Operator Review'),
        ('CONFIRMED', 'Confirmed Common Incident'),
        ('REJECTED', 'Rejected / Unrelated'),
        ('RESOLVED', 'Resolved')
    ]

    common_incident_id = models.CharField(max_length=32, unique=True, db_index=True)
    incident_type = models.CharField(max_length=30, default='MEDICAL')
    severity = models.CharField(max_length=20, default='HIGH')
    location_name = models.CharField(max_length=200, blank=True, default="")
    centroid_lat = models.FloatField()
    centroid_lon = models.FloatField()
    proximity_radius_meters = models.FloatField(default=100.0)
    total_affected_estimated = models.IntegerField(default=1)
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='PENDING_REVIEW')
    grouping_reason = models.TextField(blank=True, default="")
    operator_notes = models.TextField(blank=True, default="")
    reviewed_by = models.CharField(max_length=120, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    incident_cluster = models.OneToOneField(
        IncidentCluster, null=True, blank=True, on_delete=models.SET_NULL, related_name='common_incident'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def generate_next_common_incident_id(cls):
        date_str = timezone.now().strftime("%Y%m%d")
        prefix = f"INC-{date_str}-"
        existing = cls.objects.filter(common_incident_id__startswith=prefix).values_list('common_incident_id', flat=True)
        max_num = 0
        for code in existing:
            try:
                num = int(code.split('-')[-1])
                if num > max_num:
                    max_num = num
            except (IndexError, ValueError):
                continue
        return f"{prefix}{max_num + 1:04d}"

    def save(self, *args, **kwargs):
        if not self.common_incident_id:
            self.common_incident_id = self.generate_next_common_incident_id()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.common_incident_id} ({self.incident_type} - {self.status})"


class EmergencyRequest(models.Model):
    TERMINAL_STATUSES = ('COMPLETED', 'CANCELLED', 'RESOLVED')

    INCIDENT_TYPES = [
        ('MEDICAL', 'Medical Emergency'),
        ('ACCIDENT', 'Accident / Collision'),
        ('FIRE', 'Fire Emergency'),
        ('CRIME', 'Crime / Security Threat'),
        ('OTHER', 'Other Urgent Assistance')
    ]
    STATUS_CHOICES = [
        ('SUBMITTED', 'Submitted'),
        ('UNDER_ASSESSMENT', 'Under Assessment'),
        ('AWAITING_ASSIGNMENT', 'Awaiting Assignment'),
        ('VEHICLE_ASSIGNED', 'Vehicle Assigned'),
        ('EN_ROUTE', 'Vehicle En Route'),
        ('ARRIVED', 'Arrived on Scene'),
        ('TRANSPORTING_PATIENT', 'Transporting Patient'),
        ('COMPLETED', 'Completed'),
        ('RESOLVED', 'Resolved'),
        ('CANCELLED', 'Cancelled'),
        # Backward compatibility aliases
        ('CREATED', 'Created'),
        ('ASSIGNED', 'Vehicle Assigned'),
        ('DISPATCHED', 'Dispatched')
    ]

    request_uid = models.CharField(max_length=32, db_index=True, blank=True, default="")
    incident_type = models.CharField(max_length=20, choices=INCIDENT_TYPES, default='MEDICAL')
    priority = models.CharField(max_length=20, default='HIGH')
    auto_severity_score = models.FloatField(default=1.0)
    priority_override = models.CharField(max_length=20, blank=True, default="")
    priority_override_reason = models.TextField(blank=True, default="")
    priority_overridden_by = models.CharField(max_length=100, blank=True, default="")

    patient_condition = models.CharField(max_length=120, blank=True, default="")
    people_affected = models.IntegerField(default=1)
    location_name = models.CharField(max_length=150, blank=True, default="")
    latitude = models.FloatField()
    longitude = models.FloatField()
    description = models.TextField(blank=True, default="")
    evidence_notes = models.TextField(blank=True, default="")
    contact_number = models.CharField(max_length=25, blank=True, default="")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='DISPATCHED')

    destination_name = models.CharField(max_length=200, blank=True, default="")
    destination_lat = models.FloatField(null=True, blank=True)
    destination_lon = models.FloatField(null=True, blank=True)

    assigned_vehicle = models.ForeignKey(EmergencyVehicle, null=True, blank=True, on_delete=models.SET_NULL)
    assigned_hospital = models.ForeignKey(Hospital, null=True, blank=True, on_delete=models.SET_NULL)
    citizen = models.ForeignKey(CitizenUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='emergency_requests')
    incident_cluster = models.ForeignKey(IncidentCluster, null=True, blank=True, on_delete=models.SET_NULL, related_name='emergency_requests')
    common_incident = models.ForeignKey(CommonIncident, null=True, blank=True, on_delete=models.SET_NULL, related_name='emergency_requests')
    excluded_common_incidents = models.JSONField(default=list, blank=True)
    grouping_metadata = models.JSONField(default=dict, blank=True)

    # Primary route: vehicle -> incident scene
    selected_route_name = models.CharField(max_length=50, default="Primary Route")
    selected_route_distance_km = models.FloatField(default=0.0)
    selected_route_eta_min = models.FloatField(default=0.0)
    selected_route_traffic = models.CharField(max_length=20, default="Unavailable")
    selected_route_coords = models.JSONField(default=list)

    # Secondary route: incident scene -> hospital destination (ambulance cases)
    hospital_route_distance_km = models.FloatField(default=0.0)
    hospital_route_eta_min = models.FloatField(default=0.0)
    hospital_route_coords = models.JSONField(default=list)

    candidate_routes_data = models.JSONField(default=list)
    baseline_comparison_data = models.JSONField(default=dict)

    current_node_index = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def generate_next_request_uid(cls):
        date_str = timezone.now().strftime("%Y%m%d")
        prefix = f"EMG-{date_str}-"
        count = cls.objects.filter(request_uid__startswith=prefix).count()
        return f"{prefix}{count + 1:04d}"

    def save(self, *args, **kwargs):
        if not self.request_uid:
            self.request_uid = self.generate_next_request_uid()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.request_uid or f'Emergency #{self.id}'} - {self.incident_type} ({self.status})"


class VehicleAssignment(models.Model):
    emergency = models.ForeignKey(EmergencyRequest, on_delete=models.CASCADE, related_name='assignments')
    vehicle = models.ForeignKey(EmergencyVehicle, on_delete=models.CASCADE, related_name='assignments')
    assigned_by = models.CharField(max_length=40, default='AUTO_DISPATCH')  # AUTO_DISPATCH, OPERATOR_MANUAL, MULTI_UNIT_DISPATCH
    assigned_at = models.DateTimeField(default=timezone.now)
    released_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ['-assigned_at']

    def __str__(self):
        return f"{self.vehicle.vehicle_id} -> {self.emergency.request_uid or self.emergency_id} (Active={self.is_active})"


class StatusHistory(models.Model):
    emergency = models.ForeignKey(EmergencyRequest, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=30)
    to_status = models.CharField(max_length=30)
    changed_by = models.CharField(max_length=80, default="System")
    comments = models.TextField(blank=True, default="")
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['timestamp']

    def __str__(self):
        return f"Emergency #{self.emergency_id}: {self.from_status} -> {self.to_status} at {self.timestamp}"


class EmergencyNotification(models.Model):
    NOTIFICATION_TYPES = [
        ('EMERGENCY_CREATED', 'Emergency Created'),
        ('SEVERITY_ASSESSED', 'Severity Assessed'),
        ('VEHICLE_ASSIGNED', 'Vehicle Assigned'),
        ('VEHICLE_DISPATCHED', 'Vehicle Dispatched'),
        ('VEHICLE_EN_ROUTE', 'Vehicle En Route'),
        ('ETA_UPDATED', 'ETA Updated'),
        ('VEHICLE_ARRIVED', 'Vehicle Arrived'),
        ('TRANSPORTING_PATIENT', 'Transporting Patient'),
        ('EMERGENCY_COMPLETED', 'Emergency Completed'),
        ('EMERGENCY_CANCELLED', 'Emergency Cancelled'),
        ('PRIORITY_OVERRIDDEN', 'Priority Overridden'),
        ('VEHICLE_REASSIGNED', 'Vehicle Reassigned'),
        ('CLUSTER_DETECTED', 'Incident Cluster Detected'),
        ('COMMON_INCIDENT_GROUPED', 'Common Incident Grouped')
    ]

    emergency = models.ForeignKey(EmergencyRequest, on_delete=models.CASCADE, related_name='notifications')
    citizen = models.ForeignKey(CitizenUser, null=True, blank=True, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=40, choices=NOTIFICATION_TYPES)
    title = models.CharField(max_length=120)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.notification_type}] {self.title} for Emergency #{self.emergency_id}"


class VehicleLocationLog(models.Model):
    """Real-time Vehicle GPS Telemetry log recorded from authenticated driver/vehicle devices."""
    vehicle = models.ForeignKey(EmergencyVehicle, on_delete=models.CASCADE, related_name='location_logs')
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy_m = models.FloatField(null=True, blank=True)
    speed_kmh = models.FloatField(default=0.0)
    recorded_by_driver = models.CharField(max_length=80, blank=True, default="")
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.vehicle.vehicle_id} @ [{self.latitude:.4f}, {self.longitude:.4f}] ({self.speed_kmh} km/h)"


def evidence_upload_path(instance, filename):
    """Generates randomized, non-guessable storage path under private MEDIA_ROOT."""
    ext = os.path.splitext(filename or '')[1].lower()[:12]
    date_prefix = timezone.now().strftime('%Y/%m/%d')
    return f"emergency_evidence/{date_prefix}/{uuid.uuid4().hex}{ext}"


class EmergencyEvidence(models.Model):
    """Stores photo/video evidence attached to an EmergencyRequest by the reporting user."""
    MEDIA_TYPES = [
        ('IMAGE', 'Image'),
        ('VIDEO', 'Video'),
    ]

    emergency_request = models.ForeignKey(EmergencyRequest, on_delete=models.CASCADE, related_name='evidence_items')
    uploaded_by = models.ForeignKey(CitizenUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='uploaded_evidence')
    uploader_reference = models.CharField(max_length=120, blank=True, default="")
    file = models.FileField(upload_to=evidence_upload_path)
    original_filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=10, choices=MEDIA_TYPES)
    mime_type = models.CharField(max_length=100)
    file_extension = models.CharField(max_length=16)
    file_size_bytes = models.BigIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at']

    def __str__(self):
        return f"[{self.media_type}] {self.original_filename} -> {self.emergency_request.request_uid or self.emergency_request_id}"
