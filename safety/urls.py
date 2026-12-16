from django.urls import path

from . import views

app_name = 'safety'

urlpatterns = [
    # User Portal: Safety Centre, Emergency, Trusted Contacts, Check-ins, Blocking, Reporting, Appeals
    path('', views.safety_centre_view, name='centre'),
    path('emergency/', views.emergency_assistance_view, name='emergency'),
    path('trusted-contacts/add/', views.add_trusted_contact_view, name='add_trusted_contact'),
    path('trusted-contacts/<int:pk>/delete/', views.delete_trusted_contact_view, name='delete_trusted_contact'),
    path('check-in/start/', views.start_checkin_view, name='start_checkin'),
    path('check-in/<int:pk>/<str:action>/', views.checkin_action_view, name='checkin_action'),
    path('blocked/', views.blocked_users_view, name='blocked_users'),
    path('block/<int:user_id>/', views.block_user_view, name='block_user'),
    path('unblock/<int:user_id>/', views.unblock_user_view, name='unblock_user'),
    path('report/', views.report_user_view, name='report_user'),
    path('my-reports/', views.my_reports_view, name='my_reports'),
    path('appeals/', views.appeals_view, name='appeals'),
    path('appeal-access/', views.appeal_access_view, name='appeal_access'),
    # Admin Trust & Safety Portal
    path('admin/', views.admin_trust_dashboard_view, name='admin_trust_dashboard'),
    path('admin/reports/<int:pk>/', views.admin_report_detail_view, name='admin_report_detail'),
    path(
        'admin/evidence/<int:evidence_id>/download/',
        views.download_report_evidence_view,
        name='download_evidence',
    ),
    path(
        'admin/reports/<int:report_id>/restrict/',
        views.admin_apply_restriction_view,
        name='admin_apply_restriction',
    ),
    path(
        'admin/restrictions/<int:pk>/lift/',
        views.admin_lift_restriction_view,
        name='admin_lift_restriction',
    ),
    path(
        'admin/reports/<int:report_id>/ban/',
        views.admin_request_ban_view,
        name='admin_request_ban',
    ),
    path(
        'admin/bans/<int:ban_id>/approve/',
        views.admin_approve_ban_view,
        name='admin_approve_ban',
    ),
    path('admin/appeals/', views.admin_appeals_view, name='admin_appeals'),
    path(
        'admin/appeals/<int:appeal_id>/decide/',
        views.admin_decide_appeal_view,
        name='admin_decide_appeal',
    ),
    path('admin/audit-logs/', views.admin_audit_logs_view, name='admin_audit_logs'),
    path('admin/roles/', views.admin_roles_view, name='admin_roles'),
]
