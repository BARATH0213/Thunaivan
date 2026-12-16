from django.contrib import admin

from .models import (
    AchievementAuditLog,
    AchievementLevel,
    AchievementNotification,
    AppreciationCertificate,
    ImpactStory,
    MonthlyRecognition,
    UserAchievement,
    UserContribution,
)


@admin.register(AchievementLevel)
class AchievementLevelAdmin(admin.ModelAdmin):
    list_display = ('level_number', 'title', 'min_contributions', 'badge_style', 'is_active')
    list_editable = ('min_contributions', 'is_active')


@admin.register(UserContribution)
class UserContributionAdmin(admin.ModelAdmin):
    list_display = ('helper', 'seeker', 'help_request', 'service_type', 'status', 'is_verified', 'verified_at')
    list_filter = ('service_type', 'status', 'is_verified')
    search_fields = ('helper__username', 'seeker__username', 'help_request__title')


@admin.register(UserAchievement)
class UserAchievementAdmin(admin.ModelAdmin):
    list_display = ('user', 'level', 'contribution_count_at_award', 'is_revoked', 'awarded_at')
    list_filter = ('level', 'is_revoked')


@admin.register(AppreciationCertificate)
class AppreciationCertificateAdmin(admin.ModelAdmin):
    list_display = ('certificate_id', 'recipient_name', 'level', 'total_contributions', 'is_active', 'issued_at')
    list_filter = ('level', 'is_active', 'is_replacement')
    search_fields = ('certificate_id', 'recipient_name', 'user__username')


@admin.register(AchievementNotification)
class AchievementNotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'title', 'is_level_up', 'is_celebration_shown', 'is_read', 'created_at')
    list_filter = ('is_level_up', 'is_celebration_shown', 'is_read')


@admin.register(ImpactStory)
class ImpactStoryAdmin(admin.ModelAdmin):
    list_display = ('helper', 'seeker', 'category', 'service_type', 'is_approved', 'is_featured', 'completion_date')
    list_filter = ('is_approved', 'is_featured', 'service_type', 'category')


@admin.register(MonthlyRecognition)
class MonthlyRecognitionAdmin(admin.ModelAdmin):
    list_display = ('month', 'recognition_type', 'user', 'title', 'is_published')
    list_filter = ('recognition_type', 'is_published', 'month')


@admin.register(AchievementAuditLog)
class AchievementAuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'target_user', 'admin_user', 'created_at')
    search_fields = ('action', 'reason', 'target_user__username')
