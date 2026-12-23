from django import forms

from .models import Article


class ArticleForm(forms.ModelForm):
    class Meta:
        model = Article
        fields = ["title", "summary", "body", "category", "cover_image", "cover_image_url",
                  "is_featured", "published_at", "slug"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control form-control-lg", "placeholder": "Article title"}),
            "summary": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "body": forms.Textarea(attrs={"class": "form-control font-monospace", "rows": 20, "id": "articleBody"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "cover_image": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "cover_image_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://…"}),
            "is_featured": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "published_at": forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"},
                                                format="%Y-%m-%dT%H:%M"),
            "slug": forms.TextInput(attrs={"class": "form-control"}),
        }
        labels = {"cover_image_url": "Cover image link", "is_featured": "Feature on the News page",
                  "published_at": "Publication date", "slug": "Web address"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["published_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["body"].help_text = ""

    def clean_cover_image(self):
        image = self.cleaned_data.get("cover_image")
        if image and hasattr(image, "size") and image.size > 3 * 1024 * 1024:
            raise forms.ValidationError("The cover image must be smaller than 3 MB.")
        return image

    def clean_slug(self):
        from django.utils.text import slugify
        slug = slugify(self.cleaned_data.get("slug") or "")
        if slug and Article.objects.filter(slug=slug).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another article already uses this web address.")
        return slug
