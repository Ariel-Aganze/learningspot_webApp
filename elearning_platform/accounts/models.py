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
    price_per_student = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Default training price for each student (RWF). A student can have their own price."
    )
    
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
    
    def amount_due(self, students=None):
        """Total training price for the organization's students."""
        students = self.students.all() if students is None else students
        return sum((s.effective_training_price or 0) for s in students)

    def get_active_students_count(self):
        """Get count of active students in this organization"""
        return self.students.filter(is_active=True).count()
    
    def get_total_students_count(self):
        """Get total count of students in this organization"""
        return self.students.count()


import uuid
from django.db import models
from django.conf import settings
from django.utils import timezone


class StudentProfile(models.Model):
    PROFICIENCY_LEVELS = [
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced'),
    ]
    
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='student_profile')
    student_id = models.CharField(max_length=50, null=True, blank=True)  
    proficiency_level = models.CharField(max_length=20, choices=PROFICIENCY_LEVELS, null=True, blank=True)
    organization = models.ForeignKey(
        'Organization',  # Use string reference to avoid import issues
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='students'
    )
    
    # New fields for enhanced organization integration
    has_free_access = models.BooleanField(default=False, help_text="Student has free access to placement test and assigned courses")
    enrollment_date = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    # Organization students: own training period / price. Empty = use the organization's.
    training_start_date = models.DateField(null=True, blank=True)
    training_end_date = models.DateField(null=True, blank=True)
    training_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Training price for this student (RWF). Empty = the organization's price per student."
    )
    
    class Meta:
        verbose_name = "Student Profile"
        verbose_name_plural = "Student Profiles"
        ordering = ['user__first_name', 'user__last_name']
        # Add a unique constraint that allows multiple NULL/empty values but ensures non-empty student_ids are unique
        constraints = [
            models.UniqueConstraint(
                fields=['student_id'],
                condition=models.Q(student_id__isnull=False) & ~models.Q(student_id=''),
                name='unique_non_empty_student_id'
            )
        ]
    
    def __str__(self):
        return f"{self.user.get_full_name()} ({self.student_id or 'No ID'})"

    @property
    def has_own_training_period(self):
        return bool(self.training_start_date and self.training_end_date)

    @property
    def training_period(self):
        """(start, end) that applies to this student: their own, else the organization's."""
        if self.has_own_training_period:
            return self.training_start_date, self.training_end_date
        if self.organization and self.organization.start_date and self.organization.end_date:
            return self.organization.start_date, self.organization.end_date
        return None, None

    @property
    def has_active_training(self):
        """True when the student's organization training period covers today."""
        if not self.organization:
            return False
        start, end = self.training_period
        if not start or not end:
            return False
        return start <= timezone.now().date() <= end

    @property
    def effective_training_price(self):
        if self.training_price is not None:
            return self.training_price
        return self.organization.price_per_student if self.organization else None
    
    def generate_student_id(self):
        """Generate a unique student ID"""
        if self.organization:
            # Format: ORG1_STU001, ORG1_STU002, etc.
            prefix = f"ORG{self.organization.id}_STU"
            
            # Find the highest existing number for this organization
            existing_ids = StudentProfile.objects.filter(
                student_id__startswith=prefix
            ).values_list('student_id', flat=True)
            
            numbers = []
            for student_id in existing_ids:
                try:
                    # Extract number from ORG1_STU001 format
                    number_part = student_id.split('_STU')[1]
                    numbers.append(int(number_part))
                except (IndexError, ValueError):
                    continue
            
            next_number = max(numbers, default=0) + 1
            return f"{prefix}{next_number:03d}"
        else:
            # For non-organization students, use timestamp-based ID
            timestamp = timezone.now().strftime('%Y%m%d%H%M%S')
            random_suffix = uuid.uuid4().hex[:4].upper()
            return f"STU_{timestamp}_{random_suffix}"
    
    def save(self, *args, **kwargs):
        # Auto-generate student_id if not provided
        if not self.student_id or self.student_id.strip() == '':
            self.student_id = self.generate_student_id()
        
        # PRESERVE LOGIC: If student belongs to an active organization, grant free access (skip placement test)
        if self.organization and self.has_active_training:
            self.has_free_access = True
            # IMPORTANT: Set proficiency level to skip placement test requirement
            if not self.proficiency_level:
                self.proficiency_level = 'intermediate'  # Default level for org students
        
        super().save(*args, **kwargs)
    
    def requires_placement_test(self):
        """Check if student needs to take placement test"""
        # PRESERVE LOGIC: Organization students skip placement test
        if self.organization and self.has_active_training:
            return False
        # Regular students need placement test if they don't have proficiency level
        return not self.proficiency_level
    
    def can_access_course(self, course):
        """Check if student can access a specific course"""
        # PRESERVE LOGIC: Organization students have direct access
        if self.organization and self.has_active_training:
            # Check if course is assigned to them
            return self.assigned_courses.filter(course=course, is_active=True).exists()
        
        # Regular students need approved payment
        return self.user.payment_proofs.filter(course=course, status='approved').exists()
    
    def get_enrolled_courses(self):
        """Returns a queryset of courses this student is enrolled in"""
        return self.user.course_periods.all().values_list('course', flat=True)
    
    def get_assigned_courses(self):
        """Get courses assigned to this student through organization"""
        return self.assigned_courses.all()


class PaymentProof(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    )
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payment_proofs')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE)
    # Empty for registrations that didn't require a fee.
    proof_image = models.ImageField(upload_to='payment_proofs/', blank=True)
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
        ordering = ['-created_at']
        
    def __str__(self):
        return f"{self.student.username} - {self.course.title} ({self.start_date} to {self.end_date})"
    
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
    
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
        return timezone.now().date() > self.end_date


class CourseApproval(models.Model):
    """Model for course and placement test approvals"""
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='course_approvals')
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE, null=True, blank=True)
    is_placement_test_paid = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='approvals_given')
    approval_date = models.DateTimeField(auto_now_add=True)
    payment_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    payment_reference = models.CharField(max_length=100, blank=True, null=True)
    
    # New field for organization-based approvals
    is_organization_student = models.BooleanField(default=False, help_text="Student has free access through organization")
    
    def __str__(self):
        if self.course:
            return f"{self.student} - {self.course}"
        else:
            return f"{self.student} - Placement Test"
    
    def save(self, *args, **kwargs):
        # PRESERVE LOGIC: Organization students automatically get approval without placement test
        if hasattr(self.student, 'student_profile') and hasattr(self.student.student_profile, 'organization') and self.student.student_profile.organization:
            self.is_organization_student = True
            if self.student.student_profile.has_active_training:
                self.is_placement_test_paid = True  # They skip placement test entirely
                if self.payment_amount is None:
                    self.payment_amount = 0.00
        super().save(*args, **kwargs)
            
    class Meta:
        verbose_name = "Course Approval"
        verbose_name_plural = "Course Approvals"
        ordering = ['-approval_date']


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


class TeacherAssignment(models.Model):
    """Which teacher teaches a student in a given course.

    A student can have a different teacher in each course. A row without a
    course is a general link (students who had a teacher before courses were
    tracked per course).
    """
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='teacher_assignments',
                                limit_choices_to={'user_type': 'student'})
    course = models.ForeignKey('courses.Course', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='teacher_assignments')
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='teaching_assignments',
                                limit_choices_to={'user_type': 'teacher'})
    assigned_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='teacher_assignments_made')
    assigned_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['course__title']
        constraints = [
            models.UniqueConstraint(fields=['student', 'course'], condition=models.Q(course__isnull=False),
                                    name='one_teacher_per_student_course'),
            models.UniqueConstraint(fields=['student'], condition=models.Q(course__isnull=True),
                                    name='one_general_teacher_per_student'),
        ]

    def __str__(self):
        where = self.course.title if self.course_id else 'general'
        return f"{self.student} – {where}: {self.teacher}"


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
        return f"{self.student.get_full_name()} - {self.course.title} (Organization)"
    
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # PRESERVE LOGIC: Automatically create course approval for direct access
        self.create_course_approval()
    
    def create_course_approval(self):
        """Create CourseApproval for direct course access (no placement test needed)"""
        approval, created = CourseApproval.objects.get_or_create(
            student=self.student,
            course=self.course,
            defaults={
                'is_placement_test_paid': True,  # They skip placement test
                'approved_by': self.assigned_by,
                'payment_amount': 0.00,
                'payment_reference': f'ORG_{self.organization.id}_COURSE_{self.course.id}_DIRECT',
                'is_organization_student': True,
            }
        )
        return approval

class OrganizationEnrollment(models.Model):
    """An organization enrolling a number of employees in an organization program.

    Created from the public "For Organizations" request form (organization
    may not exist yet) or by an admin. Approval links/creates the Organization.
    """
    STATUS_CHOICES = (
        ('pending', 'Pending review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    )

    course = models.ForeignKey(
        'courses.Course', on_delete=models.PROTECT, related_name='organization_enrollments',
        limit_choices_to={'is_organization_program': True},
    )
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True,
        related_name='program_enrollments',
    )
    number_of_employees = models.PositiveIntegerField(help_text="How many employees will be trained")
    price_per_employee = models.DecimalField(
        max_digits=10, decimal_places=2,
        help_text="Price per employee when the enrollment was made (RWF)",
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')

    # Details from the request form (used to create the organization)
    organization_name = models.CharField(max_length=255)
    contact_person = models.CharField(max_length=255)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=50, blank=True)
    preferred_start_date = models.DateField(null=True, blank=True)
    message = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organization_enrollments_reviewed',
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Organization Program Enrollment"

    def __str__(self):
        name = self.organization.name if self.organization else self.organization_name
        return f"{name} - {self.course.title} ({self.number_of_employees} employees)"

    @property
    def total_price(self):
        return self.price_per_employee * self.number_of_employees

    @property
    def seats_used(self):
        """Employees of the organization currently assigned to the program."""
        if not self.organization_id:
            return 0
        return StudentCourseAssignment.objects.filter(
            organization_id=self.organization_id, course_id=self.course_id, is_active=True
        ).count()

    @property
    def seats_left(self):
        return self.number_of_employees - self.seats_used

    def approve(self, reviewer):
        """Approve and link to the organization, creating it if it's new."""
        if not self.organization_id:
            org = Organization.objects.filter(name__iexact=self.organization_name.strip()).first()
            if org is None:
                org = Organization.objects.create(
                    name=self.organization_name.strip(),
                    contact_person=self.contact_person,
                    contact_email=self.contact_email,
                    contact_phone=self.contact_phone,
                    start_date=self.preferred_start_date or timezone.now().date(),
                )
            self.organization = org
        org = self.organization
        if not org.start_date:
            org.start_date = self.preferred_start_date or timezone.now().date()
            org.save(update_fields=['start_date'])
        self.status = 'approved'
        self.reviewed_at = timezone.now()
        self.reviewed_by = reviewer
        self.save()

    def reject(self, reviewer):
        self.status = 'rejected'
        self.reviewed_at = timezone.now()
        self.reviewed_by = reviewer
        self.save()
