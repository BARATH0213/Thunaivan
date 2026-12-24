from django.urls import path

from . import nearby_views, views

app_name = 'requests'

urlpatterns = [
    path('browse/', views.browse_requests_view, name='browse'),
    path('live/', views.live_help_view, name='live_help'),
    path('community-board/', views.community_board_view, name='community_board'),
    path('offer-help/', views.offer_help_view, name='offer_help'),
    path('create/', views.request_create_view, name='create'),
    path('my-requests/', views.my_requests_view, name='my_requests'),
    # Nearby Help & GPS Navigation
    path('nearby/', nearby_views.nearby_hub_view, name='nearby_hub'),
    path('nearby/request/', nearby_views.request_nearby_help_view, name='request_nearby'),
    path('nearby/discover/', nearby_views.nearby_discover_json_view, name='nearby_discover'),
    path('nearby/<int:pk>/expand/', nearby_views.nearby_expand_radius_view, name='nearby_expand'),
    path('nearby/<int:pk>/retry/', nearby_views.nearby_retry_search_view, name='nearby_retry'),
    path('nearby/<int:pk>/respond/', nearby_views.nearby_respond_alert_view, name='nearby_respond'),
    path('nearby/<int:pk>/select/<int:alert_id>/', nearby_views.nearby_select_helper_view, name='nearby_select_helper'),
    path('nearby/<int:pk>/accept/', nearby_views.nearby_accept_alert_view, name='nearby_accept'),
    path('nearby/<int:pk>/decline/', nearby_views.nearby_decline_alert_view, name='nearby_decline'),
    path('nearby/<int:pk>/stop-sharing/', nearby_views.nearby_stop_sharing_view, name='nearby_stop_sharing'),
    path('nearby/<int:pk>/tracking/status/', nearby_views.nearby_tracking_status_view, name='nearby_tracking_status'),
    path('nearby/<int:pk>/tracking/update/', nearby_views.nearby_tracking_update_view, name='nearby_tracking_update'),
    path('nearby/<int:pk>/verify-pin/', nearby_views.nearby_verify_pin_view, name='nearby_verify_pin'),
    path('nearby/<int:pk>/enable-online/', nearby_views.nearby_switch_to_online_view, name='nearby_enable_online'),
    # Individual Request Routes
    path('<int:pk>/', views.request_detail_view, name='detail'),
    path('<int:pk>/edit/', views.request_edit_view, name='edit'),
    path('<int:pk>/delete/', views.request_delete_view, name='delete'),
    path('<int:pk>/status/', views.request_status_update_view, name='update_status'),
    path('<int:pk>/confirm-completion/', views.confirm_completion_view, name='confirm_completion'),
]
