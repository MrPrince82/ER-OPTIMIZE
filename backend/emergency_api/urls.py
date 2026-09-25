from django.urls import path
from .views import (
    FrontendAppView,
    EmergencyRequestCreateView,
    EmergencyStatusView,
    SimulationStepView,
    EmergencyTrackingView,
    VehicleLocationUpdateView,
    CitizenLocationUpdateView,
    EmergencyRouteRecalculateView,
    EmergencyNotificationsListView,
    CitizenRegisterView,
    CitizenLoginView,
    CitizenProfileView,
    CitizenSendOtpView,
    CitizenVerifyOtpView,
    AdminLoginView,
    AuthLogoutView,
    AdminOrganizationsView,
    AdminVerifyOrganizationView,
    OrganizationRegisterView,
    OrganizationLoginView,
    OrganizationDashboardView,
    OrganizationAddVehicleView,
    OrganizationVehicleStatusView,
    OrganizationUpdateCapacityView,
    OrganizationResetFleetView,
    AdminResetFleetView,
    TrafficPredictView,
    MLMetricsView,
    TrafficAnalyticsView,
    HospitalsListView,
    VehicleListView
)

urlpatterns = [
    # Frontend Single Page App
    path('', FrontendAppView.as_view(), name='frontend_app'),

    # Citizen Emergency Workflow & Lifecycle
    path('api/emergency/request/', EmergencyRequestCreateView.as_view(), name='emergency_create'),
    path('api/emergency/<int:pk>/status/', EmergencyStatusView.as_view(), name='emergency_status'),
    path('api/emergency/<int:pk>/step/', SimulationStepView.as_view(), name='emergency_step'),
    path('api/emergencies/<int:pk>/tracking/', EmergencyTrackingView.as_view(), name='emergency_tracking'),
    path('api/emergency/<int:pk>/recalculate-route/', EmergencyRouteRecalculateView.as_view(), name='emergency_recalculate_route'),
    path('api/emergency/<int:pk>/notifications/', EmergencyNotificationsListView.as_view(), name='emergency_notifications'),

    # Telemetry & Location Architecture
    path('api/vehicles/<str:vehicle_id>/location/', VehicleLocationUpdateView.as_view(), name='vehicle_location_update'),
    path('api/citizen/location/', CitizenLocationUpdateView.as_view(), name='citizen_location_update'),

    # Citizen Authentication, Profile & OTP Verification
    path('api/auth/register-citizen/', CitizenRegisterView.as_view(), name='auth_register_citizen'),
    path('api/auth/login-citizen/', CitizenLoginView.as_view(), name='auth_login_citizen'),
    path('api/citizen/profile/', CitizenProfileView.as_view(), name='citizen_profile'),
    path('api/auth/send-verification-otp/', CitizenSendOtpView.as_view(), name='auth_send_otp'),
    path('api/auth/verify-otp/', CitizenVerifyOtpView.as_view(), name='auth_verify_otp'),

    # Admin Governance
    path('api/auth/login-admin/', AdminLoginView.as_view(), name='auth_login_admin'),
    path('api/auth/logout/', AuthLogoutView.as_view(), name='auth_logout'),
    path('api/admin/organizations/', AdminOrganizationsView.as_view(), name='admin_organizations'),
    path('api/admin/verify-org/', AdminVerifyOrganizationView.as_view(), name='admin_verify_org'),
    path('api/admin/reset-fleet/', AdminResetFleetView.as_view(), name='admin_reset_fleet'),

    # Organization Portal & Fleet Operations
    path('api/auth/register-org/', OrganizationRegisterView.as_view(), name='auth_register_org'),
    path('api/auth/login-org/', OrganizationLoginView.as_view(), name='auth_login_org'),
    path('api/org/<int:pk>/dashboard/', OrganizationDashboardView.as_view(), name='org_dashboard'),
    path('api/org/<int:pk>/add-vehicle/', OrganizationAddVehicleView.as_view(), name='org_add_vehicle'),
    path('api/org/vehicle/<int:pk>/status/', OrganizationVehicleStatusView.as_view(), name='org_vehicle_status'),
    path('api/org/<int:pk>/update-capacity/', OrganizationUpdateCapacityView.as_view(), name='org_update_capacity'),
    path('api/org/<int:pk>/reset-fleet/', OrganizationResetFleetView.as_view(), name='org_reset_fleet'),

    # Traffic ML & Analytics
    path('api/traffic/predict/', TrafficPredictView.as_view(), name='traffic_predict'),
    path('api/traffic/model-metrics/', MLMetricsView.as_view(), name='traffic_model_metrics'),
    path('api/traffic/analytics/', TrafficAnalyticsView.as_view(), name='traffic_analytics'),
    path('api/hospitals/', HospitalsListView.as_view(), name='hospitals_list'),
    path('api/vehicles/', VehicleListView.as_view(), name='vehicles_list'),
]