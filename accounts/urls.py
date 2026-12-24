from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from .forms import UserLoginForm
from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_phone_view, name='register'),
    path('register/verify-otp/', views.register_verify_otp_view, name='register_verify_otp'),
    path('register/resend-otp/', views.register_resend_otp_view, name='register_resend_otp'),
    path('register/complete/', views.register_complete_view, name='register_complete'),
    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='accounts/login.html',
            authentication_form=UserLoginForm,
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='accounts/password_reset_form.html',
            email_template_name='accounts/password_reset_email.html',
            subject_template_name='accounts/password_reset_subject.txt',
            success_url=reverse_lazy('accounts:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html'
        ),
        name='password_reset_done',
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/password_reset_confirm.html',
            success_url=reverse_lazy('accounts:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_complete.html'
        ),
        name='password_reset_complete',
    ),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.profile_edit_view, name='profile_edit'),
    path('nearby-settings/', views.nearby_settings_view, name='nearby_settings'),
    path('nearby-settings/clear-location/', views.nearby_clear_location_view, name='nearby_clear_location'),
    path('toggle-live/', views.toggle_live_availability_view, name='toggle_live'),
    path('helpers/', views.helpers_directory_view, name='helpers_directory'),
    path('users/<str:username>/', views.public_profile_view, name='public_profile'),
]
