"""accounts.views: organizations views."""
from django.urls import reverse

from ._common import (  # noqa: F401
    Count,
    Course,
    CourseApproval,
    EnhancedOrganizationForm,
    JsonResponse,
    Organization,
    OrganizationForm,
    Paginator,
    Q,
    StudentCourseAssignment,
    StudentProfile,
    User,
    datetime,
    get_object_or_404,
    is_admin,
    logger,
    logging,
    login_required,
    messages,
    redirect,
    render,
    require_http_methods,
    timezone,
    transaction,
    user_passes_test,
)

    
# accounts/views.py

@login_required
@user_passes_test(is_admin)
def create_organization(request):
    """View for admin to create a new organization"""
    if request.method == 'POST':
        form = OrganizationForm(request.POST)
        if form.is_valid():
            organization = form.save()
            messages.success(request, f"Organization '{organization.name}' created successfully.")
            return redirect('admin_dashboard')
    else:
        form = OrganizationForm()
    
    return render(request, 'accounts/organization_form.html', {
        'form': form,
        'title': 'Create Organization'
    })

@login_required
@user_passes_test(is_admin)
def update_organization(request, organization_id):
    """Old URL: organization info is edited on the organization page now."""
    organization = get_object_or_404(Organization, id=organization_id)
    return _org_redirect(organization, 'information')

@login_required
@user_passes_test(is_admin)
def set_organization_period(request, organization_id):
    """View for admin to set/update subscription period for an organization"""
    organization = get_object_or_404(Organization, id=organization_id)
    
    if request.method == 'POST':
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if start_date and end_date:
            # Convert to dates
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
            
            if end_date < start_date:
                messages.error(request, "End date cannot be before start date.")
            else:
                organization.start_date = start_date
                organization.end_date = end_date
                organization.save()
                messages.success(request, f"Training period for '{organization.name}' set successfully.")
                return _org_redirect(organization, 'information')
    
    return render(request, 'accounts/set_organization_period.html', {
        'organization': organization
    })




@login_required
@user_passes_test(is_admin)
def create_organization_with_students(request):
    """Enhanced view for creating organization with students"""
    
    if request.method == 'POST':
        organization_form = EnhancedOrganizationForm(request.POST)
        
        # Get student data from POST
        students_data = []
        student_count = int(request.POST.get('student_count', 0))
        
        for i in range(student_count):
            if request.POST.get(f'student_{i}_email'):
                student_data = {
                    'email': request.POST.get(f'student_{i}_email'),
                    'password': request.POST.get(f'student_{i}_password'),
                    'first_name': request.POST.get(f'student_{i}_first_name'),
                    'last_name': request.POST.get(f'student_{i}_last_name'),
                    'student_id': request.POST.get(f'student_{i}_student_id'),
                    'proficiency_level': request.POST.get(f'student_{i}_proficiency_level'),
                    'assigned_teacher': request.POST.get(f'student_{i}_assigned_teacher'),
                    'courses': request.POST.getlist(f'student_{i}_courses'),
                }
                students_data.append(student_data)
        
        if organization_form.is_valid():
            try:
                with transaction.atomic():
                    # Create organization
                    organization = organization_form.save()
                    
                    # Create students
                    created_students = []
                    for student_data in students_data:
                        if student_data['email']:  # Only create if email is provided
                            created_student = create_organization_student(
                                organization, student_data, request.user
                            )
                            if created_student:
                                created_students.append(created_student)
                    
                    # Update organization student count
                    organization.number_of_students = len(created_students)
                    organization.save()
                    
                    messages.success(
                        request, 
                        f"Organization '{organization.name}' created successfully with {len(created_students)} students."
                    )
                    warn_if_over_seats(request, organization)
                    return _org_redirect(organization, 'students')
                    
            except Exception as e:
                messages.error(request, f"Error creating organization: {str(e)}")
        else:
            messages.error(request, "Please correct the errors in the organization form.")
    
    else:
        organization_form = EnhancedOrganizationForm()
    
    # Get available courses and teachers for the form
    courses = Course.objects.filter(is_active=True)
    teachers = User.objects.filter(user_type='teacher', is_active=True)
    
    context = {
        'organization_form': organization_form,
        'courses': courses,
        'teachers': teachers,
        'title': 'Create Organization with Students'
    }
    
    return render(request, 'accounts/create_organization_with_students.html', context)


@login_required
@user_passes_test(is_admin)
def update_organization_with_students(request, organization_id):
    """Old URL: students are managed on the organization page now."""
    organization = get_object_or_404(Organization, id=organization_id)
    return _org_redirect(organization, 'students')


def create_organization_student(organization, student_data, created_by):
    """Helper function to create a student for an organization"""
    
    # Check if email already exists
    if User.objects.filter(email=student_data['email']).exists():
        raise ValueError(f"Email {student_data['email']} already exists")
    
    # Create user
    user = User.objects.create_user(
        username=student_data['email'],
        email=student_data['email'],
        password=student_data['password'],
        first_name=student_data['first_name'],
        last_name=student_data['last_name'],
        user_type='student'
    )
    
    # Create student profile
    teacher = None
    if student_data.get('assigned_teacher'):
        try:
            teacher = User.objects.get(id=student_data['assigned_teacher'], user_type='teacher')
        except User.DoesNotExist:
            pass
    
    student_profile = StudentProfile.objects.create(
        user=user,
        student_id=student_data.get('student_id'),
        proficiency_level=student_data.get('proficiency_level'),
        organization=organization,
        has_free_access=True
    )
    
    # Create course assignments (the chosen teacher teaches the student in each)
    from ..teaching import set_teacher
    course_ids = student_data.get('courses', [])
    assigned_courses = []
    for course_id in course_ids:
        try:
            course = Course.objects.get(id=course_id)
            StudentCourseAssignment.objects.create(
                student=user,
                course=course,
                organization=organization,
                assigned_by=created_by
            )
            assigned_courses.append(course)
        except Course.DoesNotExist:
            continue
    if teacher:
        for course in (assigned_courses or [None]):
            set_teacher(user, course, teacher, assigned_by=created_by)
    
    # Create placement test approval for organization students
    CourseApproval.objects.create(
        student=user,
        is_placement_test_paid=True,
        approved_by=created_by,
        approval_date=timezone.now(),
        payment_amount=0.00,
        payment_reference=f'ORG_{organization.id}_PLACEMENT_FREE',
        is_organization_student=True
    )
    
    return student_profile


def update_organization_student(student_profile, post_data, updated_by):
    """Helper function to update a student's information"""
    
    # Update basic info
    student_profile.user.first_name = post_data.get('first_name', student_profile.user.first_name)
    student_profile.user.last_name = post_data.get('last_name', student_profile.user.last_name)
    student_profile.user.save()
    
    # Update profile
    student_profile.student_id = post_data.get('student_id', student_profile.student_id)
    student_profile.proficiency_level = post_data.get('proficiency_level', student_profile.proficiency_level)
    
    student_profile.save()
    teacher = _teacher_or_none(post_data.get('assigned_teacher'))
    
    # Update course assignments
    course_ids = post_data.getlist('courses')
    
    # Remove existing assignments
    StudentCourseAssignment.objects.filter(student=student_profile.user).delete()
    
    # Add new assignments
    for course_id in course_ids:
        try:
            course = Course.objects.get(id=course_id)
            StudentCourseAssignment.objects.create(
                student=student_profile.user,
                course=course,
                organization=student_profile.organization,
                assigned_by=updated_by
            )
            if teacher:
                from ..teaching import set_teacher
                set_teacher(student_profile.user, course, teacher, assigned_by=updated_by)
        except Course.DoesNotExist:
            continue

ORG_TABS = ('students', 'programs', 'information')


def _org_redirect(organization, tab='students'):
    return redirect(f"{reverse('organization_detail', args=[organization.id])}#{tab}")


def _set_student_courses(student_profile, course_ids, assigned_by):
    """Make the student's organization course assignments match course_ids."""
    wanted = set(Course.objects.filter(id__in=[c for c in course_ids if str(c).isdigit()])
                 .values_list('id', flat=True))
    user = student_profile.user
    StudentCourseAssignment.objects.filter(student=user).exclude(course_id__in=wanted).delete()
    existing = set(StudentCourseAssignment.objects.filter(student=user).values_list('course_id', flat=True))
    StudentCourseAssignment.objects.filter(student=user, course_id__in=wanted).update(is_active=True)
    for course_id in wanted - existing:
        StudentCourseAssignment.objects.create(
            student=user, course_id=course_id,
            organization=student_profile.organization, assigned_by=assigned_by,
        )


def _student_training_fields(request, post):
    """Read a student's own period and price from the form.

    Returns a dict, or None after adding an error message.
    """
    from datetime import date
    from decimal import Decimal, InvalidOperation

    def parse_date(name):
        value = (post.get(name) or '').strip()
        return date.fromisoformat(value) if value else None

    try:
        start, end = parse_date('training_start_date'), parse_date('training_end_date')
    except ValueError:
        messages.error(request, "Please enter valid training dates.")
        return None
    if bool(start) != bool(end):
        messages.error(request, "Give the student both a start and an end date, or leave both empty.")
        return None
    if start and end < start:
        messages.error(request, "The student's end date cannot be before the start date.")
        return None

    price_raw = (post.get('training_price') or '').strip().replace(',', '')
    price = None
    if price_raw:
        try:
            price = Decimal(price_raw)
        except InvalidOperation:
            price = Decimal(-1)
        if price < 0:
            messages.error(request, "The student's price must be a positive number.")
            return None
    return {'training_start_date': start, 'training_end_date': end, 'training_price': price}


def _teacher_or_none(teacher_id):
    if not teacher_id:
        return None
    return User.objects.filter(id=teacher_id, user_type='teacher').first()


def _handle_organization_action(request, organization):
    """Process a POST from the organization page. Returns the tab to reopen."""
    action = request.POST.get('action')
    post = request.POST

    if action == 'update_info':
        form = OrganizationForm(post, instance=organization)
        if form.is_valid():
            org = form.save(commit=False)
            if org.start_date and org.end_date and org.end_date < org.start_date:
                messages.error(request, "The training end date cannot be before the start date.")
            else:
                org.save()
                messages.success(request, "Organization information saved.")
        else:
            errors = "; ".join(f"{f}: {' '.join(e)}" for f, e in form.errors.items())
            messages.error(request, f"Could not save: {errors}")
        return 'information'

    if action == 'toggle_status':
        organization.is_active = not organization.is_active
        organization.save(update_fields=['is_active', 'updated_at'])
        state = "activated" if organization.is_active else "deactivated"
        messages.success(request, f"{organization.name} has been {state}.")
        return 'information'

    if action == 'add_student':
        email = (post.get('email') or '').strip().lower()
        first, last = (post.get('first_name') or '').strip(), (post.get('last_name') or '').strip()
        password = post.get('password') or ''
        if not (email and first and last and password):
            messages.error(request, "First name, last name, email and password are required.")
            return 'students'
        if len(password) < 8:
            messages.error(request, "The password must be at least 8 characters.")
            return 'students'
        if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
            messages.error(request, f"An account with {email} already exists.")
            return 'students'
        training = _student_training_fields(request, post)
        if training is None:
            return 'students'
        try:
            with transaction.atomic():
                profile = create_organization_student(organization, {
                    'email': email, 'password': password, 'first_name': first, 'last_name': last,
                    'student_id': post.get('student_id') or None,
                    'proficiency_level': post.get('proficiency_level') or None,
                    'assigned_teacher': post.get('assigned_teacher') or None,
                    'courses': post.getlist('courses'),
                }, request.user)
                profile.enrollment_date = profile.enrollment_date or timezone.now()
                for field, value in training.items():
                    setattr(profile, field, value)
                profile.save()
        except Exception:
            logger.exception("Could not add student to organization %s", organization.id)
            messages.error(request, "Could not add the student. Please check the details and try again.")
            return 'students'
        messages.success(request, f"{profile.user.get_full_name()} added to {organization.name}.")
        warn_if_over_seats(request, organization)
        return 'students'

    if action in ('update_student', 'remove_student', 'delete_student'):
        profile = StudentProfile.objects.filter(
            id=post.get('profile_id'), organization=organization
        ).select_related('user').first()
        if not profile:
            messages.error(request, "Student not found in this organization.")
            return 'students'
        user = profile.user
        name = user.get_full_name() or user.username

        if action == 'update_student':
            email = (post.get('email') or '').strip().lower()
            if email and email != (user.email or '').lower():
                if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exclude(id=user.id).exists():
                    messages.error(request, f"Another account already uses {email}.")
                    return 'students'
                if user.username == user.email:
                    user.username = email
                user.email = email
            training = _student_training_fields(request, post)
            if training is None:
                return 'students'
            user.first_name = (post.get('first_name') or user.first_name).strip()
            user.last_name = (post.get('last_name') or user.last_name).strip()
            with transaction.atomic():
                user.save()
                profile.student_id = post.get('student_id') or None
                profile.proficiency_level = post.get('proficiency_level') or None
                profile.is_active = post.get('is_active') == 'on'
                for field, value in training.items():
                    setattr(profile, field, value)
                profile.save()
                _set_student_courses(profile, post.getlist('courses'), request.user)
            messages.success(request, f"{name} updated.")
            warn_if_over_seats(request, organization)
            return 'students'

        if action == 'remove_student':
            with transaction.atomic():
                StudentCourseAssignment.objects.filter(student=user, organization=organization).delete()
                profile.organization = None
                profile.has_free_access = False
                profile.training_start_date = profile.training_end_date = profile.training_price = None
                profile.save()
            messages.success(request, f"{name} removed from {organization.name}. Their account still exists.")
            return 'students'

        user.delete()
        messages.success(request, f"{name}'s account was deleted.")
        return 'students'

    messages.error(request, "Unknown action.")
    return 'students'


@login_required
@user_passes_test(is_admin)
def organization_list(request):
    """All organizations; click one to open its page."""
    from ..models import OrganizationEnrollment

    search = request.GET.get('search', '').strip()
    status = request.GET.get('status', '')

    organizations = Organization.objects.annotate(
        student_count=Count('students', distinct=True),
        active_student_count=Count('students', filter=Q(students__is_active=True), distinct=True),
        program_count=Count('program_enrollments', filter=Q(program_enrollments__status='approved'), distinct=True),
    ).order_by('name')

    if search:
        organizations = organizations.filter(
            Q(name__icontains=search) | Q(contact_person__icontains=search) | Q(contact_email__icontains=search)
        )
    today = timezone.now().date()
    if status == 'active':
        organizations = organizations.filter(is_active=True)
    elif status == 'inactive':
        organizations = organizations.filter(is_active=False)
    elif status == 'expired':
        organizations = organizations.filter(end_date__lt=today)
    elif status == 'no_period':
        organizations = organizations.filter(Q(start_date__isnull=True) | Q(end_date__isnull=True))

    all_orgs = Organization.objects.all()
    summary = {
        'total': all_orgs.count(),
        'active': all_orgs.filter(is_active=True).count(),
        'in_training': all_orgs.filter(start_date__lte=today, end_date__gte=today).count(),
        'students': StudentProfile.objects.filter(organization__isnull=False).count(),
    }

    page = Paginator(organizations, 25).get_page(request.GET.get('page'))
    return render(request, 'accounts/organization_list.html', {
        'organizations': page,
        'search': search,
        'status': status,
        'summary': summary,
        'today': today,
        'pending_requests': OrganizationEnrollment.objects.filter(status='pending').select_related('course'),
        'title': 'Organizations',
    })


@login_required
@user_passes_test(is_admin)
def organization_detail(request, organization_id):
    """One page per organization: students, programs and information."""
    from courses.forms import OrganizationEnrollmentAdminForm

    organization = get_object_or_404(Organization, id=organization_id)

    if request.method == 'POST':
        tab = _handle_organization_action(request, organization)
        if not Organization.objects.filter(id=organization_id).exists():
            return redirect('organization_list')
        return _org_redirect(organization, tab if tab in ORG_TABS else 'students')

    students = list(
        StudentProfile.objects.filter(organization=organization)
        .select_related('user')
        .order_by('user__first_name', 'user__last_name')
    )
    from ..models import TeacherAssignment
    teachers_by_student = {}
    for row in TeacherAssignment.objects.filter(student__in=[s.user_id for s in students]).select_related('course', 'teacher'):
        teachers_by_student.setdefault(row.student_id, []).append(row)
    assignments = StudentCourseAssignment.objects.filter(
        student__in=[s.user_id for s in students]
    ).select_related('course')
    courses_by_student = {}
    for a in assignments:
        courses_by_student.setdefault(a.student_id, []).append(a.course)
    today = timezone.now().date()
    for s in students:
        s.org_courses = courses_by_student.get(s.user_id, [])
        s.org_course_ids = [c.id for c in s.org_courses]
        s.teacher_rows = teachers_by_student.get(s.user_id, [])
        s.period_start, s.period_end = s.training_period
        s.price = s.effective_training_price
    without_period = [s for s in students if not s.period_end]

    days_left = (organization.end_date - today).days if organization.end_date else None
    stats = {
        'total_students': len(students),
        'active_students': sum(1 for s in students if s.is_active),
        'students_with_teachers': sum(1 for s in students if s.teacher_rows),
        'unique_courses': len({c.id for s in students for c in s.org_courses}),
        'days_left': days_left,
        'without_period': len(without_period),
        'own_period': sum(1 for s in students if s.has_own_training_period),
        'amount_due': organization.amount_due(students),
        'unpriced': sum(1 for s in students if s.price is None),
    }

    program_enrollments = organization.program_enrollments.select_related('course').exclude(status='rejected')

    return render(request, 'accounts/organization_detail.html', {
        'organization': organization,
        'students': students,
        'stats': stats,
        'today': today,
        'program_enrollments': program_enrollments,
        'program_form': OrganizationEnrollmentAdminForm(),
        'courses': Course.objects.filter(is_active=True).order_by('-is_organization_program', 'title'),
        'teachers': User.objects.filter(user_type='teacher', is_active=True).order_by('first_name'),
        'levels': StudentProfile.PROFICIENCY_LEVELS,
        'title': organization.name,
    })

@login_required
@user_passes_test(is_admin)
@require_http_methods(["POST"])
def bulk_assign_courses(request, organization_id):
    """View to bulk assign courses to multiple students in an organization"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    
    student_ids = request.POST.getlist('student_ids')
    course_ids = request.POST.getlist('course_ids')
    
    if not student_ids or not course_ids:
        messages.error(request, "Please select both students and courses.")
        return redirect('organization_detail', organization_id=organization.id)
    
    try:
        with transaction.atomic():
            success_count = 0
            
            for student_id in student_ids:
                try:
                    student = User.objects.get(id=student_id, user_type='student')
                    
                    for course_id in course_ids:
                        try:
                            course = Course.objects.get(id=course_id)
                            
                            # Create assignment if it doesn't exist
                            assignment, created = StudentCourseAssignment.objects.get_or_create(
                                student=student,
                                course=course,
                                defaults={
                                    'organization': organization,
                                    'assigned_by': request.user,
                                    'is_active': True
                                }
                            )
                            
                            if created:
                                success_count += 1
                                
                        except Course.DoesNotExist:
                            continue
                            
                except User.DoesNotExist:
                    continue
            
            messages.success(
                request, 
                f"Successfully created {success_count} course assignments."
            )
            
    except Exception as e:
        messages.error(request, f"Error during bulk assignment: {str(e)}")
    
    warn_if_over_seats(request, organization, course_ids)
    return redirect('organization_detail', organization_id=organization.id)


def warn_if_over_seats(request, organization, course_ids=None):
    """Warn when more employees are assigned to a program than were enrolled."""
    from ..models import OrganizationEnrollment
    from django.db.models import Sum

    courses = Course.objects.filter(is_organization_program=True)
    if course_ids is not None:
        courses = courses.filter(id__in=course_ids)
    else:
        courses = courses.filter(assigned_students__organization=organization).distinct()
    for course in courses:
        seats = OrganizationEnrollment.objects.filter(
            organization=organization, course=course, status='approved'
        ).aggregate(total=Sum('number_of_employees'))['total'] or 0
        used = StudentCourseAssignment.objects.filter(
            organization=organization, course=course, is_active=True
        ).count()
        if used > seats:
            messages.warning(
                request,
                f"{organization.name} has {used} employees in {course.title} but enrolled {seats}. "
                f"Update the enrollment so the total price is right."
            )


@login_required
@user_passes_test(is_admin)
def toggle_organization_status(request, organization_id):
    """View to toggle organization active status"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    if request.method != 'POST':
        return _org_redirect(organization, 'information')
    organization.is_active = not organization.is_active
    organization.save()
    
    status = "activated" if organization.is_active else "deactivated"
    messages.success(request, f"Organization '{organization.name}' has been {status}.")
    
    return _org_redirect(organization, 'information')


# AJAX Views for dynamic form management

@login_required
@user_passes_test(is_admin)
def get_student_courses_ajax(request, student_id):
    """AJAX view to get courses assigned to a specific student"""
    
    try:
        student = User.objects.get(id=student_id, user_type='student')
        assignments = StudentCourseAssignment.objects.filter(
            student=student, is_active=True
        ).select_related('course')
        
        courses_data = [
            {
                'id': assignment.course.id,
                'title': assignment.course.title,
                'assigned_date': assignment.assigned_date.strftime('%Y-%m-%d')
            }
            for assignment in assignments
        ]
        
        return JsonResponse({'courses': courses_data})
        
    except User.DoesNotExist:
        return JsonResponse({'error': 'Student not found'}, status=404)


@login_required
@user_passes_test(is_admin)
def validate_student_email_ajax(request):
    """AJAX view to validate if student email is available"""
    
    email = request.GET.get('email', '')
    student_id = request.GET.get('student_id', '')  # For updates
    
    if not email:
        return JsonResponse({'available': False, 'message': 'Email is required'})
    
    # Check if email exists for a different user
    existing_user = User.objects.filter(email=email)
    if student_id:
        existing_user = existing_user.exclude(id=student_id)
    
    if existing_user.exists():
        return JsonResponse({
            'available': False, 
            'message': 'This email is already registered'
        })
    
    return JsonResponse({'available': True, 'message': 'Email is available'})


# Enhanced middleware to check organization student access

def check_organization_student_access(user, course=None, placement_test=False):
    """Helper function to check if organization student has free access"""
    
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Check the student's training period (their own, else the organization's)
    if not user.student_profile.has_active_training:
        return False
    
    # For placement test access
    if placement_test:
        return user.student_profile.has_free_access
    
    # For course access
    if course:
        return StudentCourseAssignment.objects.filter(
            student=user,
            course=course,
            organization=organization,
            is_active=True
        ).exists()
    
    return user.student_profile.has_free_access

@login_required
@user_passes_test(is_admin)
def get_student_data_ajax(request, student_id):
    """AJAX view to get student data for editing - handles both User ID and StudentProfile ID"""
    try:
        # First try to get by StudentProfile ID
        try:
            student_profile = StudentProfile.objects.get(id=student_id)
        except StudentProfile.DoesNotExist:
            # If not found, try to get by User ID (in case student_id is actually user.id)
            try:
                user = User.objects.get(id=student_id, user_type='student')
                student_profile = user.student_profile
            except (User.DoesNotExist, AttributeError):
                return JsonResponse({'error': 'Student not found'}, status=404)
        
        # Build response data with safe field access
        data = {
            'id': student_profile.id,
            'user_id': student_profile.user.id,
            'first_name': student_profile.user.first_name,
            'last_name': student_profile.user.last_name,
            'email': student_profile.user.email,
            'student_id': student_profile.student_id or '',
            'proficiency_level': student_profile.proficiency_level or '',
            'teachers': [
                {'course': row.course_id, 'teacher': row.teacher_id}
                for row in student_profile.user.teacher_assignments.all()
            ],
            'organization': student_profile.organization.id if hasattr(student_profile, 'organization') and student_profile.organization else None,
            'courses': [],  # Will be populated below
        }
        
        # Add enhanced fields if they exist
        if hasattr(student_profile, 'has_free_access'):
            data['has_free_access'] = student_profile.has_free_access
        if hasattr(student_profile, 'is_active'):
            data['is_active'] = student_profile.is_active
        if hasattr(student_profile, 'enrollment_date'):
            data['enrollment_date'] = student_profile.enrollment_date.isoformat() if student_profile.enrollment_date else None
            
        # Get course assignments if StudentCourseAssignment model exists
        try:
            from ..models import StudentCourseAssignment
            course_assignments = StudentCourseAssignment.objects.filter(
                student=student_profile.user, is_active=True
            ).select_related('course')
            data['courses'] = [
                {
                    'id': assignment.course.id,
                    'title': assignment.course.title,
                    'assigned_date': assignment.assigned_date.isoformat()
                }
                for assignment in course_assignments
            ]
        except (ImportError, AttributeError):
            # StudentCourseAssignment model doesn't exist yet
            data['courses'] = []
        
        return JsonResponse(data)
        
    except Exception as e:
        # Log the error for debugging
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Error in get_student_data_ajax: {str(e)}")
        
        return JsonResponse({
            'error': 'Error loading student data',
            'details': str(e) if request.user.is_superuser else 'Please try again'
        }, status=500)


@login_required
@user_passes_test(is_admin)
def review_organization_enrollment(request, enrollment_id):
    """Approve or reject an organization's program enrollment request."""
    from ..models import OrganizationEnrollment

    enrollment = get_object_or_404(OrganizationEnrollment, id=enrollment_id)
    if request.method != 'POST':
        return redirect('admin_dashboard')
    action = request.POST.get('action')
    if action == 'approve':
        enrollment.approve(request.user)
        org = enrollment.organization
        messages.success(
            request,
            f"Approved: {org.name} can enroll {enrollment.number_of_employees} employee(s) in "
            f"{enrollment.course.title}. Add the employees from the organization page."
        )
        if not org.end_date:
            messages.warning(request, f"Set {org.name}'s training period so its employees can access their courses.")
            return redirect('set_organization_period', organization_id=org.id)
        return _org_redirect(org, 'programs')
    if action == 'reject':
        enrollment.reject(request.user)
        messages.info(request, f"Rejected the request from {enrollment.organization_name}.")
    return redirect(f"{reverse('admin_dashboard')}#organizations")


@login_required
@user_passes_test(is_admin)
def add_organization_enrollment(request, organization_id):
    """Admin enrolls an existing organization in a program for N employees."""
    from courses.forms import OrganizationEnrollmentAdminForm

    organization = get_object_or_404(Organization, id=organization_id)
    form = OrganizationEnrollmentAdminForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        enrollment = form.save(commit=False)
        enrollment.organization = organization
        if enrollment.price_per_employee is None:
            enrollment.price_per_employee = enrollment.course.price_per_employee or 0
        enrollment.organization_name = organization.name
        enrollment.contact_person = organization.contact_person
        enrollment.contact_email = organization.contact_email
        enrollment.contact_phone = organization.contact_phone or ''
        enrollment.status = 'approved'
        enrollment.reviewed_by = request.user
        enrollment.reviewed_at = timezone.now()
        enrollment.save()
        messages.success(
            request,
            f"{organization.name} enrolled in {enrollment.course.title} for "
            f"{enrollment.number_of_employees} employee(s): RWF {enrollment.total_price:,.0f}."
        )
        return _org_redirect(organization, 'programs')
    if request.method == 'POST':
        messages.error(request, "Please fix the errors in the program enrollment form.")
    return _org_redirect(organization, 'programs')
