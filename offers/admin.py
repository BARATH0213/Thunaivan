from django.contrib import admin
from .models import HelpConnection, HelpOffer


@admin.register(HelpOffer)
class HelpOfferAdmin(admin.ModelAdmin):
    list_display = ('help_request', 'helper', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('help_request__title', 'helper__username', 'message')


@admin.register(HelpConnection)
class HelpConnectionAdmin(admin.ModelAdmin):
    list_display = ('help_request', 'seeker', 'helper', 'created_at', 'completed_at')
    search_fields = ('help_request__title', 'seeker__username', 'helper__username')
