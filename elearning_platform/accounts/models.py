from django.conf import settings
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone

class User(AbstractUser):
    USER_TYPE_CHOICES = (
        ('student', 'Student'),
        ('teacher', 'Teacher'),
        ('admin', 'Admin'),
    )
    
    user_type = models.CharField(max_length=10, choices=USER_TYPE_CHOICES, default='student')
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # For organization users
    is_organization = models.BooleanField(default=False)
    company_name = models.CharField(max_length=255, blank=True, null=True)
    contact_person = models.CharField(max_length=255, blank=True, null=True)
    number_of_trainees = models.PositiveIntegerField(default=0)
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    
    # Student ID field for identification
    student_id = models.CharField(max_length=5, blank=True, null=True, unique=True)
    
    def is_teacher(self):
        return self.user_type == 'teacher'
    
    def is_student(self):
        return self.user_type == 'student'
    
    def save(self, *args, **kwargs):
        # Check if end date has passed
        if self.end_date and self.end_date < timezone.now().date():
            self.is_active = False
        super().save(*args, **kwargs)

class StudentProfile(models.Model):
    PROFICIENCY_LEVELS = (
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
    )
    
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')
    proficiency_level = models.CharField(max_length=15, choices=PROFICIENCY_LEVELS, blank=True, null=True)
    assigned_teacher = models.ForeignKey(
        User, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='assigned_students',
        limit_choices_to={'user_type': 'teacher'}
    )
    
    def __str__(self):
        return f"{self.user.username}'s Profile"

class PaymentProof(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    )
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payment_proofs')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE)
    proof_image = models.ImageField(upload_to='payment_proofs/')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    submitted_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(blank=True, null=True)
    
    def __str__(self):
        return f"Payment proof by {self.user.username} for {self.course.title}"
    
class CoursePeriod(models.Model):
    """Model to store the start and end dates for a student's access to a course"""
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='course_periods')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE, related_name='student_periods')
    start_date = models.DateField()
    end_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        unique_together = ['student', 'course']
        
    def __str__(self):
        return f"{self.student.username} - {self.course.title} ({self.start_date} to {self.end_date})"
    
    def is_active(self):
        """Check if the course period is currently active"""
        today = timezone.now().date()
        return self.start_date <= today <= self.end_date
    
    def is_ending_soon(self, days=3):
        """Check if the course period is ending within the specified number of days"""
        today = timezone.now().date()
        days_remaining = (self.end_date - today).days
        return 0 <= days_remaining <= days
    
    def is_expired(self):
        """Check if the course period has expired"""
        today = timezone.now().date()
        return today > self.end_date
    
    def days_remaining(self):
        """Get the number of days remaining in the course period"""
        today = timezone.now().date()
        return max(0, (self.end_date - today).days)


class Organization(models.Model):
    name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=255)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=50, blank=True, null=True)
    contact_position = models.CharField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    
    # New fields for enhanced functionality
    number_of_students = models.PositiveIntegerField(default=0, help_text="Total number of students in this organization")
    
    class Meta:
        verbose_name = "Organization"
        verbose_name_plural = "Organizations"
        ordering = ['-created_at']
    
    def __str__(self):
        return self.name
    
    @property
    def is_subscription_active(self):
        """Check if organization subscription is active"""
        if not self.start_date or not self.end_date:
            return False
        today = timezone.now().date()
        return self.start_date <= today <= self.end_date
    
    def get_active_students_count(self):
        """Get count of active students in this organization"""
        return self.students.filter(is_active=True).count()
    
    def get_total_students_count(self):
        """Get total count of students in this organization"""
        return self.students.count()
    

class StudentProfile(models.Model):
    PROFICIENCY_LEVELS = [
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
    ]
    
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='student_profile')
    student_id = models.CharField(max_length=20, unique=True, null=True, blank=True)
    proficiency_level = models.CharField(max_length=20, choices=PROFICIENCY_LEVELS, null=True, blank=True)
    assigned_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='assigned_students',
        limit_choices_to={'user_type': 'teacher'}
    )
    organization = models.ForeignKey(
        Organization, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='students'
    )
    
    # New fields for enhanced organization integration
    has_free_access = models.BooleanField(default=False, help_text="Student has free access to placement test and assigned courses")
    enrollment_date = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        verbose_name = "Student Profile"
        verbose_name_plural = "Student Profiles"
        ordering = ['user__first_name', 'user__last_name']
    
    def __str__(self):
        return f"{self.user.get_full_name()} ({self.student_id or 'No ID'})"
    
    def save(self, *args, **kwargs):
        # If student belongs to an active organization, grant free access
        if self.organization and self.organization.is_subscription_active:
            self.has_free_access = True
        super().save(*args, **kwargs)
    
    def get_enrolled_courses(self):
        """Returns a queryset of courses this student is enrolled in"""
        return self.user.course_periods.all().values_list('course', flat=True)
    
    def get_assigned_courses(self):
        """Get courses assigned to this student through organization"""
        return self.assigned_courses.all()
    

class CourseApproval(models.Model):
    """
    Model to track course-specific approvals for placement tests and subscriptions.
    UPDATED: Now tracks placement test approval PER COURSE instead of globally.
    """
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='course_approvals')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE, null=False, blank=False)
    
    # Placement test payment tracking (per course)
    is_placement_test_paid = models.BooleanField(default=False)
    placement_test_payment_date = models.DateTimeField(null=True, blank=True)
    placement_test_payment_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    placement_test_payment_reference = models.CharField(max_length=100, blank=True, null=True)
    
    # Placement test completion tracking (per course)
    placement_test_completed = models.BooleanField(default=False)
    placement_test_completion_date = models.DateTimeField(null=True, blank=True)
    placement_test_score = models.FloatField(null=True, blank=True)
    placement_test_level = models.CharField(max_length=20, choices=[
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
    ], null=True, blank=True)
    
    # Subscription payment tracking (per course)
    is_subscription_active = models.BooleanField(default=False)
    subscription_start_date = models.DateTimeField(null=True, blank=True)
    subscription_end_date = models.DateTimeField(null=True, blank=True)
    
    # General fields
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='approvals_given')
    approval_date = models.DateTimeField(auto_now_add=True)
    is_organization_student = models.BooleanField(default=False, help_text="Student has free access through organization")
    
    # Additional tracking - with null=True to avoid migration issues
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)
    
    def __str__(self):
        return f"{self.student.get_full_name() or self.student.username} - {self.course.title}"
    
    def can_take_placement_test(self):
        """Check if student can take placement test for this course"""
        return self.is_placement_test_paid and not self.placement_test_completed
    
    def can_access_course(self):
        """Check if student can access course content"""
        # Organization students with placement test completed can access
        if self.is_organization_student and self.placement_test_completed:
            return True
        # Regular students need both placement test completed and active subscription
        return self.placement_test_completed and self.is_subscription_active
    
    def save(self, *args, **kwargs):
        # Auto-approve placement test payment for organization students
        if self.is_organization_student and not self.is_placement_test_paid:
            self.is_placement_test_paid = True
            self.placement_test_payment_date = timezone.now()
            self.placement_test_payment_amount = 0.00
            if not self.placement_test_payment_reference:
                self.placement_test_payment_reference = f'ORG_FREE_{self.course.id}'
        
        super().save(*args, **kwargs)
    
    class Meta:
        verbose_name = "Course Approval"
        verbose_name_plural = "Course Approvals"
        unique_together = ['student', 'course']  # One approval per student per course
        ordering = ['-approval_date']  # Changed from created_at to approval_date since it always exists

class TeacherCourse(models.Model):
    """Model to track which courses a teacher can teach"""
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='teaching_courses',
                              limit_choices_to={'user_type': 'teacher'})
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE, related_name='teachers')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ['teacher', 'course']
        verbose_name = "Teacher Course"
        verbose_name_plural = "Teacher Courses"
        
    def __str__(self):
        return f"{self.teacher.get_full_name()} - {self.course.title}"
    
class StudentCourseAssignment(models.Model):
    """Model to track which courses are assigned to students in organizations"""
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='assigned_courses'
    )
    course = models.ForeignKey(
        'courses.Course', 
        on_delete=models.CASCADE, 
        related_name='assigned_students'
    )
    organization = models.ForeignKey(
        Organization, 
        on_delete=models.CASCADE, 
        related_name='course_assignments'
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='course_assignments_made'
    )
    assigned_date = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        unique_together = ['student', 'course']
        verbose_name = "Student Course Assignment"
        verbose_name_plural = "Student Course Assignments"
    
    def __str__(self):
        return f"{self.student.get_full_name()} - {self.course.title}"
    
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Automatically create course approval for organization students
        self.create_course_approval()
    
    def create_course_approval(self):
        """Create CourseApproval for free access"""
        from .models import CourseApproval
        approval, created = CourseApproval.objects.get_or_create(
            student=self.student,
            course=self.course,
            defaults={
                'is_placement_test_paid': True,
                'approved_by': self.assigned_by,
                'approval_date': timezone.now(),
                'payment_amount': 0.00,
                'payment_reference': f'ORG_{self.organization.id}_FREE_ACCESS'
            }
        )
        return approval