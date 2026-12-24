"""
URL configuration for THUNAIVAN (துணைவன்).
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.http import HttpResponse

from core.views import service_worker_view

urlpatterns = [
    path('healthz/', lambda request: HttpResponse('ok', content_type='text/plain'), name='healthz'),
    path('sw.js', service_worker_view, name='service_worker'),
    path('django-admin/', admin.site.urls),
    path('', include('core.urls')),
    path('accounts/', include('accounts.urls')),
    path('requests/', include('requests.urls')),
    path('offers/', include('offers.urls')),
    path('messages/', include('messaging.urls')),
    path('notifications/', include('notifications.urls')),
    path('reviews/', include('reviews.urls')),
    path('appreciation/', include('appreciation.urls')),
    path('safety/', include('safety.urls')),
    path(
    'google3b0476dd98bbae57.html',
    lambda request: HttpResponse(
        'google-site-verification: google3b0476dd98bbae57.html',
        content_type='text/plain'
    ),
),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
