from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm

from courses.models import Course
from .models import CoursePeriod, Organization, TeacherCourse, User, PaymentProof, StudentProfile
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password


class UserRegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter your email'})
    )
    
    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'password1', 'password2']
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add form-control class and placeholders to all fields
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Choose a username'
        })
        self.fields['first_name'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Enter your first name (optional)'
        })
        self.fields['last_name'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Enter your last name (optional)'
        })
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Enter a strong password'
        })
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Confirm your password'
        })
        
        # Make first_name and last_name not required
        self.fields['first_name'].required = False
        self.fields['last_name'].required = False


# class OrganizationForm(forms.ModelForm):
#     class Meta:
#         model = User
#         fields = ['company_name', 'contact_person', 'phone_number', 'number_of_trainees']
#         widgets = {
#             'company_name': forms.TextInput(attrs={'class': 'form-control'}),
#             'contact_person': forms.TextInput(attrs={'class': 'form-control'}),
#             'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
#             'number_of_trainees': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'})
#         }


class CustomAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.fields:
            self.fields[field_name].widget.attrs.update({'class': 'form-control'})

class PaymentProofForm(forms.ModelForm):
    class Meta:
        model = PaymentProof
        fields = ['proof_image']
        widgets = {
            'proof_image': forms.FileInput(attrs={'class': 'form-control'})
        }

class StudentProfileForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ['proficiency_level']
        widgets = {
            'proficiency_level': forms.Select(attrs={'class': 'form-control'})
        }

class TeacherAssignmentForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ['assigned_teacher']
        widgets = {
            'assigned_teacher': forms.Select(attrs={'class': 'form-control'})
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_teacher'].queryset = User.objects.filter(user_type='teacher')

class TeacherCreateForm(UserCreationForm):
    email = forms.EmailField(required=True)
    courses = forms.ModelMultipleChoiceField(
        queryset=Course.objects.all(),
        required=False,
        widget=forms.SelectMultiple(attrs={'class': 'form-control'}),
        help_text="Select courses this teacher can teach. Leave empty to allow teaching all courses."
    )
    
    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'password1', 'password2', 'phone_number', 'courses']
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.fields:
            if field_name != 'courses':  # Skip the courses field to avoid overriding its widget
                self.fields[field_name].widget.attrs.update({'class': 'form-control'})
    
    def save(self, commit=True):
        user = super().save(commit=False)
        user.user_type = 'teacher'
        
        # Get courses but don't save them to the user yet
        courses = self.cleaned_data.get('courses', [])
        
        if commit:
            user.save()
            
            # Now create TeacherCourse relationships if specific courses were selected
            if courses:
                for course in courses:
                    TeacherCourse.objects.create(teacher=user, course=course)
                    
        return user

class StudentProfileUpdateForm(forms.ModelForm):
    """Form for students to update their basic profile information"""
    
    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'phone_number']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'})
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Make all fields not required, so they can be selectively updated
        for field_name in self.fields:
            self.fields[field_name].required = False
    
    def clean_username(self):
        username = self.cleaned_data.get('username')
        # If username field is left blank, return the current username
        if not username:
            return self.instance.username
            
        # Only check for duplicates if the username is different from the current one
        if username != self.instance.username and User.objects.filter(username=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username
    
    def clean_email(self):
        email = self.cleaned_data.get('email')
        # If email field is left blank, return the current email
        if not email:
            return self.instance.email
            
        # Only check for duplicates if the email is different from the current one
        if email != self.instance.email and User.objects.filter(email=email).exists():
            raise forms.ValidationError("This email address is already in use.")
        return email
        
    def clean(self):
        cleaned_data = super().clean()
        # Ensure that at least username and email are provided (either from form or from instance)
        if not cleaned_data.get('username') and not self.instance.username:
            self.add_error('username', "Username is required.")
        if not cleaned_data.get('email') and not self.instance.email:
            self.add_error('email', "Email is required.")
        return cleaned_data
        
    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Only update the fields that were provided in the form
        if 'username' in self.changed_data:
            user.username = self.cleaned_data.get('username')
        if 'email' in self.changed_data:
            user.email = self.cleaned_data.get('email')
        if 'first_name' in self.changed_data:
            user.first_name = self.cleaned_data.get('first_name')
        if 'last_name' in self.changed_data:
            user.last_name = self.cleaned_data.get('last_name')
        if 'phone_number' in self.changed_data:
            user.phone_number = self.cleaned_data.get('phone_number')
        
        if commit:
            user.save()
        return user

class PasswordChangeForm(forms.Form):
    """Form for students to change their password"""
    current_password = forms.CharField(
        label="Current Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        required=True
    )
    new_password1 = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        required=True,
        help_text="Your password must contain at least 8 characters and can't be entirely numeric."
    )
    new_password2 = forms.CharField(
        label="Confirm New Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        required=True
    )
    
    def __init__(self, user=None, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
    
    def clean_current_password(self):
        current_password = self.cleaned_data.get('current_password')
        if self.user and not self.user.check_password(current_password):
            raise forms.ValidationError("Your current password is incorrect.")
        return current_password
    
    def clean(self):
        cleaned_data = super().clean()
        new_password1 = cleaned_data.get('new_password1')
        new_password2 = cleaned_data.get('new_password2')
        
        if new_password1 and new_password2:
            if new_password1 != new_password2:
                self.add_error('new_password2', "The two password fields didn't match.")
            
            # Simple password validation
            if len(new_password1) < 8:
                self.add_error('new_password1', "This password is too short. It must contain at least 8 characters.")
            
            if new_password1.isdigit():
                self.add_error('new_password1', "This password is entirely numeric.")
        
        return cleaned_data
    
    def save(self, commit=True):
        if self.user and commit:
            self.user.set_password(self.cleaned_data.get('new_password1'))
            self.user.save()
        return self.user
    
class TeacherProfileUpdateForm(forms.ModelForm):
    """Form for teachers to update their basic profile information"""
    
    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'phone_number']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'})
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Make all fields not required, so they can be selectively updated
        for field_name in self.fields:
            self.fields[field_name].required = False
    
    def clean_username(self):
        username = self.cleaned_data.get('username')
        # If username field is left blank, return the current username
        if not username:
            return self.instance.username
            
        # Only check for duplicates if the username is different from the current one
        if username != self.instance.username and User.objects.filter(username=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username
    
    def clean_email(self):
        email = self.cleaned_data.get('email')
        # If email field is left blank, return the current email
        if not email:
            return self.instance.email
            
        # Only check for duplicates if the email is different from the current one
        if email != self.instance.email and User.objects.filter(email=email).exists():
            raise forms.ValidationError("This email address is already in use.")
        return email
        
    def clean(self):
        cleaned_data = super().clean()
        # Ensure that at least username and email are provided (either from form or from instance)
        if not cleaned_data.get('username') and not self.instance.username:
            self.add_error('username', "Username is required.")
        if not cleaned_data.get('email') and not self.instance.email:
            self.add_error('email', "Email is required.")
        return cleaned_data
        
    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Only update the fields that were provided in the form
        if 'username' in self.changed_data:
            user.username = self.cleaned_data.get('username')
        if 'email' in self.changed_data:
            user.email = self.cleaned_data.get('email')
        if 'first_name' in self.changed_data:
            user.first_name = self.cleaned_data.get('first_name')
        if 'last_name' in self.changed_data:
            user.last_name = self.cleaned_data.get('last_name')
        if 'phone_number' in self.changed_data:
            user.phone_number = self.cleaned_data.get('phone_number')
        
        if commit:
            user.save()
        return user
    

class CoursePeriodForm(forms.ModelForm):
    """Form for setting course periods for students"""
    class Meta:
        model = CoursePeriod
        fields = ['course', 'start_date', 'end_date']
        widgets = {
            'course': forms.Select(attrs={'class': 'form-control'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'})
        }
    
    def __init__(self, student=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # If student is provided, get their approved courses
        if student:
            approved_courses = Course.objects.filter(
                paymentproof__user=student,
                paymentproof__status='approved'
            ).distinct()
            
            self.fields['course'].queryset = approved_courses
    
    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        
        if start_date and end_date:
            if end_date < start_date:
                raise forms.ValidationError("End date cannot be before start date.")
            
            # Ensure the period is at least 1 day long
            if (end_date - start_date).days < 1:
                raise forms.ValidationError("Course period must be at least 1 day long.")
        
        return cleaned_data
    
# accounts/forms.py

class OrganizationForm(forms.ModelForm):
    """Form for creating and updating organizations"""
    class Meta:
        model = Organization
        fields = [
            'name', 'contact_person', 'contact_email', 
            'contact_phone', 'contact_position',
            'start_date', 'end_date'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_person': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'contact_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_position': forms.TextInput(attrs={'class': 'form-control'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }

# accounts/forms.py

class StudentCreationForm(forms.ModelForm):
    """Form for creating student accounts by admin"""
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    organization = forms.ModelChoiceField(
        queryset=Organization.objects.filter(is_active=True),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'}),
        empty_label="No Organization (Individual Student)"
    )
    
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'password', 'organization']

class AdminUserCreationForm(UserCreationForm):
    """Form for admin to create any type of user"""
    
    user_type = forms.ChoiceField(
        choices=User.USER_TYPE_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    first_name = forms.CharField(
        max_length=30,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    last_name = forms.CharField(
        max_length=30,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control'})
    )
    phone_number = forms.CharField(
        max_length=15,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    
    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'phone_number', 'user_type', 'password1', 'password2')
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Override password field widgets
        self.fields['password1'].widget = forms.PasswordInput(attrs={'class': 'form-control'})
        self.fields['password2'].widget = forms.PasswordInput(attrs={'class': 'form-control'})
        
        # Add help text
        self.fields['username'].help_text = 'Required. 150 characters or fewer. Letters, digits and @/./+/-/_ only.'
        self.fields['password1'].help_text = 'Your password must contain at least 8 characters.'
        
    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exists():
            raise ValidationError("A user with this email already exists.")
        return email
    
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.phone_number = self.cleaned_data['phone_number']
        user.user_type = self.cleaned_data['user_type']
        
        if commit:
            user.save()
            # Create student profile if user is a student
            if user.user_type == 'student':
                StudentProfile.objects.create(user=user)
        
        return user


class UserRoleChangeForm(forms.ModelForm):
    """Form for admin to change user roles"""
    
    class Meta:
        model = User
        fields = ['user_type', 'is_active', 'is_staff', 'is_superuser']
        widgets = {
            'user_type': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_staff': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_superuser': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['user_type'].help_text = 'Primary role of the user'
        self.fields['is_active'].help_text = 'Designates whether this user should be treated as active'
        self.fields['is_staff'].help_text = 'Designates whether the user can log into the admin site'
        self.fields['is_superuser'].help_text = 'Designates that this user has all permissions without explicitly assigning them'
    
    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Handle user type changes
        old_user_type = self.instance.user_type
        new_user_type = self.cleaned_data['user_type']
        
        if commit:
            user.save()
            
            # Handle profile creation/deletion based on user type changes
            if old_user_type != 'student' and new_user_type == 'student':
                # User is becoming a student, create student profile if it doesn't exist
                StudentProfile.objects.get_or_create(user=user)
            elif old_user_type == 'student' and new_user_type != 'student':
                # User is no longer a student, you might want to keep the profile for historical data
                # or handle it according to your business logic
                pass
        
        return user


class UserEditForm(forms.ModelForm):
    """Form for admin to edit basic user information"""
    
    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'phone_number']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
        }
    
    def clean_email(self):
        email = self.cleaned_data.get('email')
        # Check if email is already used by another user
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("A user with this email already exists.")
        return email


class AdminPasswordResetForm(forms.Form):
    """Form for admin to reset user password"""
    
    new_password1 = forms.CharField(
        label="New password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        help_text='Enter a strong password for the user'
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        help_text='Enter the same password as before, for verification'
    )
    
    def clean_new_password2(self):
        password1 = self.cleaned_data.get('new_password1')
        password2 = self.cleaned_data.get('new_password2')
        
        if password1 and password2:
            if password1 != password2:
                raise ValidationError("The two password fields didn't match.")
        
        # Validate password strength
        try:
            validate_password(password2)
        except ValidationError as error:
            raise ValidationError(error)
        
        return password2