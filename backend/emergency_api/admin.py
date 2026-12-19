from django.contrib import admin
from .models import CommonIncident, EmergencyEvidence, EmergencyRequest

admin.site.register(CommonIncident)
admin.site.register(EmergencyEvidence)
admin.site.register(EmergencyRequest)
