import os

from django import forms

from .models import (
    SafetyCheckIn,
    TrustedContact,
    UserAppeal,
    UserReport,
    UserRestriction,
)

ALLOWED_EVIDENCE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.pdf', '.txt'}
MAX_EVIDENCE_BYTES = 5 * 1024 * 1024


def _validate_evidence_file(uploaded_file):
    if not uploaded_file:
        return uploaded_file
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_EVIDENCE_EXTS:
        raise forms.ValidationError(
            'Allowed file types: PNG, JPG, JPEG, WEBP, PDF, TXT.'
        )
    if uploaded_file.size > MAX_EVIDENCE_BYTES:
        raise forms.ValidationError('Evidence file must be 5 MB or smaller.')
    return uploaded_file


class UserReportForm(forms.ModelForm):
    evidence_file = forms.FileField(
        required=False,
        label='Optional Evidence Upload (Screenshot / PDF, max 5 MB)',
    )

    class Meta:
        model = UserReport
        fields = [
            'category',
            'incident_description',
            'incident_datetime',
            'location_text',
            'additional_info',
            'immediate_safety_concern',
        ]
        widgets = {
            'incident_description': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': 'Describe what happened clearly and factually...',
                }
            ),
            'incident_datetime': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'location_text': forms.TextInput(
                attrs={'placeholder': 'Optional general location (if relevant)'}
            ),
            'additional_info': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Any helpful context for moderators...',
                }
            ),
        }
        labels = {
            'category': 'Report Category',
            'incident_description': 'Incident Description',
            'incident_datetime': 'Incident Date and Time (optional)',
            'location_text': 'Location (optional, voluntarily supplied)',
            'additional_info': 'Additional Information (optional)',
            'immediate_safety_concern': 'Immediate Safety Concern',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_incident_description(self):
        desc = (self.cleaned_data.get('incident_description') or '').strip()
        if len(desc) < 15:
            raise forms.ValidationError(
                'Please provide at least 15 characters describing the incident.'
            )
        return desc

    def clean_evidence_file(self):
        return _validate_evidence_file(self.cleaned_data.get('evidence_file'))


class UserRestrictionForm(forms.ModelForm):
    duration_days = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=365,
        initial=7,
        label='Duration (days, leave empty for manual review)',
    )

    class Meta:
        model = UserRestriction
        fields = ['restriction_type', 'reason', 'moderator_notes']
        widgets = {
            'reason': forms.Textarea(attrs={'rows': 3}),
            'moderator_notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'


class UserAppealForm(forms.ModelForm):
    class Meta:
        model = UserAppeal
        fields = [
            'incident_id_input',
            'appeal_reason',
            'additional_explanation',
            'supporting_evidence',
        ]
        widgets = {
            'incident_id_input': forms.TextInput(
                attrs={'placeholder': 'e.g., THU-2026-00001 (optional)'}
            ),
            'appeal_reason': forms.TextInput(
                attrs={'placeholder': 'Short summary of your appeal'}
            ),
            'additional_explanation': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': 'Explain clearly why this restriction or ban should be reviewed...',
                }
            ),
        }
        labels = {
            'incident_id_input': 'Related Incident ID (if known)',
            'appeal_reason': 'Appeal Reason',
            'additional_explanation': 'Additional Explanation',
            'supporting_evidence': 'Supporting Evidence (optional, max 5 MB)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_supporting_evidence(self):
        return _validate_evidence_file(self.cleaned_data.get('supporting_evidence'))


class TrustedContactForm(forms.ModelForm):
    class Meta:
        model = TrustedContact
        fields = ['name', 'relationship', 'email', 'phone_number', 'notify_on_checkin_miss']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Trusted contact name'}),
            'relationship': forms.TextInput(attrs={'placeholder': 'e.g., Parent, Sibling, Friend'}),
            'email': forms.EmailInput(attrs={'placeholder': 'contact@example.com'}),
            'phone_number': forms.TextInput(attrs={'placeholder': '+91 9876543210'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'


class SafetyCheckInForm(forms.ModelForm):
    DURATION_CHOICES = [
        (15, '15 Minutes'),
        (30, '30 Minutes'),
        (60, '1 Hour'),
        (120, '2 Hours'),
    ]
    duration_minutes = forms.TypedChoiceField(
        choices=DURATION_CHOICES,
        coerce=int,
        label='Check-In Duration',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = SafetyCheckIn
        fields = ['duration_minutes', 'note']
        widgets = {
            'note': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Optional note (e.g., Meeting for laptop help)'}
            )
        }
