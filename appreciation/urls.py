from django.urls import path

from . import views

app_name = 'appreciation'

urlpatterns = [
    path('impact/', views.my_impact_profile_view, name='my_impact'),
    path('impact/privacy/', views.toggle_impact_privacy_view, name='toggle_privacy'),
    path('impact-wall/', views.impact_wall_view, name='impact_wall'),
    path('verify/', views.verify_certificate_view, name='verify_certificate'),
    path(
        'certificates/<str:certificate_id>/download/',
        views.download_certificate_view,
        name='download_certificate',
    ),
    path(
        'stories/submit/<int:contribution_id>/',
        views.submit_impact_story_view,
        name='submit_story',
    ),
    path(
        'stories/<int:pk>/consent/',
        views.grant_story_permission_view,
        name='story_consent',
    ),
    # Admin Appreciation Management
    path('admin/', views.admin_appreciation_view, name='admin_dashboard'),
    path(
        'admin/levels/<int:pk>/edit/',
        views.admin_edit_level_view,
        name='admin_edit_level',
    ),
    path(
        'admin/contributions/<int:pk>/moderate/',
        views.admin_moderate_contribution_view,
        name='admin_moderate_contribution',
    ),
    path(
        'admin/achievements/<int:pk>/revoke/',
        views.admin_revoke_achievement_view,
        name='admin_revoke_achievement',
    ),
    path(
        'admin/certificates/<int:pk>/replace/',
        views.admin_replace_certificate_view,
        name='admin_replace_certificate',
    ),
    path(
        'admin/stories/<int:pk>/moderate/',
        views.admin_moderate_story_view,
        name='admin_moderate_story',
    ),
    path(
        'admin/monthly/add/',
        views.admin_monthly_recognition_view,
        name='admin_add_monthly',
    ),
]
