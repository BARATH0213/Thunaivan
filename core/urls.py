from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = 'core'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('about/', views.about_view, name='about'),
    path('how-it-works/', views.how_it_works_view, name='how_it_works'),
    path('contact/', views.contact_view, name='contact'),
    path('privacy-policy/', views.privacy_policy_view, name='privacy_policy'),
    path('terms/', views.terms_view, name='terms'),
    path('community-guidelines/', views.community_guidelines_view, name='community_guidelines'),
    path('help-centre/', views.help_centre_view, name='help_centre'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('report/', views.report_content_view, name='report'),
    path('uat-gate/', views.uat_gate_view, name='uat_gate'),
    path('set-language/', views.set_language_view, name='set_language'),
    # Official Admin Portal (/admin-portal/)
    path('admin-portal/', views.admin_dashboard_view, name='admin_dashboard'),
    path('admin-portal/users/', views.admin_users_view, name='admin_users'),
    path(
        'admin-portal/users/<int:user_id>/',
        views.admin_user_detail_view,
        name='admin_user_detail',
    ),
    path(
        'admin-portal/users/<int:user_id>/toggle/',
        views.admin_toggle_user_active_view,
        name='admin_toggle_user',
    ),
    path(
        'admin-portal/notifications/',
        views.admin_notifications_view,
        name='admin_notifications',
    ),
    path(
        'admin-portal/notifications/<int:pk>/read/',
        views.admin_notification_read_view,
        name='admin_notification_read',
    ),
    path(
        'admin-portal/notifications/mark-all-read/',
        views.admin_notifications_mark_all_read_view,
        name='admin_notifications_mark_all_read',
    ),
    path('admin-portal/requests/', views.admin_requests_view, name='admin_requests'),
    path(
        'admin-portal/requests/<int:pk>/toggle/',
        views.admin_toggle_request_active_view,
        name='admin_toggle_request',
    ),
    path('admin-portal/offers/', views.admin_offers_view, name='admin_offers'),
    path('admin-portal/nearby-help/', views.admin_nearby_requests_view, name='admin_nearby_requests'),
    path(
        'admin-portal/categories/',
        views.admin_categories_view,
        name='admin_categories',
    ),
    path(
        'admin-portal/categories/<int:pk>/delete/',
        views.admin_delete_category_view,
        name='admin_delete_category',
    ),
    path('admin-portal/reports/', views.admin_reports_view, name='admin_reports'),
    path(
        'admin-portal/reports/<int:pk>/update/',
        views.admin_update_report_view,
        name='admin_update_report',
    ),
    path('admin-portal/contacts/', views.admin_contacts_view, name='admin_contacts'),
    path(
        'admin-portal/contacts/<int:pk>/toggle/',
        views.admin_toggle_contact_resolved_view,
        name='admin_toggle_contact',
    ),
    path('admin-portal/activity-logs/', views.admin_activity_logs_view, name='admin_activity_logs'),
    path('admin-portal/settings/', views.admin_system_settings_view, name='admin_settings'),
    # Backwards-compatible aliases from /admin-dashboard/ -> /admin-portal/
    path('admin-dashboard/', RedirectView.as_view(pattern_name='core:admin_dashboard', permanent=False)),
    path('admin-dashboard/users/', RedirectView.as_view(pattern_name='core:admin_users', permanent=False)),
    path('admin-dashboard/users/<int:user_id>/', RedirectView.as_view(pattern_name='core:admin_user_detail', permanent=False)),
    path('admin-dashboard/notifications/', RedirectView.as_view(pattern_name='core:admin_notifications', permanent=False)),
    path('admin-dashboard/requests/', RedirectView.as_view(pattern_name='core:admin_requests', permanent=False)),
    path('admin-dashboard/nearby-help/', RedirectView.as_view(pattern_name='core:admin_nearby_requests', permanent=False)),
    path('admin-dashboard/categories/', RedirectView.as_view(pattern_name='core:admin_categories', permanent=False)),
    path('admin-dashboard/reports/', RedirectView.as_view(pattern_name='core:admin_reports', permanent=False)),
    path('admin-dashboard/contacts/', RedirectView.as_view(pattern_name='core:admin_contacts', permanent=False)),
]
