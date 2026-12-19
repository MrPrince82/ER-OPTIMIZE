from django.conf import settings
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.static import serve

urlpatterns = [
    path('', include('emergency_api.urls')),
]

if settings.STATICFILES_DIRS:
    urlpatterns.append(
        re_path(r'^static/(?P<path>.*)$', serve, {'document_root': str(settings.STATICFILES_DIRS[0])})
    )

if getattr(settings, 'ENABLE_DJANGO_ADMIN', False):
    urlpatterns.insert(0, path('admin/', admin.site.urls))