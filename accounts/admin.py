from django.contrib import admin
from .models import (
    EmailOTPVerification,
    OTPVerification,
    Profile,
    RegistrationAuthorization,
)


@admin.register(EmailOTPVerification)
class EmailOTPVerificationAdmin(admin.ModelAdmin):
    list_display = ('email', 'attempt_count', 'is_verified', 'is_invalidated', 'expires_at', 'created_at')
    list_filter = ('is_verified', 'is_invalidated')
    search_fields = ('email',)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'mobile_number',
        'mobile_verified',
        'country',
        'is_available_to_help',
        'created_at',
    )
    list_filter = ('mobile_verified', 'country', 'is_available_to_help')
    search_fields = (
        'user__username',
        'user__first_name',
        'user__last_name',
        'mobile_number',
        'skills',
        'country',
    )


@admin.register(OTPVerification)
class OTPVerificationAdmin(admin.ModelAdmin):
    list_display = (
        'mobile_number',
        'attempt_count',
        'is_verified',
        'is_invalidated',
        'expires_at',
        'created_at',
    )
    list_filter = ('is_verified', 'is_invalidated')
    search_fields = ('mobile_number',)


@admin.register(RegistrationAuthorization)
class RegistrationAuthorizationAdmin(admin.ModelAdmin):
    list_display = ('mobile_number', 'is_used', 'expires_at', 'created_at')
    list_filter = ('is_used',)
    search_fields = ('mobile_number',)
