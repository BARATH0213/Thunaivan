from django.contrib import admin
from .models import ContactMessage, Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ('report_type', 'reason', 'reporter', 'status', 'created_at')
    list_filter = ('report_type', 'reason', 'status', 'created_at')
    search_fields = ('reporter__username', 'details', 'admin_notes')


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'name', 'email', 'is_resolved', 'created_at')
    list_filter = ('is_resolved', 'created_at')
    search_fields = ('name', 'email', 'subject', 'message')
