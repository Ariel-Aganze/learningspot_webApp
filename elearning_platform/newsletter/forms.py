from django import forms

from .models import Newsletter


class SubscribeForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={
        "class": "form-control", "placeholder": "Your email address", "autocomplete": "email"}))
    name = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={
        "class": "form-control", "placeholder": "Your name (optional)", "autocomplete": "name"}))
    # Hidden from people; bots fill it in.
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={
        "tabindex": "-1", "autocomplete": "off", "class": "d-none", "aria-hidden": "true"}))

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class NewsletterForm(forms.ModelForm):
    class Meta:
        model = Newsletter
        fields = ["subject", "body"]
        widgets = {
            "subject": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. New French course starts in March"}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 14,
                                          "placeholder": "Hello,\n\nWrite your update here…"}),
        }
