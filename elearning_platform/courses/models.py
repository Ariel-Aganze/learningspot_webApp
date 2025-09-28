from django.db import models
from django.utils.text import slugify
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.utils import timezone



from accounts.models import User

class Course(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    description = models.TextField()
    overview = models.TextField(blank=True, null=True)
    placement_test_price = models.DecimalField(max_digits=6, decimal_places=2)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return self.title
    
    def generate_unique_slug(self):
        """Generate a unique slug from the title"""
        base_slug = slugify(self.title)
        slug = base_slug
        counter = 1
        
        # Keep checking until we find a unique slug
        while Course.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        
        return slug
    
    def clean(self):
        """Validate the model before saving"""
        # Ensure title is not empty
        if not self.title:
            raise ValidationError({'title': 'Title is required'})
        
        # Clean the title - remove extra spaces
        self.title = ' '.join(self.title.split())
    
    def save(self, *args, **kwargs):
        # Clean the model first
        self.full_clean()
        
        # Generate slug if not provided or if title has changed
        if not self.slug or (self.pk and self.title != Course.objects.get(pk=self.pk).title):
            self.slug = self.generate_unique_slug()
        
        super().save(*args, **kwargs)
    
    def get_absolute_url(self):
        return reverse('course_detail', args=[self.slug])
    
    def get_admin_url(self):
        """Get URL for admin view (works for both active and inactive courses)"""
        return reverse('course_admin_detail', args=[self.slug])
    def is_user_enrolled(self, user):
        """
        Check if a user is enrolled in this course.
        Handles:
        - Regular students via CoursePeriod
        - Organization students via StudentCourseAssignment
        - Students with approved CourseApproval
        """
        if hasattr(user, 'user_type') and user.user_type in ['teacher', 'admin']:
            return True

        from accounts.models import CourseApproval, StudentCourseAssignment

    # Check if user has a course approval (placement test paid or organization access)
        if CourseApproval.objects.filter(student=user, course=self, is_placement_test_paid=True).exists():
            return True

    # Check if user has a direct course assignment (organization student)
        if StudentCourseAssignment.objects.filter(student=user, course=self, is_active=True).exists():
            return True

    # Check if user has a valid course period
        if hasattr(user, 'course_periods'):
            if user.course_periods.filter(course=self, start_date__lte=timezone.now().date(), end_date__gte=timezone.now().date()).exists():
                return True

        return False

class CourseLevel(models.Model):
    LEVEL_CHOICES = (
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
    )
    
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='levels')
    level = models.CharField(max_length=15, choices=LEVEL_CHOICES)
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    
    class Meta:
        unique_together = ('course', 'level')
    
    def __str__(self):
        return f"{self.course.title} - {self.get_level_display()}"

class CourseProgress(models.Model):
    STATUS_CHOICES = (
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    )
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='course_progresses')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='student_progresses')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='in_progress')
    progress_percentage = models.PositiveIntegerField(default=0)  # 0-100
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        unique_together = ['user', 'course']
        
    def __str__(self):
        return f"{self.user.username}'s progress in {self.course.title}"
    
class CourseMaterial(models.Model):
    MATERIAL_TYPES = (
        ('document', 'Document'),
        ('video', 'Video'),
        ('image', 'Image'),
        ('link', 'External Link'),
    )
    
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='materials')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, null=True)
    material_type = models.CharField(max_length=20, choices=MATERIAL_TYPES)
    file = models.FileField(upload_to='course_materials/', null=True, blank=True)
    external_url = models.URLField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    order = models.PositiveIntegerField(default=0)
    
    class Meta:
        ordering = ['order']
    
    def __str__(self):
        return self.title


class Assignment(models.Model):
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('published', 'Published'),
        ('archived', 'Archived'),
    )
    
    SUBMISSION_TYPE_CHOICES = (
        ('file_upload', 'File Upload'),
        ('structured_questions', 'Structured Questions'),
    )
    
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='assignments')
    title = models.CharField(max_length=200)
    description = models.TextField(help_text="Brief overview of the assignment")
    instructions = models.TextField(help_text="Detailed instructions for completing the assignment")
    due_date = models.DateTimeField()
    points = models.PositiveIntegerField(default=100)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='draft')
    submission_type = models.CharField(max_length=20, choices=SUBMISSION_TYPE_CHOICES, default='file_upload')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return self.title
    
    def is_past_due(self):
        """Check if the assignment's due date has passed"""
        from django.utils import timezone
        return timezone.now() > self.due_date
    
    def get_submission_status(self, student):
        """Get the submission status for a specific student"""
        submission = self.submissions.filter(student=student).first()
        if submission:
            return submission.status
        return None
    
    def get_total_question_points(self):
        """Calculate the total points from all questions in this assignment"""
        from django.db.models import Sum
        total = self.questions.aggregate(total=Sum('points'))['total'] or 0
        return total
    
    def has_questions(self):
        """Check if this assignment has structured questions"""
        return self.questions.exists()


class AssignmentQuestion(models.Model):
    """Model for questions in a structured assignment"""
    QUESTION_TYPES = [
        ('multiple_choice', 'Multiple Choice (Single Select)'),
        ('multi_select', 'Multiple Choice (Multi Select)'),
        ('true_false', 'True/False'),
        ('short_answer', 'Short Answer'),
        ('long_answer', 'Long Answer'),
        ('file_upload', 'File Upload'),
    ]
    
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='questions')
    text = models.TextField()
    question_type = models.CharField(max_length=20, choices=QUESTION_TYPES, default='multiple_choice')
    points = models.PositiveIntegerField(default=10)
    order = models.PositiveIntegerField(default=0)
    
    class Meta:
        ordering = ['order']
    
    def __str__(self):
        return f"{self.text[:50]}..."


class AssignmentQuestionChoice(models.Model):
    """Model for choices in multiple-choice assignment questions"""
    question = models.ForeignKey(AssignmentQuestion, on_delete=models.CASCADE, related_name='choices')
    text = models.CharField(max_length=255)
    is_correct = models.BooleanField(default=False)
    
    def __str__(self):
        return self.text


class AssignmentQuestionAnswer(models.Model):
    """Model for student answers to assignment questions"""
    submission = models.ForeignKey('AssignmentSubmission', on_delete=models.CASCADE, related_name='question_answers')
    question = models.ForeignKey(AssignmentQuestion, on_delete=models.CASCADE, related_name='answers')
    selected_choice = models.ForeignKey(AssignmentQuestionChoice, on_delete=models.CASCADE, null=True, blank=True)
    text_answer = models.TextField(blank=True, null=True)
    file_answer = models.FileField(upload_to='assignment_question_files/', blank=True, null=True)
    points_earned = models.PositiveIntegerField(default=0)
    
    def __str__(self):
        return f"Answer to {self.question}"


class AssignmentSubmission(models.Model):
    STATUS_CHOICES = (
        ('submitted', 'Submitted'),
        ('graded', 'Graded'),
        ('late', 'Late Submission'),
        ('resubmit', 'Needs Resubmission'),
    )
    
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assignment_submissions')
    submission_text = models.TextField(blank=True, null=True, help_text="Student's text response (if applicable)")
    submission_file = models.FileField(upload_to='assignment_submissions/', blank=True, null=True)
    submission_file_name = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='submitted')
    grade = models.PositiveIntegerField(blank=True, null=True)
    feedback = models.TextField(blank=True, null=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    graded_at = models.DateTimeField(blank=True, null=True)
    
    class Meta:
        unique_together = ('assignment', 'student')
    
    def __str__(self):
        return f"{self.student.username}'s submission for {self.assignment.title}"
    
    def calculate_grade(self):
        """Calculate grade based on question answers for structured assignments"""
        if self.assignment.submission_type == 'structured_questions':
            total_earned = sum(answer.points_earned for answer in self.question_answers.all())
            return total_earned
        return self.grade or 0
    
class AssignmentStudent(models.Model):
    """Model to track which students are assigned to each assignment"""
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='assigned_students')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assigned_assignments')
    
    class Meta:
        unique_together = ['assignment', 'student']
        verbose_name = "Assignment Student"
        verbose_name_plural = "Assignment Students"
        
    def __str__(self):
        return f"{self.assignment.title} - {self.student.username}"


class ContentView(models.Model):
    """
    Tracks when a student has viewed specific course content (material, assignment, quiz)
    """
    CONTENT_TYPES = (
        ('material', 'Learning Material'),
        ('assignment', 'Assignment'),
        ('quiz', 'Quiz'),
    )
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='content_views')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='content_views')
    content_type = models.CharField(max_length=20, choices=CONTENT_TYPES)
    content_id = models.PositiveIntegerField()  # ID of the material, assignment, or quiz
    viewed_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ['user', 'content_type', 'content_id']
        ordering = ['-viewed_at']
    
    def __str__(self):
        return f"{self.user.username} viewed {self.content_type} {self.content_id}"
    
class PaymentSettings(models.Model):
    """Model to store configurable payment instructions"""
    
    # Basic settings
    payment_title = models.CharField(max_length=100, default="Payment Instructions")
    
    # Bank transfer details
    bank_name = models.CharField(max_length=100, default="Example Bank")
    account_name = models.CharField(max_length=100, default="E-Learning Platform")
    account_number = models.CharField(max_length=50, default="1234567890")
    reference_format = models.CharField(
        max_length=200, 
        default="Your full name + Course title",
        help_text="Instructions for payment reference format"
    )
    
    # MTN Mobile Money details
    mtn_momo_code = models.CharField(
        max_length=20, 
        default="*182*8*1#",
        help_text="MTN Mobile Money USSD code or number"
    )
    mtn_momo_name = models.CharField(
        max_length=100, 
        default="E-Learning Platform",
        help_text="Name registered with MTN Mobile Money"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Payment Settings"
        verbose_name_plural = "Payment Settings"
    
    def __str__(self):
        return f"Payment Settings (Updated: {self.updated_at.strftime('%Y-%m-%d %H:%M')})"
    
    @classmethod
    def get_settings(cls):
        """Get the current payment settings (create default if none exists)"""
        settings, created = cls.objects.get_or_create(pk=1)
        return settings