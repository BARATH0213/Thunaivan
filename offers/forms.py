from django import forms

from .models import HelpOffer


class HelpOfferForm(forms.ModelForm):
    service_type = forms.ChoiceField(
        choices=[('free', 'Free Help'), ('paid', 'Paid Help')],
        required=False,
        initial='free',
        label='Offer Type (Free / Paid)',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = HelpOffer
        fields = ['message', 'service_type', 'proposed_amount', 'availability']
        widgets = {
            'message': forms.Textarea(
                attrs={
                    'rows': 4,
                    'class': 'form-control',
                    'placeholder': (
                        'Introduce yourself and explain how you can help with this request...'
                    ),
                }
            ),
            'proposed_amount': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'Optional fee/estimate (only if Paid Help)',
                }
            ),
            'availability': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'e.g., Weekdays after 6 PM, or Flexible',
                }
            ),
        }
        labels = {
            'message': 'How can you help?',
            'proposed_amount': 'Proposed Amount (if Paid)',
            'availability': 'Your Availability (optional)',
        }

    def clean_message(self):
        msg = self.cleaned_data.get('message', '').strip()
        if len(msg) < 15:
            raise forms.ValidationError(
                'Please write at least 15 characters explaining how you can help.'
            )
        return msg

    def clean_service_type(self):
        return self.cleaned_data.get('service_type') or 'free'
