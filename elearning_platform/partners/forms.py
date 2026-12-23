from django import forms

from .models import Partner


class PartnerForm(forms.ModelForm):
    class Meta:
        model = Partner
        fields = ["name", "logo", "logo_url", "website", "category", "status", "start_year", "end_year",
                  "description", "projects", "display_order", "is_visible"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "projects": forms.Textarea(attrs={"rows": 4, "placeholder": "English training for 40 staff (2024)\nTeacher workshop series"}),
            "start_year": forms.NumberInput(attrs={"placeholder": "e.g. 2023"}),
            "end_year": forms.NumberInput(attrs={"placeholder": "Leave empty if ongoing"}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }
        labels = {"logo_url": "Logo link", "is_visible": "Show on the website"}

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and hasattr(logo, "size") and logo.size > 2 * 1024 * 1024:
            raise forms.ValidationError("The logo must be smaller than 2 MB.")
        return logo
