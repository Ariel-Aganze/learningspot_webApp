from django import forms

from accounts.models import User
from .models import Course, CourseLevel, Assignment, AssignmentSubmission, CourseMaterial
from django import forms
from django.forms import inlineformset_factory
from .models import (
    Assignment, AssignmentSubmission, AssignmentQuestion, 
    AssignmentQuestionChoice, AssignmentQuestionAnswer
)
from django.core.exceptions import ValidationError
import re

class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ['title', 'description', 'overview',
                  'is_organization_program', 'price_per_employee',
                  'charge_registration_fee', 'placement_test_price',
                  'has_placement_test',
                  'charge_monthly_fee', 'has_levels', 'flat_monthly_price',
                  'is_self_paced', 'access_days', 'image', 'is_active']
        widgets = {
            'image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/jpeg,image/png,image/webp'}),
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter course title',
                'required': True
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control', 
                'rows': 4,
                'placeholder': 'Enter course description',
                'required': True
            }),
            'overview': forms.Textarea(attrs={
                'class': 'form-control', 
                'rows': 4,
                'placeholder': 'Enter course overview (optional)'
            }),
            'placement_test_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. 10000',
                'min': '0',
                'step': '0.01',
            }),
            'charge_registration_fee': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_organization_program': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'price_per_employee': forms.NumberInput(attrs={
                'class': 'form-control', 'placeholder': 'e.g. 50000', 'min': '0', 'step': '0.01',
            }),
            'has_placement_test': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_self_paced': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'access_days': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'placeholder': 'e.g. 90 (empty = unlimited)'}),
            'charge_monthly_fee': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'has_levels': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'flat_monthly_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. 5000',
                'min': '0',
                'step': '0.01',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            })
        }
        labels = {
            'title': 'Course Title',
            'description': 'Course Description',
            'overview': 'Course Overview (Optional)',
            'placement_test_price': 'Registration fee (RWF)',
            'is_active': 'Make course active immediately'
        }
        help_texts = {
            'title': 'Enter a unique, descriptive title for the course',
            'description': 'Provide a detailed description of what the course covers',
            'overview': 'Optional: Add an overview or introduction to the course',
            'placement_test_price': 'One-time fee, paid with proof of payment before starting',
            'image': '',
            'is_active': 'Uncheck to create the course as draft (not visible to students)'
        }
    
    def clean_image(self):
        """Crop and compress a newly uploaded image; keep or clear the current one otherwise."""
        from django.core.files.uploadedfile import UploadedFile
        from .images import prepare_course_image
        image = self.cleaned_data.get('image')
        if isinstance(image, UploadedFile):
            title = self.data.get(self.add_prefix('title')) or self.instance.title
            return prepare_course_image(image, title)
        return image

    def clean_title(self):
        """Validate and clean the title field"""
        title = self.cleaned_data.get('title')
        
        if not title:
            raise ValidationError('Title is required')
        
        # Remove extra spaces
        title = ' '.join(title.split())
        
        # Check minimum length
        if len(title) < 3:
            raise ValidationError('Title must be at least 3 characters long')
        
        # Check maximum length
        if len(title) > 200:
            raise ValidationError('Title must be less than 200 characters')
        
        # Check for special characters (optional - adjust as needed)
        if not re.match(r'^[a-zA-Z0-9\s\-&:,\'.]+$', title):
            raise ValidationError('Title contains invalid characters. Use only letters, numbers, spaces, and basic punctuation.')
        
        # Check for duplicate titles (case-insensitive)
        existing = Course.objects.filter(title__iexact=title)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        
        if existing.exists():
            raise ValidationError(f'A course with the title "{title}" already exists.')
        
        return title
    
    def clean_description(self):
        """Validate the description field"""
        description = self.cleaned_data.get('description')
        
        if not description:
            raise ValidationError('Description is required')
        
        # Remove extra spaces
        description = ' '.join(description.split())
        
        # Check minimum length
        if len(description) < 10:
            raise ValidationError('Description must be at least 10 characters long')
        
        return description
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only needed when the registration fee is switched on (see clean()).
        self.fields['placement_test_price'].required = False
    
    def clean_placement_test_price(self):
        """Validate the placement test price"""
        price = self.cleaned_data.get('placement_test_price')
        
        if price is None:
            return 0
        
        if price < 0:
            raise ValidationError('Price cannot be negative')
        
        if price > 99999999.99:
            raise ValidationError('Price is too large')
        
        return price
    
    def clean(self):
        """Additional validation for the entire form"""
        cleaned_data = super().clean()
        
        if cleaned_data.get('is_organization_program'):
            price = cleaned_data.get('price_per_employee')
            if price is None:
                self.add_error('price_per_employee', 'Set the price per employee.')
            elif price < 0:
                self.add_error('price_per_employee', 'Price cannot be negative.')
            # No individual fee process for organization programs.
            cleaned_data['charge_registration_fee'] = False
            cleaned_data['charge_monthly_fee'] = False
            cleaned_data['has_placement_test'] = False
            return cleaned_data
        
        if cleaned_data.get('is_self_paced'):
            # Self-paced courses: students start the lessons straight away.
            cleaned_data['has_placement_test'] = False
            cleaned_data['has_levels'] = False
        if not cleaned_data.get('is_self_paced') or cleaned_data.get('charge_monthly_fee'):
            # Deadline only for one-time / free self-paced courses.
            cleaned_data['access_days'] = None
        elif cleaned_data.get('access_days') == 0:
            self.add_error('access_days', 'Enter at least 1 day, or leave it empty for unlimited access.')

        if cleaned_data.get('charge_registration_fee'):
            fee = cleaned_data.get('placement_test_price')
            if not fee or fee <= 0:
                self.add_error('placement_test_price', 'Enter the registration fee, or untick "Charge a registration fee".')
        
        has_levels = cleaned_data.get('has_levels')
        flat_price = cleaned_data.get('flat_monthly_price')
        if cleaned_data.get('charge_monthly_fee') and not has_levels:
            if flat_price is None:
                self.add_error('flat_monthly_price', 'Set the monthly price every student will pay.')
            elif flat_price < 0:
                self.add_error('flat_monthly_price', 'Price cannot be negative.')
        
        return cleaned_data
    
    def save(self, commit=True):
        """Override save to handle any additional processing"""
        course = super().save(commit=False)
        
        # Any additional processing before saving
        
        if commit:
            course.save()
        
        return course

class CourseLevelForm(forms.ModelForm):
    class Meta:
        model = CourseLevel
        fields = ['level', 'description', 'price']
        widgets = {
            'level': forms.Select(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'price': forms.NumberInput(attrs={'class': 'form-control'})
        }

class GradeSubmissionForm(forms.ModelForm):
    """Form for teachers to grade student submissions"""
    
    class Meta:
        model = AssignmentSubmission
        fields = ['grade', 'feedback', 'status']
        widgets = {
            'grade': forms.NumberInput(attrs={'class': 'form-control'}),
            'feedback': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'status': forms.Select(attrs={'class': 'form-control'}),
        }
    
    def clean_grade(self):
        grade = self.cleaned_data.get('grade')
        assignment = self.instance.assignment
        
        if grade is not None and grade > assignment.points:
            raise forms.ValidationError(
                f"Grade cannot exceed the maximum points ({assignment.points}) for this assignment."
            )
        
        return grade

# New form for course materials
class CourseMaterialForm(forms.ModelForm):
    """Form for teachers to add and edit course learning materials"""
    
    class Meta:
        model = CourseMaterial
        fields = ['course', 'title', 'description', 'material_type', 'file', 'external_url', 'order']
        widgets = {
            'course': forms.Select(attrs={'class': 'form-control'}),
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'material_type': forms.Select(attrs={'class': 'form-control', 'id': 'id_material_type'}),
            'file': forms.FileInput(attrs={'class': 'form-control', 'id': 'id_file'}),
            'external_url': forms.URLInput(attrs={'class': 'form-control', 'id': 'id_external_url'}),
            'order': forms.NumberInput(attrs={'class': 'form-control'}),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        material_type = cleaned_data.get('material_type')
        file = cleaned_data.get('file')
        external_url = cleaned_data.get('external_url')
        
        # Validate based on material type
        if material_type in ['document', 'video', 'image']:
            if not file:
                self.add_error('file', f"A file is required for {material_type} materials.")
        elif material_type == 'link':
            if not external_url:
                self.add_error('external_url', "A URL is required for link materials.")
        
        return cleaned_data
    


class StudentModelMultipleChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        # Get student ID if it exists, otherwise show "No ID"
        student_id = getattr(obj.student_profile, 'student_id', None) if hasattr(obj, 'student_profile') else None
        student_id = obj.student_id or ""
        # Get full name or username
        full_name = obj.get_full_name() or obj.username
        return f"{student_id} - {full_name}"

# Then use this field in your AssignmentForm
class AssignmentForm(forms.ModelForm):
    """Form for teachers to create and edit assignments"""
    assigned_students = StudentModelMultipleChoiceField(
        queryset=User.objects.none(),  # We'll set this in the __init__ method
        required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-control select2'}),
        help_text="Select students who should be assigned to this assignment. Leave empty to assign to all your students."
    )
    
    class Meta:
        model = Assignment
        fields = ['course', 'title', 'description', 'instructions', 'due_date', 
                'points', 'status', 'submission_type']
        widgets = {
            'course': forms.Select(attrs={'class': 'form-control'}),
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'instructions': forms.Textarea(attrs={'class': 'form-control', 'rows': 5}),
            'due_date': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'points': forms.NumberInput(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-control'}),
            'submission_type': forms.Select(attrs={'class': 'form-control'}),
        }
    
    def __init__(self, *args, **kwargs):
        teacher = kwargs.pop('teacher', None)
        super().__init__(*args, **kwargs)
        
        # If the teacher is provided, limit student choices to those assigned to this teacher
        if teacher:
            # Get students assigned to this teacher with select_related to improve performance
            self.fields['assigned_students'].queryset = User.objects.filter(
                teacher_assignments__teacher=teacher,
                user_type='student'
            ).distinct().select_related('student_profile').order_by('first_name', 'last_name')
        
        # If we're editing an existing assignment, pre-select the assigned students
        if self.instance.pk:
            self.initial['assigned_students'] = User.objects.filter(
                assigned_assignments__assignment=self.instance
            )


class AssignmentSubmissionForm(forms.ModelForm):
    """Form for students to submit file upload assignments"""
    
    class Meta:
        model = AssignmentSubmission
        fields = ['submission_text', 'submission_file']
        widgets = {
            'submission_text': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Enter your response here (if applicable)'}),
            'submission_file': forms.FileInput(attrs={'class': 'form-control'}),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        submission_text = cleaned_data.get('submission_text')
        submission_file = cleaned_data.get('submission_file')
        
        # Require at least one of text or file
        if not submission_text and not submission_file:
            raise forms.ValidationError(
                "Please provide either a text response or upload a file."
            )
        return cleaned_data


class AssignmentQuestionForm(forms.ModelForm):
    """Form for creating and editing assignment questions"""
    
    class Meta:
        model = AssignmentQuestion
        fields = ['text', 'question_type', 'points', 'order']
        widgets = {
            'text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'question_type': forms.Select(attrs={'class': 'form-control'}),
            'points': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'order': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }


class AssignmentQuestionChoiceForm(forms.ModelForm):
    """Form for creating and editing choices for assignment questions"""
    
    class Meta:
        model = AssignmentQuestionChoice
        fields = ['text', 'is_correct']
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control'}),
            'is_correct': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class AssignmentQuestionAnswerForm(forms.ModelForm):
    """Form for students to answer assignment questions"""
    
    class Meta:
        model = AssignmentQuestionAnswer
        fields = ['selected_choice', 'text_answer', 'file_answer']
        widgets = {
            'selected_choice': forms.RadioSelect(),
            'text_answer': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'file_answer': forms.FileInput(attrs={'class': 'form-control'}),
        }


# Create formsets for managing questions and choices
AssignmentQuestionFormSet = inlineformset_factory(
    Assignment, 
    AssignmentQuestion,
    form=AssignmentQuestionForm,
    extra=1,
    can_delete=True
)

AssignmentQuestionChoiceFormSet = inlineformset_factory(
    AssignmentQuestion,
    AssignmentQuestionChoice,
    form=AssignmentQuestionChoiceForm,
    extra=3,
    can_delete=True,
    validate_min=True,
    min_num=2
)

class OrganizationEnrollmentRequestForm(forms.ModelForm):
    """Public form an organization uses to enroll employees in a program."""
    # Honeypot: real visitors never see or fill this field.
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={
        'autocomplete': 'off', 'tabindex': '-1',
    }))

    class Meta:
        from accounts.models import OrganizationEnrollment
        model = OrganizationEnrollment
        fields = ['organization_name', 'contact_person', 'contact_email', 'contact_phone',
                  'number_of_employees', 'preferred_start_date', 'message']
        labels = {
            'organization_name': 'Organization name',
            'number_of_employees': 'Number of employees to train',
            'preferred_start_date': 'Preferred start date (optional)',
            'message': 'Anything we should know? (optional)',
        }
        widgets = {
            'organization_name': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_person': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'contact_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'number_of_employees': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'preferred_start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def clean_number_of_employees(self):
        n = self.cleaned_data.get('number_of_employees')
        if not n or n < 1:
            raise ValidationError('Enter at least 1 employee.')
        if n > 10000:
            raise ValidationError('For more than 10,000 employees, please contact us directly.')
        return n

    def clean_website(self):
        if self.cleaned_data.get('website'):
            raise ValidationError('Invalid submission.')
        return ''

    def clean(self):
        from elearning_platform.human_check import is_human

        cleaned = super().clean()
        if not is_human(self.data):
            raise ValidationError("Please tick \u201cI'm not a robot\u201d before sending your request.")
        return cleaned
        return ''


class OrganizationEnrollmentAdminForm(forms.ModelForm):
    """Admin adds a program enrollment for an existing organization."""
    class Meta:
        from accounts.models import OrganizationEnrollment
        model = OrganizationEnrollment
        fields = ['course', 'number_of_employees', 'price_per_employee']
        labels = {
            'course': 'Program',
            'number_of_employees': 'Number of employees',
            'price_per_employee': 'Price per employee (RWF)',
        }
        widgets = {
            'course': forms.Select(attrs={'class': 'form-select'}),
            'number_of_employees': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'price_per_employee': forms.NumberInput(attrs={'class': 'form-control', 'min': '0', 'step': '0.01'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['course'].queryset = Course.objects.filter(is_organization_program=True)
        self.fields['price_per_employee'].required = False
        self.fields['price_per_employee'].help_text = "Leave empty to use the program's price."



class CourseModuleForm(forms.ModelForm):
    class Meta:
        from .models import CourseModule
        model = CourseModule
        fields = ['title', 'description']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Module 1: Greetings'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2,
                                                 'placeholder': 'What students learn in this module (optional)'}),
        }


LESSON_MAX_UPLOAD_MB = 100


class LessonForm(forms.ModelForm):
    class Meta:
        from .models import Lesson
        model = Lesson
        fields = ['module', 'title', 'lesson_type', 'url', 'file', 'body', 'duration_minutes', 'is_preview']
        widgets = {
            'module': forms.Select(attrs={'class': 'form-select'}),
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'lesson_type': forms.Select(attrs={'class': 'form-select'}),
            'url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://youtu.be/…'}),
            'file': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'body': forms.Textarea(attrs={'class': 'form-control', 'rows': 10}),
            'duration_minutes': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
            'is_preview': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        if course is not None:
            self.fields['module'].queryset = course.modules.all()
        self.fields['module'].empty_label = None

    def clean_file(self):
        f = self.cleaned_data.get('file')
        if f and hasattr(f, 'size') and f.size > LESSON_MAX_UPLOAD_MB * 1024 * 1024:
            raise ValidationError(
                f'Files must be under {LESSON_MAX_UPLOAD_MB} MB. For long videos, upload them to YouTube '
                f'(as "Unlisted") or Vimeo and paste the link instead.')
        return f

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get('lesson_type')
        has_file = bool(cleaned.get('file')) or (self.instance.pk and self.instance.file and cleaned.get('file') is not False)
        has_url = bool(cleaned.get('url'))
        has_body = bool((cleaned.get('body') or '').strip())
        if kind == 'reading' and not has_body and not has_file:
            self.add_error('body', 'Write the reading text (or upload a document).')
        elif kind == 'link' and not has_url:
            self.add_error('url', 'Paste the link.')
        elif kind not in ('reading', 'link') and not (has_file or has_url):
            self.add_error('file', 'Upload a file or paste a link for this lesson.')
        return cleaned
