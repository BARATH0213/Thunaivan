from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password

from .models import Profile
from .otp_utils import normalize_mobile_number


COUNTRY_CODE_CHOICES = [
    ('+91', 'India (+91)'),
    ('+1', 'USA / Canada (+1)'),
    ('+44', 'United Kingdom (+44)'),
    ('+65', 'Singapore (+65)'),
    ('+971', 'UAE (+971)'),
    ('+61', 'Australia (+61)'),
    ('+60', 'Malaysia (+60)'),
    ('+94', 'Sri Lanka (+94)'),
    ('+49', 'Germany (+49)'),
    ('+33', 'France (+33)'),
    ('+81', 'Japan (+81)'),
]


class EmailVerificationForm(forms.Form):
    email = forms.EmailField(
        required=True,
        label='Email Address',
        widget=forms.EmailInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'you@example.com',
                'autocomplete': 'email',
            }
        ),
    )

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                'An account with this email address is already registered. Please log in instead.'
            )
        return email


class OTPCodeForm(forms.Form):
    otp_code = forms.CharField(
        min_length=6,
        max_length=6,
        label='6-Digit Verification Code',
        widget=forms.TextInput(
            attrs={
                'class': 'form-control form-control-lg text-center fw-bold tracking-widest',
                'placeholder': '000000',
                'inputmode': 'numeric',
                'maxlength': '6',
                'autocomplete': 'one-time-code',
            }
        ),
    )

    def clean_otp_code(self):
        code = (self.cleaned_data.get('otp_code') or '').strip()
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError('Please enter a valid 6-digit numeric OTP.')
        return code


class CompleteRegistrationForm(forms.Form):
    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={'placeholder': 'Your full name'}),
    )
    verified_email = forms.EmailField(
        required=False,
        label='Verified Email Address',
        widget=forms.EmailInput(
            attrs={'readonly': 'readonly', 'class': 'form-control bg-light'}
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(attrs={'placeholder': 'Create a strong password'}),
    )
    confirm_password = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(attrs={'placeholder': 'Re-enter your password'}),
    )
    country = forms.CharField(
        max_length=100,
        label='Country',
        widget=forms.TextInput(attrs={'placeholder': 'e.g., India'}),
    )
    state = forms.CharField(
        max_length=100,
        label='State / Province',
        widget=forms.TextInput(attrs={'placeholder': 'e.g., Tamil Nadu'}),
    )
    city = forms.CharField(
        max_length=100,
        label='City',
        widget=forms.TextInput(attrs={'placeholder': 'e.g., Chennai'}),
    )
    profile_photo = forms.ImageField(
        required=False,
        label='Profile Picture (optional)',
    )
    skills = forms.CharField(
        max_length=300,
        required=False,
        label='Skills (optional)',
        widget=forms.TextInput(
            attrs={'placeholder': 'e.g., Python, Resume Review, Tamil'}
        ),
    )
    interests = forms.CharField(
        max_length=300,
        required=False,
        label='Interests (optional)',
        widget=forms.TextInput(
            attrs={'placeholder': 'Topics you want to learn or support'}
        ),
    )
    accept_terms = forms.BooleanField(
        required=True,
        label=(
            'I understand THUNAIVAN is a community helping platform, not an emergency '
            'service, and I agree to the community terms and guidelines.'
        ),
    )

    def __init__(self, *args, **kwargs):
        verified_email_display = kwargs.pop('verified_email_display', '')
        super().__init__(*args, **kwargs)
        if verified_email_display:
            self.fields['verified_email'].initial = verified_email_display
        for field_name, field in self.fields.items():
            if field_name == 'verified_email':
                continue
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_full_name(self):
        name = ' '.join((self.cleaned_data.get('full_name') or '').split())
        if len(name) < 2:
            raise forms.ValidationError('Please enter your full name.')
        return name

    def clean_profile_photo(self):
        photo = self.cleaned_data.get('profile_photo')
        if photo and hasattr(photo, 'size') and photo.size > 2 * 1024 * 1024:
            raise forms.ValidationError('Profile picture must be smaller than 2 MB.')
        return photo

    def clean(self):
        cleaned = super().clean()
        pwd = cleaned.get('password')
        confirm = cleaned.get('confirm_password')
        if pwd and confirm and pwd != confirm:
            self.add_error('confirm_password', 'Passwords do not match.')
        elif pwd:
            validate_password(pwd)
        return cleaned


class UserLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Email Address or Username'
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError as exc:
            identifier = (self.cleaned_data.get('username') or '').strip()
            pwd = self.cleaned_data.get('password') or ''
            if identifier and pwd:
                from django.db.models import Q
                from safety.models import AccountBan, UserRestriction
                from safety.services import expire_user_restrictions

                u = User.objects.filter(
                    Q(username__iexact=identifier) | Q(email__iexact=identifier)
                ).first()
                if u and u.check_password(pwd):
                    expire_user_restrictions(u)
                    u.refresh_from_db(fields=['is_active'])
                    if AccountBan.objects.filter(
                        user=u, status=AccountBan.STATUS_ACTIVE
                    ).exists():
                        raise forms.ValidationError(
                            'Your account has been permanently banned due to a policy violation. '
                            'You may submit an appeal via the Account Appeal page.'
                        )
                    if not u.is_active or UserRestriction.objects.filter(
                        user=u,
                        restriction_type=UserRestriction.TYPE_FULL_SUSPENSION,
                        is_active=True,
                    ).exists():
                        raise forms.ValidationError(
                            'Your account is currently suspended. '
                            'You may submit an appeal via the Account Appeal page.'
                        )
            raise exc


class UserUpdateForm(forms.ModelForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        qs = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = [
            'profile_photo',
            'country',
            'location',
            'community_chapter',
            'languages',
            'skills',
            'interests',
            'bio',
            'is_available_to_help',
            'is_impact_public',
        ]
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 4}),
            'community_chapter': forms.TextInput(
                attrs={'placeholder': 'e.g., Velachery, Anna University, Tambaram'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_profile_photo(self):
        photo = self.cleaned_data.get('profile_photo')
        if photo and hasattr(photo, 'size'):
            if photo.size > 2 * 1024 * 1024:
                raise forms.ValidationError('Profile photo must be smaller than 2 MB.')
        return photo


class NearbyHelperSettingsForm(forms.ModelForm):
    latitude = forms.DecimalField(
        max_digits=9, decimal_places=6, required=False, widget=forms.HiddenInput()
    )
    longitude = forms.DecimalField(
        max_digits=9, decimal_places=6, required=False, widget=forms.HiddenInput()
    )

    class Meta:
        model = Profile
        fields = [
            'is_available_for_nearby_help',
            'nearby_notifications_enabled',
            'nearby_status',
            'service_radius_km',
            'preferred_service_area',
            'preferred_service_categories',
            'share_approx_location_on_map',
            'latitude',
            'longitude',
        ]
        widgets = {
            'preferred_service_categories': forms.CheckboxSelectMultiple(),
            'preferred_service_area': forms.TextInput(
                attrs={'placeholder': 'e.g., Adyar, Chennai or Downtown Toronto'}
            ),
        }
        labels = {
            'is_available_for_nearby_help': 'Available for Nearby Help',
            'nearby_notifications_enabled': 'Enable Nearby Help Notifications',
            'nearby_status': 'Current Availability Status',
            'service_radius_km': 'Maximum Service Radius (up to 10 KM)',
            'preferred_service_area': 'Preferred Service Area (Neighborhood / City)',
            'preferred_service_categories': 'Preferred Service Categories (leave unchecked for all)',
            'share_approx_location_on_map': 'Allow showing my approximate (anonymized) pin on discovery maps',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs['class'] = 'form-select'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean(self):
        from requests.nearby_utils import validate_coordinates

        cleaned = super().clean()
        lat_raw = cleaned.get('latitude')
        lon_raw = cleaned.get('longitude')

        if lat_raw not in (None, '') or lon_raw not in (None, ''):
            lat, lon = validate_coordinates(lat_raw, lon_raw)
            if lat is None or lon is None:
                raise forms.ValidationError('Provided GPS coordinates are invalid.')
            cleaned['latitude'] = lat
            cleaned['longitude'] = lon

        is_avail = cleaned.get('is_available_for_nearby_help')
        if is_avail and (cleaned.get('latitude') is None or cleaned.get('longitude') is None):
            raise forms.ValidationError(
                'Please detect or pick your service area on the map before enabling Available for Nearby Help.'
            )
        radius = cleaned.get('service_radius_km')
        if radius and radius > 10:
            raise forms.ValidationError('Service radius cannot exceed 10 KM.')
        return cleaned
