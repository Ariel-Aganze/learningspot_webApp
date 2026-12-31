from django.db import models
from django.utils.text import slugify
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.utils import timezone



from accounts.models import User

# Stock photos for courses without their own image (picked by course id, so a
# course shows the same photo everywhere).
COURSE_PHOTOS = [
    'images/site/learner-notes.jpg',
    'images/site/learner-laptop.jpg',
    'images/site/learner-headphones-office.jpg',
    'images/site/library-study.jpg',
    'images/site/learner-desk.jpg',
    'images/site/students-laptops.jpg',
]

class Course(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    description = models.TextField()
    overview = models.TextField(blank=True, null=True)
    # --- Organization programs: organizations enroll a number of employees ---
    is_organization_program = models.BooleanField(
        default=False,
        verbose_name="Program for organizations",
        help_text="Organizations enroll their employees; individuals can't enroll. "
                  "No registration fee, placement test or monthly fee.",
    )
    price_per_employee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Price per employee (RWF)",
        help_text="What an organization pays for each employee trained.",
    )
    
    # --- How students join and pay (each part is optional) ---
    charge_registration_fee = models.BooleanField(
        default=True,
        verbose_name="Charge a registration fee",
        help_text="One-time fee paid (with proof of payment) before the student can start.",
    )
    # Historical name: this is the one-time registration fee amount.
    placement_test_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name="Registration fee (RWF)",
    )
    has_placement_test = models.BooleanField(
        default=True,
        verbose_name="Students take a placement test",
        help_text="If unchecked, students go straight to the course after registering.",
    )
    charge_monthly_fee = models.BooleanField(
        default=True,
        verbose_name="Charge a monthly course fee",
        help_text="Uncheck to make the course itself free (no monthly payments).",
    )
    has_levels = models.BooleanField(
        default=True,
        verbose_name="Program has levels (categories)",
        help_text="Uncheck if this program has no Beginner/Intermediate/Advanced levels. "
                  "Every student then pays the same monthly price.",
    )
    flat_monthly_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Monthly price (all students)",
        help_text="Monthly fee in RWF charged to every student when the program has no levels.",
    )
    is_self_paced = models.BooleanField(
        default=False,
        verbose_name="Self-paced (pre-recorded) course",
        help_text="Fully built course of lessons (videos, audio, readings, documents…) that students "
                  "go through on their own, without a teacher.",
    )
    access_days = models.PositiveIntegerField(
        null=True, blank=True,
        verbose_name="Time to finish the course (days)",
        help_text="Self-paced courses without a monthly fee: after enrolling, students have this many days to "
                  "finish every lesson. If they finish in time they keep access forever; if not, their access "
                  "ends until they pay again (their progress is kept). Leave empty for unlimited access.",
    )
    image = models.ImageField(
        upload_to='courses/', blank=True,
        verbose_name="Course image",
        help_text="Shown on the course cards and page. Wide photos work best; it is cropped to 16:10.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return self.title

    @property
    def photo_url(self):
        """The course image, or a stock photo when none was uploaded."""
        if self.image:
            return self.image.url
        from django.templatetags.static import static
        return static(COURSE_PHOTOS[(self.pk or 0) % len(COURSE_PHOTOS)])
    
    @property
    def is_free(self):
        """No registration fee and no monthly fee (organization programs are paid per employee)."""
        return (not self.is_organization_program
                and not self.charge_registration_fee and not self.charge_monthly_fee)
    
    @property
    def registration_fee(self):
        return self.placement_test_price if self.charge_registration_fee else 0
    
    def get_placement_test(self):
        """The active placement quiz, or None if this course doesn't use one."""
        if not self.has_placement_test:
            return None
        return self.quizzes.filter(is_placement_test=True, is_active=True).first()
    
    def get_level_price(self, level=None):
        """Monthly price a student at `level` pays for this course.

        Free courses (no monthly fee) cost 0. Programs without levels charge
        everyone `flat_monthly_price`, whatever their level. Otherwise the
        CourseLevel price is used. Returns None when no price is configured.
        """
        from decimal import Decimal
        if not self.charge_monthly_fee:
            return Decimal("0")
        if not self.has_levels:
            return self.flat_monthly_price
        if not level:
            return None
        course_level = self.levels.filter(level=level).first()
        return course_level.price if course_level else None
    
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
        
        if self.is_organization_program:
            # Organizations pay per employee; no individual fee process.
            self.charge_registration_fee = False
            self.charge_monthly_fee = False
            self.has_placement_test = False
            if self.price_per_employee is None:
                raise ValidationError({'price_per_employee': 'Set the price per employee.'})
            return
        
        if self.is_self_paced:
            # Students start the lessons straight away: no placement test or levels.
            self.has_placement_test = False
            self.has_levels = False
        if not self.is_self_paced or self.charge_monthly_fee:
            # The deadline is for one-time / free self-paced courses only.
            self.access_days = None

        errors = {}
        if self.charge_registration_fee and not (self.placement_test_price and self.placement_test_price > 0):
            errors['placement_test_price'] = 'Enter the registration fee, or untick "Charge a registration fee".'
        if self.charge_monthly_fee and not self.has_levels and self.flat_monthly_price is None:
            errors['flat_monthly_price'] = 'Set a monthly price for programs without levels.'
        if errors:
            raise ValidationError(errors)
    
    def save(self, *args, **kwargs):
        # Clean the model first
        self.full_clean()
        
        previous = Course.objects.filter(pk=self.pk).values('title', 'image').first() if self.pk else None
        # Generate slug if not provided or if title has changed
        if not self.slug or (previous and self.title != previous['title']):
            self.slug = self.generate_unique_slug()
        
        super().save(*args, **kwargs)

        # A replaced or removed image is deleted from storage once the save is committed.
        old_image = previous['image'] if previous else ''
        if old_image and old_image != self.image.name:
            from django.db import transaction
            storage = self.image.storage
            transaction.on_commit(lambda: _delete_quietly(storage, old_image))
    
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

def _delete_quietly(storage, name):
    import logging
    try:
        storage.delete(name)
    except Exception:
        logging.getLogger(__name__).warning("Could not delete old course image %s", name)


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

# ---------------------------------------------------------------------------
# Self-paced courses: modules -> lessons, and each student's progress.
# ---------------------------------------------------------------------------

class CourseModule(models.Model):
    """A section of a self-paced course (e.g. "Week 1: Greetings")."""
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='modules')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.course.title} – {self.title}"


def lesson_upload_path(instance, filename):
    return f"lessons/{instance.module.course_id}/{filename}"


class Lesson(models.Model):
    """One item of a self-paced course: a video, audio, reading, document…"""
    TYPE_CHOICES = (
        ('video', 'Video'),
        ('audio', 'Audio'),
        ('reading', 'Reading (text)'),
        ('image', 'Image / graphic'),
        ('document', 'Document (PDF, Word…)'),
        ('presentation', 'Presentation (slides)'),
        ('link', 'External link'),
    )
    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name='lessons')
    title = models.CharField(max_length=200)
    lesson_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='video')
    body = models.TextField(
        blank=True,
        help_text="Text shown with the lesson. Same formatting as news articles: ## heading, **bold**, "
                  "- lists, [link](https://…), ![image](https://…).",
    )
    file = models.FileField(upload_to=lesson_upload_path, blank=True,
                            help_text="Upload the video, audio, image, document or slides.")
    url = models.URLField(blank=True, max_length=500,
                          help_text="Or a link: YouTube, Vimeo, Google Drive / Slides / Docs, Loom, or any web page.")
    duration_minutes = models.PositiveIntegerField(null=True, blank=True, verbose_name="Duration (minutes)")
    is_preview = models.BooleanField(default=False, verbose_name="Free preview",
                                     help_text="Anyone can open this lesson, even without enrolling.")
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title

    @property
    def course(self):
        return self.module.course

    @property
    def icon(self):
        return {
            'video': 'bi-play-circle', 'audio': 'bi-headphones', 'reading': 'bi-file-text',
            'image': 'bi-image', 'document': 'bi-file-earmark-pdf', 'presentation': 'bi-easel',
            'link': 'bi-link-45deg',
        }.get(self.lesson_type, 'bi-circle')

    @property
    def file_extension(self):
        return self.file.name.rsplit('.', 1)[-1].lower() if self.file and '.' in self.file.name else ''

    @property
    def embed_url(self):
        from .selfpaced import embed_url
        return embed_url(self.url)


class LessonProgress(models.Model):
    """A student finished a lesson."""
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lesson_progress')
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name='progress')
    completed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ['student', 'lesson']

    def __str__(self):
        return f"{self.student} – {self.lesson}"


class CourseAccess(models.Model):
    """One access period to a self-paced course (one per purchase / enrollment).

    With a deadline (Course.access_days), the student must finish every lesson
    before `expires_at`. Finishing in time makes the access permanent.
    """
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='course_accesses')
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='accesses')
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Empty = no deadline.")
    completed_at = models.DateTimeField(null=True, blank=True)
    granted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='course_accesses_granted')

    class Meta:
        ordering = ['-started_at', '-id']
        verbose_name_plural = "Course accesses"

    def __str__(self):
        return f"{self.student} – {self.course} ({self.status})"

    @property
    def is_expired(self):
        return bool(self.expires_at and not self.completed_at and self.expires_at <= timezone.now())

    @property
    def status(self):
        if self.completed_at:
            return 'completed'
        if self.is_expired:
            return 'expired'
        return 'active'

    @property
    def days_left(self):
        if not self.expires_at or self.completed_at:
            return None
        seconds = (self.expires_at - timezone.now()).total_seconds()
        return max(0, int(-(-seconds // 86400)))  # round up
