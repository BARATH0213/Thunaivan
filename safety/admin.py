from django.contrib import admin

from .models import (
    AccountBan,
    EmergencyContactConfig,
    ModerationAction,
    ModerationAuditLog,
    ModeratorRole,
    ReportAssignment,
    ReportEvidence,
    SafetyCheckIn,
    SafetyNotification,
    TrustedContact,
    UserAppeal,
    UserBlock,
    UserReport,
    UserRestriction,
)


@admin.register(ModeratorRole)
class ModeratorRoleAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'is_active', 'assigned_by', 'created_at')
    list_filter = ('role', 'is_active')


@admin.register(UserReport)
class UserReportAdmin(admin.ModelAdmin):
    list_display = (
        'incident_id',
        'category',
        'priority',
        'moderation_level',
        'status',
        'suspicious_pattern_flag',
        'created_at',
    )
    list_filter = ('status', 'priority', 'moderation_level', 'suspicious_pattern_flag')
    search_fields = ('incident_id', 'reporter__username', 'reported_user__username')


@admin.register(ModerationAuditLog)
class ModerationAuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'actor', 'related_user', 'incident_id', 'created_at')
    search_fields = ('action', 'incident_id', 'reason')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(ReportEvidence)
admin.site.register(ReportAssignment)
admin.site.register(ModerationAction)
admin.site.register(UserRestriction)
admin.site.register(AccountBan)
admin.site.register(UserAppeal)
admin.site.register(UserBlock)
admin.site.register(SafetyNotification)
admin.site.register(EmergencyContactConfig)
admin.site.register(TrustedContact)
admin.site.register(SafetyCheckIn)
