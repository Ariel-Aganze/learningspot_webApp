from django import forms
from django.forms import inlineformset_factory, BaseInlineFormSet
from django.core.exceptions import ValidationError
from .models import Quiz, Question, Choice, QuizAnswer, TextAnswer, FileAnswer, VoiceRecording

from django import forms
from django.utils import timezone
from .models import Quiz, Question, Choice

class QuizForm(forms.ModelForm):
    """Enhanced form for creating and editing quizzes with deadline functionality"""
    
    class Meta:
        model = Quiz
        fields = [
            'title', 'description', 'course', 'is_placement_test', 'time_limit', 
            'passing_score', 'max_points', 'is_active',
            'available_from', 'available_until', 'late_submission_allowed',
            'late_penalty_percent', 'grace_period_minutes'
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'course': forms.Select(attrs={'class': 'form-control'}),
            'time_limit': forms.NumberInput(attrs={'class': 'form-control'}),
            'passing_score': forms.NumberInput(attrs={'class': 'form-control'}),
            'max_points': forms.NumberInput(attrs={'class': 'form-control'}),
            'is_placement_test': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'available_from': forms.DateTimeInput(attrs={
                'class': 'form-control', 
                'type': 'datetime-local'
            }),
            'available_until': forms.DateTimeInput(attrs={
                'class': 'form-control', 
                'type': 'datetime-local'
            }),
            'late_submission_allowed': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'late_penalty_percent': forms.NumberInput(attrs={
                'class': 'form-control', 
                'min': '0', 
                'max': '100'
            }),
            'grace_period_minutes': forms.NumberInput(attrs={
                'class': 'form-control', 
                'min': '0'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Add help text
        self.fields['available_from'].help_text = 'When students can start taking this quiz'
        self.fields['available_until'].help_text = 'Deadline after which students cannot take the quiz'
        self.fields['late_submission_allowed'].help_text = 'Allow students to take quiz after deadline with penalty'
        self.fields['late_penalty_percent'].help_text = 'Percentage reduction in score for late submissions (0-100%)'
        self.fields['grace_period_minutes'].help_text = 'Minutes after deadline before late penalty applies'
        
        # Set initial values for new quizzes
        if not self.instance.pk:
            # Set default available_from to now
            self.fields['available_from'].initial = timezone.now().strftime('%Y-%m-%dT%H:%M')
    
    def clean(self):
        cleaned_data = super().clean()
        available_from = cleaned_data.get('available_from')
        available_until = cleaned_data.get('available_until')
        late_submission_allowed = cleaned_data.get('late_submission_allowed')
        late_penalty_percent = cleaned_data.get('late_penalty_percent')
        grace_period_minutes = cleaned_data.get('grace_period_minutes')
        
        # Validate date range
        if available_from and available_until:
            if available_from >= available_until:
                raise forms.ValidationError(
                    "The 'Available Until' date must be after the 'Available From' date."
                )
        
        # Validate that available_from is not in the past (for new quizzes)
        if available_from and not self.instance.pk:
            if available_from < timezone.now():
                self.add_error('available_from', 
                    "The 'Available From' date cannot be in the past."
                )
        
        # Validate late submission settings
        if late_submission_allowed:
            if late_penalty_percent is None or late_penalty_percent < 0 or late_penalty_percent > 100:
                self.add_error('late_penalty_percent',
                    "Late penalty must be between 0 and 100 percent."
                )
        
        # Validate grace period
        if grace_period_minutes and grace_period_minutes < 0:
            self.add_error('grace_period_minutes',
                "Grace period cannot be negative."
            )
        
        return cleaned_data
    
    def save(self, commit=True):
        quiz = super().save(commit=False)
        
        # If late submission is not allowed, reset related fields
        if not quiz.late_submission_allowed:
            quiz.late_penalty_percent = 0
            quiz.grace_period_minutes = 0
        
        if commit:
            quiz.save()
        
        return quiz


class QuickQuizDeadlineForm(forms.ModelForm):
    """Quick form for just updating quiz deadline settings"""
    
    class Meta:
        model = Quiz
        fields = ['available_from', 'available_until', 'late_submission_allowed', 
                 'late_penalty_percent', 'grace_period_minutes']
        widgets = {
            'available_from': forms.DateTimeInput(attrs={
                'class': 'form-control', 
                'type': 'datetime-local'
            }),
            'available_until': forms.DateTimeInput(attrs={
                'class': 'form-control', 
                'type': 'datetime-local'
            }),
            'late_submission_allowed': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'late_penalty_percent': forms.NumberInput(attrs={
                'class': 'form-control', 
                'min': '0', 
                'max': '100'
            }),
            'grace_period_minutes': forms.NumberInput(attrs={
                'class': 'form-control', 
                'min': '0'
            }),
        }

class QuestionForm(forms.ModelForm):
    """Form for creating and editing questions"""
    
    class Meta:
        model = Question
        fields = ['text', 'question_type', 'image', 'audio', 'time_limit', 'points', 'order']
        widgets = {
            'text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'question_type': forms.Select(attrs={'class': 'form-control'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'audio': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'time_limit': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'points': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'order': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }

class BaseQuestionFormSet(BaseInlineFormSet):
    """Base formset for questions with validation"""
    
    def clean(self):
        """Validate the formset as a whole"""
        super().clean()
        
        # Only validate if there are no form errors
        if any(self.errors):
            return
        
        # Count non-deleted forms
        valid_forms = 0
        for form_data in self.cleaned_data:
            if form_data and not form_data.get('DELETE', False):
                valid_forms += 1
        
        # Check if we have at least one form
        if valid_forms == 0:
            raise ValidationError("At least one question is required.")

# Create the formset with proper configuration - KEEP ONLY THIS ONE DEFINITION
QuestionFormSet = inlineformset_factory(
    Quiz, 
    Question, 
    form=QuestionForm,
    formset=BaseQuestionFormSet,
    fields=['text', 'question_type', 'image', 'audio', 'time_limit', 'points', 'order'],
    extra=1,  # Start with one empty form
    can_delete=True,
    max_num=50,  # Set a reasonable maximum
    validate_max=True,
)

class ChoiceForm(forms.ModelForm):
    """Form for creating and editing choices"""
    
    class Meta:
        model = Choice
        fields = ['text', 'image', 'match_text', 'is_correct']
        widgets = {
            'text': forms.TextInput(attrs={'class': 'form-control'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'match_text': forms.TextInput(attrs={'class': 'form-control'}),
            'is_correct': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

class BaseChoiceFormSet(BaseInlineFormSet):
    """Base formset for choices with validation"""
    
    def clean(self):
        """Validate the formset as a whole"""
        super().clean()
        
        if any(self.errors):
            return
            
        # Get the question type
        question = self.instance
        
        # Make sure there's at least one choice for choice-based questions
        if question.question_type in ['multiple_choice', 'multi_select', 'dropdown', 
                                      'true_false', 'image_choice']:
            if not any(cleaned_data and not cleaned_data.get('DELETE', False)
                      for cleaned_data in self.cleaned_data):
                raise ValidationError("At least one choice is required for this question type.")
            
            # For single-select questions, ensure exactly one choice is marked correct
            if question.question_type in ['multiple_choice', 'true_false', 'dropdown']:
                correct_choices = sum(1 for cleaned_data in self.cleaned_data 
                                     if cleaned_data and not cleaned_data.get('DELETE', False) 
                                     and cleaned_data.get('is_correct'))
                
                if correct_choices != 1:
                    raise ValidationError("Exactly one choice must be marked as correct.")

# Create a formset for choices within a question
ChoiceFormSet = inlineformset_factory(
    Question, 
    Choice, 
    form=ChoiceForm,
    formset=BaseChoiceFormSet,
    extra=5,  # Show four empty forms by default
    can_delete=True
)

class QuizAnswerForm(forms.ModelForm):
    """Form for students to answer questions"""
    
    class Meta:
        model = QuizAnswer
        fields = ['selected_choice', 'text_answer']
    
    def __init__(self, *args, **kwargs):
        question = kwargs.pop('question', None)
        super().__init__(*args, **kwargs)
        
        if question:
            # Customize the form based on question type
            if question.question_type in ['multiple_choice', 'true_false', 'dropdown']:
                self.fields['selected_choice'].queryset = question.choices.all()
                self.fields['selected_choice'].widget = forms.RadioSelect()
                self.fields['text_answer'].widget = forms.HiddenInput()
                
            elif question.question_type in ['short_answer', 'long_answer']:
                self.fields['selected_choice'].widget = forms.HiddenInput()
                rows = 3 if question.question_type == 'short_answer' else 6
                self.fields['text_answer'].widget = forms.Textarea(attrs={'rows': rows, 'class': 'form-control'})
                
            else:
                # Handle other question types as needed
                pass

class TextAnswerForm(forms.ModelForm):
    """Form for text-based answers"""
    
    class Meta:
        model = TextAnswer
        fields = ['text']
        widgets = {
            'text': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }

class FileAnswerForm(forms.ModelForm):
    """Form for file upload answers"""
    
    class Meta:
        model = FileAnswer
        fields = ['file']
        widgets = {
            'file': forms.FileInput(attrs={'class': 'form-control'}),
        }

class VoiceRecordingForm(forms.ModelForm):
    """Form for voice recording answers"""
    
    class Meta:
        model = VoiceRecording
        fields = ['recording']
        widgets = {
            'recording': forms.FileInput(attrs={'class': 'form-control', 'accept': 'audio/*'}),
        }