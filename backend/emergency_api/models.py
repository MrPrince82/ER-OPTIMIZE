from django.db import models
from django.utils import timezone
from django.contrib.auth.hashers import make_password, check_password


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
    driver_name = models.CharField(max_length=80, default="Rohit Kumar")
    driver_phone = models.CharField(max_length=25, default="+91 98765 12345")
    current_lat = models.FloatField()
    current_lon = models.FloatField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')
    current_speed_kmh = models.FloatField(default=0.0)
    updated_at = models.DateTimeField(auto_now=True)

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


class EmergencyRequest(models.Model):
    INCIDENT_TYPES = [
        ('MEDICAL', 'Medical Emergency'),
        ('FIRE', 'Fire Emergency'),
        ('POLICE', 'Police / Law Enforcement')
    ]
    STATUS_CHOICES = [
        ('CREATED', 'Created'),
        ('ASSIGNED', 'Vehicle Assigned'),
        ('DISPATCHED', 'Dispatched'),
        ('EN_ROUTE', 'En Route'),
        ('ARRIVED', 'Arrived on Scene'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled')
    ]

    incident_type = models.CharField(max_length=20, choices=INCIDENT_TYPES, default='MEDICAL')
    priority = models.CharField(max_length=20, default='HIGH')
    location_name = models.CharField(max_length=150, default="Sector 37, Greater Noida")
    latitude = models.FloatField()
    longitude = models.FloatField()
    description = models.TextField(blank=True, default="")
    contact_number = models.CharField(max_length=25, default="+91 98765 43210")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DISPATCHED')

    assigned_vehicle = models.ForeignKey(EmergencyVehicle, null=True, blank=True, on_delete=models.SET_NULL)
    assigned_hospital = models.ForeignKey(Hospital, null=True, blank=True, on_delete=models.SET_NULL)
    citizen = models.ForeignKey(CitizenUser, null=True, blank=True, on_delete=models.SET_NULL, related_name='emergency_requests')

    selected_route_name = models.CharField(max_length=50, default="Primary Route")
    selected_route_distance_km = models.FloatField(default=0.0)
    selected_route_eta_min = models.FloatField(default=0.0)
    selected_route_traffic = models.CharField(max_length=20, default="Low")
    selected_route_coords = models.JSONField(default=list)

    candidate_routes_data = models.JSONField(default=list)
    baseline_comparison_data = models.JSONField(default=dict)

    current_node_index = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Emergency #{self.id} - {self.incident_type} ({self.status})"


class EmergencyNotification(models.Model):
    NOTIFICATION_TYPES = [
        ('EMERGENCY_CREATED', 'Emergency Created'),
        ('VEHICLE_ASSIGNED', 'Vehicle Assigned'),
        ('VEHICLE_DISPATCHED', 'Vehicle Dispatched'),
        ('ETA_UPDATED', 'ETA Updated'),
        ('VEHICLE_ARRIVED', 'Vehicle Arrived'),
        ('EMERGENCY_COMPLETED', 'Emergency Completed'),
        ('EMERGENCY_CANCELLED', 'Emergency Cancelled')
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
    """Real-time Vehicle Tracking Architecture log model for external hardware GPS integration."""
    vehicle = models.ForeignKey(EmergencyVehicle, on_delete=models.CASCADE, related_name='location_logs')
    latitude = models.FloatField()
    longitude = models.FloatField()
    speed_kmh = models.FloatField(default=0.0)
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.vehicle.vehicle_id} @ [{self.latitude:.4f}, {self.longitude:.4f}] ({self.speed_kmh} km/h)"
