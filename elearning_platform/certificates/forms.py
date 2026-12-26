from django import forms

from accounts.models import User
from courses.models import Course

from .models import Certificate, CertificateProgram
from .services import admins_who_can_sign, display_name, teachers_who_can_sign


class PersonChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return display_name(obj)


class CertificateEditForm(forms.ModelForm):
    """What an admin can correct before issuing."""
    teacher = PersonChoiceField(queryset=User.objects.none(), required=False,
                                empty_label="No teacher (LearningSpot signature only)",
                                help_text="Only teachers who have uploaded a signature are listed.")
    signer = PersonChoiceField(queryset=User.objects.none(), required=False,
                               empty_label="Choose who signs for LearningSpot",
                               label="Signed for LearningSpot by",
                               help_text="Only admins who have uploaded a signature are listed.")

    class Meta:
        model = Certificate
        fields = ["student_name", "course_title", "level", "completed_on", "teacher", "signer"]
        labels = {"student_name": "Name on the certificate", "course_title": "Course or programme",
                  "level": "Level line (optional)", "completed_on": "Completion date"}
        widgets = {"completed_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        teachers = teachers_who_can_sign()
        current = self.instance.teacher_id
        if current:  # keep the assigned teacher selectable even without a signature yet
            teachers = (teachers | User.objects.filter(id=current)).distinct()
        self.fields["teacher"].queryset = teachers
        self.fields["signer"].queryset = admins_who_can_sign()
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-select" if isinstance(field, forms.ModelChoiceField)
                                          else "form-control")


class CertificateCreateForm(forms.Form):
    """Issue a certificate by hand, whatever the completion rules say."""
    student = PersonChoiceField(queryset=User.objects.filter(user_type="student", is_active=True)
                                .order_by("first_name", "last_name", "username"),
                                widget=forms.Select(attrs={"class": "form-select"}))
    course = forms.ModelChoiceField(queryset=Course.objects.order_by("title"),
                                    widget=forms.Select(attrs={"class": "form-select"}))
    completed_on = forms.DateField(label="Completion date",
                                   widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}))

    def clean(self):
        data = super().clean()
        student, course = data.get("student"), data.get("course")
        if student and course and Certificate.objects.filter(
                student=student, course=course, status__in=[Certificate.PENDING, Certificate.ISSUED]).exists():
            raise forms.ValidationError("This student already has a certificate for this course.")
        return data


class ProgramForm(forms.ModelForm):
    class Meta:
        model = CertificateProgram
        fields = ["enabled", "rule"]
        widgets = {"rule": forms.Select(attrs={"class": "form-select form-select-sm"}),
                   "enabled": forms.CheckboxInput(attrs={"class": "form-check-input"})}


class SignatureForm(forms.Form):
    image = forms.ImageField(required=False, label="Upload a photo or scan of your signature",
                             widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/png,image/jpeg"}))
    drawn = forms.CharField(required=False, widget=forms.HiddenInput)
    title = forms.CharField(max_length=80, required=False, label="Title under your name",
                            widget=forms.TextInput(attrs={"class": "form-control",
                                                          "placeholder": "e.g. English teacher or Director"}))

    def __init__(self, *args, require_image=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.require_image = require_image

    def clean(self):
        data = super().clean()
        if self.require_image and not data.get("image") and not data.get("drawn"):
            raise forms.ValidationError("Upload an image or draw your signature.")
        return data
