from django.contrib import admin
from .models import HelpCategory, HelpRequest, NearbyHelpConfig, NearbyHelperAlert


@admin.register(HelpCategory)
class HelpCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'icon', 'created_at')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name',)


@admin.register(HelpRequest)
class HelpRequestAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'seeker',
        'category',
        'is_nearby_request',
        'status',
        'is_active',
        'created_at',
    )
    list_filter = ('status', 'is_nearby_request', 'category', 'is_active', 'country')
    search_fields = ('title', 'description', 'seeker__username', 'country')


@admin.register(NearbyHelperAlert)
class NearbyHelperAlertAdmin(admin.ModelAdmin):
    list_display = (
        'help_request',
        'helper',
        'distance_km',
        'status',
        'can_view_exact_location',
        'created_at',
    )
    list_filter = ('status', 'can_view_exact_location', 'created_at')
    search_fields = ('help_request__title', 'helper__username')


@admin.register(NearbyHelpConfig)
class NearbyHelpConfigAdmin(admin.ModelAdmin):
    list_display = ('expansion_wait_minutes', 'max_radius_km', 'updated_at')
