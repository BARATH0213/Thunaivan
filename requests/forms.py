from django import forms

from .models import HelpCategory, HelpRequest, NearbyHelpConfig
from .nearby_utils import INITIAL_RADIUS_KM, MAX_NEARBY_RADIUS_KM, validate_coordinates


class HelpRequestForm(forms.ModelForm):
    service_type = forms.ChoiceField(
        choices=HelpRequest.SERVICE_TYPE_CHOICES,
        required=False,
        initial=HelpRequest.SERVICE_FREE,
        label='Free / Paid / Either',
        help_text='Both Free Help and Paid Help receive equal appreciation recognition.',
    )
    help_mode = forms.ChoiceField(
        choices=HelpRequest.HELP_MODE_CHOICES,
        required=False,
        initial='online',
        label='Type of Help',
    )
    urgency_level = forms.ChoiceField(
        choices=HelpRequest.URGENCY_CHOICES,
        required=False,
        initial=HelpRequest.URGENCY_MEDIUM,
        label='Urgency',
    )

    class Meta:
        model = HelpRequest
        fields = [
            'title',
            'category',
            'description',
            'help_mode',
            'service_type',
            'country',
            'location',
            'community_chapter',
            'preferred_language',
            'urgency_level',
            'attachment',
        ]
        widgets = {
            'title': forms.TextInput(
                attrs={'placeholder': 'e.g., Need help reviewing my Python Django project'}
            ),
            'description': forms.Textarea(
                attrs={
                    'rows': 5,
                    'placeholder': (
                        'Explain what you need help with, your current progress, and '
                        'any helpful context. Do not share private phone numbers, '
                        'home addresses, passwords, or bank details.'
                    ),
                }
            ),
            'country': forms.TextInput(attrs={'placeholder': 'e.g., India, Canada, Global/Remote'}),
            'location': forms.TextInput(attrs={'placeholder': 'Optional city or Online/Remote'}),
            'preferred_language': forms.TextInput(
                attrs={'placeholder': 'e.g., English, Tamil, Hindi'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_title(self):
        title = self.cleaned_data.get('title', '').strip()
        if len(title) < 8:
            raise forms.ValidationError('Please enter a clear title (at least 8 characters).')
        return title

    def clean_description(self):
        description = self.cleaned_data.get('description', '').strip()
        if len(description) < 20:
            raise forms.ValidationError(
                'Please describe your request in more detail (at least 20 characters).'
            )
        return description

    def clean_service_type(self):
        return self.cleaned_data.get('service_type') or HelpRequest.SERVICE_FREE

    def clean_help_mode(self):
        return self.cleaned_data.get('help_mode') or 'online'

    def clean_urgency_level(self):
        return self.cleaned_data.get('urgency_level') or HelpRequest.URGENCY_MEDIUM

    def clean_attachment(self):
        att = self.cleaned_data.get('attachment')
        if att and hasattr(att, 'size') and att.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Attachment must be 5 MB or smaller.')
        return att


class HelpCategoryForm(forms.ModelForm):
    class Meta:
        model = HelpCategory
        fields = ['name', 'description', 'icon']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'icon': forms.TextInput(attrs={'placeholder': 'bi-life-preserver'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class NearbyHelpRequestForm(forms.ModelForm):
    latitude = forms.DecimalField(
        max_digits=9,
        decimal_places=6,
        widget=forms.HiddenInput(),
    )
    longitude = forms.DecimalField(
        max_digits=9,
        decimal_places=6,
        widget=forms.HiddenInput(),
    )
    location_consent_given = forms.BooleanField(
        required=True,
        label=(
            'I confirm this map location and consent to share my exact coordinates '
            'only with the helper who accepts my request (until completed, cancelled, '
            'expired, or I stop sharing).'
        ),
    )

    service_type = forms.ChoiceField(
        choices=HelpRequest.SERVICE_TYPE_CHOICES,
        required=False,
        initial=HelpRequest.SERVICE_FREE,
        label='Service Type',
    )

    class Meta:
        model = HelpRequest
        fields = [
            'category',
            'service_type',
            'title',
            'description',
            'landmark_note',
            'community_chapter',
            'urgency_level',
            'latitude',
            'longitude',
            'location_consent_given',
        ]
        widgets = {
            'title': forms.TextInput(
                attrs={'placeholder': 'e.g., Need quick tech help or local assistance nearby'}
            ),
            'landmark_note': forms.TextInput(
                attrs={'placeholder': 'e.g., Opposite Metro Gate B, Blue Honda Activa (shared only after you accept a helper)'}
            ),
            'community_chapter': forms.TextInput(
                attrs={'placeholder': 'Optional area/campus chapter, e.g., Velachery, Anna University'}
            ),
            'description': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': (
                        'Explain what help you need and any helpful context. '
                        'Search always starts at 5 KM and can expand to 7 KM and 10 KM (Max). '
                        'THUNAIVAN is not an emergency service.'
                    ),
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_title(self):
        title = self.cleaned_data.get('title', '').strip()
        if len(title) < 8:
            raise forms.ValidationError('Please enter a clear title (at least 8 characters).')
        return title

    def clean_description(self):
        description = self.cleaned_data.get('description', '').strip()
        if len(description) < 20:
            raise forms.ValidationError(
                'Please describe your request in more detail (at least 20 characters).'
            )
        return description

    def clean_service_type(self):
        return self.cleaned_data.get('service_type') or HelpRequest.SERVICE_FREE

    def clean_urgency_level(self):
        return self.cleaned_data.get('urgency_level') or HelpRequest.URGENCY_MEDIUM

    def clean(self):
        cleaned = super().clean()
        lat, lon = validate_coordinates(
            cleaned.get('latitude'), cleaned.get('longitude')
        )
        if lat is None or lon is None:
            raise forms.ValidationError(
                'Valid GPS coordinates are required. Please allow location access or pick a spot on the map and confirm.'
            )
        cleaned['latitude'] = lat
        cleaned['longitude'] = lon
        return cleaned


class NearbyHelpConfigForm(forms.ModelForm):
    class Meta:
        model = NearbyHelpConfig
        fields = ['expansion_wait_minutes', 'max_radius_km']
        labels = {
            'expansion_wait_minutes': 'Waiting Period Before Expansion (minutes)',
            'max_radius_km': 'Maximum Search Radius (KM, strictly capped at 10 KM)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_max_radius_km(self):
        radius = self.cleaned_data.get('max_radius_km')
        if radius is None or radius > MAX_NEARBY_RADIUS_KM:
            raise forms.ValidationError(
                'Maximum radius cannot exceed 10 KM (business rule: 5 KM -> 7 KM -> 10 KM max).'
            )
        if radius < INITIAL_RADIUS_KM:
            raise forms.ValidationError('Maximum radius cannot be less than 5 KM.')
        return radius
