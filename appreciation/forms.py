from django import forms

from .models import AchievementLevel, ImpactStory, MonthlyRecognition


class ImpactStoryForm(forms.ModelForm):
    seeker_permission_granted = forms.BooleanField(
        required=True,
        label='I give permission to display this thank-you message on the public THUNAIVAN Impact Wall (once the helper and moderator also approve).',
    )

    class Meta:
        model = ImpactStory
        fields = ['thank_you_message', 'seeker_permission_granted']
        widgets = {
            'thank_you_message': forms.Textarea(
                attrs={
                    'rows': 4,
                    'placeholder': 'Share how this helper supported you (no private phone numbers, emails, or addresses)...',
                }
            )
        }
        labels = {'thank_you_message': 'Your Appreciation Message'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean_thank_you_message(self):
        msg = self.cleaned_data.get('thank_you_message', '').strip()
        if len(msg) < 15:
            raise forms.ValidationError(
                'Please write at least 15 characters of appreciation.'
            )
        return msg


class AchievementLevelConfigForm(forms.ModelForm):
    class Meta:
        model = AchievementLevel
        fields = [
            'title',
            'min_contributions',
            'badge_style',
            'description',
            'congratulatory_message',
            'is_active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 2}),
            'congratulatory_message': forms.Textarea(attrs={'rows': 4}),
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


class MonthlyRecognitionForm(forms.ModelForm):
    class Meta:
        model = MonthlyRecognition
        fields = [
            'month',
            'recognition_type',
            'user',
            'title',
            'summary',
            'is_published',
        ]
        widgets = {
            'month': forms.DateInput(attrs={'type': 'date'}),
            'summary': forms.Textarea(attrs={'rows': 3}),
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
