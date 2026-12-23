"""accounts.views: users views."""
from ._common import (  # noqa: F401
    logger,
    AdminPasswordResetForm,
    AdminUserCreationForm,
    Course,
    CourseApproval,
    CoursePeriod,
    CoursePeriodForm,
    EnhancedStudentCreationForm,
    Max,
    Organization,
    Paginator,
    PasswordChangeForm,
    PaymentProof,
    Q,
    StudentCourseAssignment,
    StudentProfile,
    StudentProfileUpdateForm,
    TeacherCreateForm,
    TeacherProfileUpdateForm,
    User,
    UserEditForm,
    UserRoleChangeForm,
    get_object_or_404,
    is_admin,
    is_teacher,
    login_required,
    messages,
    redirect,
    render,
    settings,
    timezone,
    transaction,
    update_session_auth_hash,
    user_passes_test,
)

@login_required
@user_passes_test(is_admin)
def payment_approval(request, payment_id):
    """
    Handle payment approval or rejection with proper error handling for notifications
    """
    payment = get_object_or_404(PaymentProof, id=payment_id)
    action = request.POST.get('action')
    
    if action == 'approve':
        payment.status = 'approved'
        payment.processed_at = timezone.now()
        payment.save()
        
        # Registration cleared: unlock the placement test or the course
        try:
            from courses.enrollment import complete_registration
            complete_registration(payment.user, payment.course, approved_by=request.user)
        except Exception:
            logger.exception("Failed to complete registration for payment %s", payment.id)
        messages.success(request, f'Payment for {payment.user.username} has been approved')
        
        # Try to send payment status notification to student
        try:
            from notifications.student_notifications import payment_status_notification
            if hasattr(settings, 'SITE_URL'):
                payment_status_notification(payment)
        except Exception as e:
            print(f"Failed to send student payment notification: {e}")
            # Don't fail the approval process due to email issues
        
        # If payment is for a course with assigned teacher, try to notify teacher too
        try:
            # Skipped automatically when the student has no teacher for this course.
            from notifications.teacher_notifications import payment_approval_teacher_notification
            payment_approval_teacher_notification(payment)
        except Exception as e:
            print(f"Failed to send teacher payment notification: {e}")
            # Don't fail the approval process due to email issues
        
    elif action == 'reject':
        payment.status = 'rejected'
        payment.processed_at = timezone.now()
        payment.save()
        messages.info(request, f'Payment for {payment.user.username} has been rejected')
        
        # Try to send payment status notification to student
        try:
            from notifications.student_notifications import payment_status_notification
            if hasattr(settings, 'SITE_URL'):
                payment_status_notification(payment)
        except Exception as e:
            print(f"Failed to send student payment rejection notification: {e}")
            # Don't fail the rejection process due to email issues
    
    return redirect('admin_dashboard')

@login_required
@user_passes_test(is_admin)
def assign_teacher(request, student_id):
    """Assign the student's teacher course by course (a different teacher per course is fine)."""
    from ..models import TeacherAssignment
    from ..teaching import set_teacher, student_courses

    student = get_object_or_404(User, id=student_id, user_type='student')
    StudentProfile.objects.get_or_create(user=student)
    teachers = list(User.objects.filter(user_type='teacher', is_active=True).order_by('first_name', 'last_name', 'username'))
    teachers_by_id = {str(t.id): t for t in teachers}
    courses = list(student_courses(student))
    general = TeacherAssignment.objects.filter(student=student, course__isnull=True).select_related('teacher').first()
    current = {row.course_id: row.teacher for row in
               TeacherAssignment.objects.filter(student=student, course__isnull=False).select_related('teacher')}

    if request.method == 'POST':
        changes = []
        slots = [(c, f'teacher_{c.id}') for c in courses]
        if general or not courses:
            slots.append((None, 'teacher_general'))
        for course, field in slots:
            if field not in request.POST:
                continue
            raw = request.POST.get(field, '')
            if raw and raw not in teachers_by_id:
                messages.error(request, 'Please choose a teacher from the list.')
                return redirect('assign_teacher', student_id=student.id)
            new_teacher = teachers_by_id.get(raw)
            previous = set_teacher(student, course, new_teacher, assigned_by=request.user)
            if previous != new_teacher:
                changes.append((course, previous, new_teacher))

        name = student.get_full_name() or student.username
        if not changes:
            messages.info(request, 'No changes made.')
        for course, previous, new_teacher in changes:
            where = course.title if course else 'general'
            if new_teacher is None:
                messages.info(request, f'{where}: teacher removed for {name}.')
                continue
            messages.success(request, f'{where}: {new_teacher.get_full_name() or new_teacher.username} now teaches {name}.')
            _notify_teacher_assignment(request, student, new_teacher, course)
        return redirect('assign_teacher', student_id=student.id)

    rows = [{'course': c, 'teacher': current.get(c.id), 'field': f'teacher_{c.id}'} for c in courses]
    return render(request, 'accounts/assign_teacher.html', {
        'student': student,
        'teachers': teachers,
        'rows': rows,
        'general': general,
        'show_general': bool(general) or not courses,
    })


def _notify_teacher_assignment(request, student, teacher, course):
    """Email the admin, the student and the teacher; never block on email errors."""
    failed = False
    try:
        from notifications.admin_notifications import student_teacher_assignment_notification
        student_teacher_assignment_notification(student, teacher)
    except Exception:
        failed = True
    try:
        from notifications.student_notifications import teacher_assignment_student_notification
        teacher_assignment_student_notification(student, teacher)
    except Exception:
        failed = True
    try:
        from notifications.teacher_notifications import student_assignment_notification
        student_assignment_notification(student, teacher)
    except Exception:
        failed = True
    if failed:
        messages.warning(request, 'Assignment saved, but some notification emails could not be sent.')

@login_required
@user_passes_test(is_admin)
def toggle_user_status(request, user_id):
    user = get_object_or_404(User, id=user_id)
    
    if user.is_active:
        user.is_active = False
        status_msg = 'deactivated'
    else:
        user.is_active = True
        status_msg = 'activated'
    
    user.save()
    messages.success(request, f'{user.username}\'s account has been {status_msg}')
    return redirect('admin_dashboard')

@login_required
@user_passes_test(is_admin)
def create_teacher(request):
    if request.method == 'POST':
        form = TeacherCreateForm(request.POST)
        if form.is_valid():
            teacher = form.save()
            
            # Check if any courses were selected
            courses = form.cleaned_data.get('courses', [])
            if courses:
                courses_str = ", ".join([course.title for course in courses])
                messages.success(request, f'Teacher account created successfully. Assigned to courses: {courses_str}')
            else:
                messages.success(request, 'Teacher account created successfully. This teacher can teach all courses.')
                
            return redirect('admin_dashboard')
    else:
        form = TeacherCreateForm()
    
    return render(request, 'accounts/create_teacher.html', {'form': form})

@login_required
@user_passes_test(is_admin)
def set_student_dates(request, student_id):
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    if request.method == 'POST':
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if start_date and end_date:
            student.start_date = start_date
            student.end_date = end_date
            student.save()
            messages.success(request, f'Start and end dates set for {student.username}')
            return redirect('admin_dashboard')
    
    return render(request, 'accounts/set_student_dates.html', {'student': student})

@login_required
@user_passes_test(is_admin)
def assign_student_id(request, student_id):
    """View for admin to assign a unique 5-digit Student ID to a student"""
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    # Check if student already has an ID
    if student.student_id:
        messages.info(request, f"Student already has ID: {student.student_id}")
        return redirect('admin_dashboard')
    
    # Find the highest existing student ID and increment by 1, starting from "00000"
    max_id = User.objects.filter(student_id__isnull=False).exclude(student_id='').aggregate(
        Max('student_id')
    )['student_id__max']
    
    if max_id:
        # Convert the highest ID to integer and increment
        try:
            next_id = int(max_id) + 1
        except ValueError:
            # If conversion fails, start from 0
            next_id = 0
    else:
        # If no IDs exist yet, start from 0
        next_id = 0
    
    # Format as 5-digit string with leading zeros
    new_id = f"{next_id:05d}"
    
    # Assign the new ID to the student
    student.student_id = new_id
    student.save()
    
    messages.success(request, f"Student ID {new_id} assigned to {student.get_full_name() or student.username} successfully.")
    return redirect('admin_dashboard')

@login_required
def update_profile(request):
    """View for students to update their profile information and password"""
    # Check if user is a student
    if not request.user.user_type == 'student':
        messages.error(request, "Only students can access this page.")
        return redirect('home')
    
    # Handle profile update form
    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = StudentProfileUpdateForm(request.POST, instance=request.user)
            password_form = PasswordChangeForm(user=request.user)
            
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile has been updated successfully!")
                return redirect('update_profile')
                
        # Handle password change form
        elif 'change_password' in request.POST:
            profile_form = StudentProfileUpdateForm(instance=request.user)
            password_form = PasswordChangeForm(request.user, request.POST)
            
            if password_form.is_valid():
                password_form.save()
                # Re-authenticate the user with new password
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, request.user)  # Keep the user logged in
                messages.success(request, "Your password has been changed successfully!")
                return redirect('update_profile')
    else:
        profile_form = StudentProfileUpdateForm(instance=request.user)
        password_form = PasswordChangeForm(user=request.user)
    
    return render(request, 'accounts/update_profile.html', {
        'profile_form': profile_form,
        'password_form': password_form
    })

@login_required
@user_passes_test(is_teacher)
def teacher_update_profile(request):
    """View for teachers to update their profile information and password"""
    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = TeacherProfileUpdateForm(request.POST, instance=request.user)
            password_form = PasswordChangeForm(user=request.user)
            
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile has been updated successfully!")
                return redirect('teacher_update_profile')
                
        # Handle password change form
        elif 'change_password' in request.POST:
            profile_form = TeacherProfileUpdateForm(instance=request.user)
            password_form = PasswordChangeForm(request.user, request.POST)
            
            if password_form.is_valid():
                password_form.save()
                # Re-authenticate the user with new password
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, request.user)  # Keep the user logged in
                messages.success(request, "Your password has been changed successfully!")
                return redirect('teacher_update_profile')
    else:
        profile_form = TeacherProfileUpdateForm(instance=request.user)
        password_form = PasswordChangeForm(user=request.user)
    
    return render(request, 'accounts/teacher_update_profile.html', {
        'profile_form': profile_form,
        'password_form': password_form
    })

@login_required
@user_passes_test(is_admin)
def set_course_periods(request, student_id):
    """View for admin to set course periods for a student"""
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    # Get all courses the student has access to (via approved payments)
    courses = Course.objects.filter(
        id__in=PaymentProof.objects.filter(
            user=student,
            status='approved'
        ).values_list('course_id', flat=True)
    )
    
    # Get existing course periods for this student
    existing_periods = CoursePeriod.objects.filter(student=student)
    
    if request.method == 'POST':
        # Handle addition of a new course period
        if 'add_period' in request.POST:
            form = CoursePeriodForm(student, request.POST)
            if form.is_valid():
                course_period = form.save(commit=False)
                course_period.student = student
                course_period.save()
                
                # Send notification to admin
                from notifications.admin_notifications import course_period_update_notification
                course_period_update_notification(course_period)
                
                # Send notification to student
                from notifications.student_notifications import course_period_reminder_notification
                course_period_reminder_notification(course_period)
                
                # If student has a teacher assigned, send notification to teacher
                from notifications.teacher_notifications import course_period_update_teacher_notification
                course_period_update_teacher_notification(course_period)
                
                messages.success(request, f"Course period added for {student.username} successfully.")
                return redirect('set_course_periods', student_id=student.id)
        
        # Handle editing of an existing course period
        elif 'edit_period' in request.POST:
            period_id = request.POST.get('period_id')
            course_period = get_object_or_404(CoursePeriod, id=period_id, student=student)
            
            form = CoursePeriodForm(student, request.POST, instance=course_period)
            if form.is_valid():
                form.save()
                
                # Send notification to admin
                from notifications.admin_notifications import course_period_update_notification
                course_period_update_notification(course_period)
                
                # Send notification to student
                from notifications.student_notifications import course_period_reminder_notification
                course_period_reminder_notification(course_period)
                
                # If student has a teacher assigned, send notification to teacher
                from notifications.teacher_notifications import course_period_update_teacher_notification
                course_period_update_teacher_notification(course_period)
                
                messages.success(request, f"Course period updated for {student.username} successfully.")
                return redirect('set_course_periods', student_id=student.id)
        
        # Handle deletion of a course period
        elif 'delete_period' in request.POST:
            period_id = request.POST.get('period_id')
            course_period = get_object_or_404(CoursePeriod, id=period_id, student=student)
            course_title = course_period.course.title
            course_period.delete()
            messages.success(request, f"Course period for {course_title} deleted successfully.")
            return redirect('set_course_periods', student_id=student.id)
    
    # Create a form for adding a new course period
    form = CoursePeriodForm(student)
    
    # Create forms for editing existing course periods
    edit_forms = []
    for period in existing_periods:
        edit_form = CoursePeriodForm(student, instance=period)
        edit_forms.append({
            'period': period,
            'form': edit_form
        })
    
    return render(request, 'accounts/set_course_periods.html', {
        'student': student,
        'form': form,
        'edit_forms': edit_forms,
        'existing_periods': existing_periods
    })


@login_required
@user_passes_test(is_admin)
def create_student(request):
    """Enhanced view for admin to create a student account with organization features"""
    if request.method == 'POST':
        form = EnhancedStudentCreationForm(request.POST)
        if form.is_valid():
            # Get form data
            email = form.cleaned_data.get('email')
            password = form.cleaned_data.get('password')
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            organization = form.cleaned_data.get('organization')
            courses = form.cleaned_data.get('courses', [])
            
            try:
                with transaction.atomic():
                    # Create user with student type
                    user = User.objects.create_user(
                        username=email,
                        email=email,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        user_type='student'
                    )
                    
                    # Create student profile
                    student_profile_data = {
                        'user': user,
                        'student_id': form.cleaned_data.get('student_id'),
                        'proficiency_level': form.cleaned_data.get('proficiency_level'),
                    }
                    
                    # Add enhanced fields if they exist
                    if organization:
                        student_profile_data['organization'] = organization
                        
                        # PRESERVE LOGIC: Organization students get free access and skip placement test
                        if hasattr(StudentProfile, 'has_free_access'):
                            student_profile_data['has_free_access'] = True
                        if hasattr(StudentProfile, 'is_active'):
                            student_profile_data['is_active'] = True
                            
                        # PRESERVE LOGIC: Auto-assign proficiency level to skip placement test
                        if not student_profile_data.get('proficiency_level'):
                            student_profile_data['proficiency_level'] = 'intermediate'  # Skip placement test
                    
                    student_profile = StudentProfile.objects.create(**student_profile_data)

                    teacher = form.cleaned_data.get('assigned_teacher')
                    if teacher:
                        from ..teaching import set_teacher
                        for course in (courses or [None]):
                            set_teacher(user, course, teacher, assigned_by=request.user)
                    
                    # Handle organization-specific logic
                    if organization:
                        # FIXED: Create placement test approval for organization students (no placement_test_taken field)
                        CourseApproval.objects.create(
                            student=user,
                            course=None,  # General approval for placement test bypass
                            is_placement_test_paid=True,  # PRESERVE LOGIC: They skip placement test
                            approved_by=request.user,
                            payment_amount=0.00,
                            payment_reference=f'ORG_{organization.id}_PLACEMENT_FREE',
                            is_organization_student=True
                            # REMOVED: placement_test_taken (field doesn't exist in database)
                        )
                        
                        # Create course assignments if courses are selected and model exists
                        try:
                            from ..models import StudentCourseAssignment
                            for course in courses:
                                StudentCourseAssignment.objects.create(
                                    student=user,
                                    course=course,
                                    organization=organization,
                                    assigned_by=request.user
                                )
                        except ImportError:
                            # StudentCourseAssignment model doesn't exist yet
                            pass
                    else:
                        # For non-organization students, create basic approval if needed
                        if not CourseApproval.objects.filter(student=user, course=None).exists():
                            CourseApproval.objects.create(
                                student=user,
                                course=None,
                                is_placement_test_paid=False,  # They need to pay for placement test
                                approved_by=request.user
                                # REMOVED: placement_test_taken (field doesn't exist in database)
                            )
                    
                    # Send notification
                    try:
                        from notifications.admin_notifications import new_user_registration_notification
                        new_user_registration_notification(user)
                    except ImportError:
                        pass  # Notifications not set up yet
                    
                    success_message = f"Student account for {user.get_full_name()} created successfully."
                    if organization:
                        success_message += f" Organization: {organization.name}"
                        success_message += " (Placement test bypassed for organization student)"
                    if courses:
                        success_message += f" Courses assigned: {len(courses)}"
                        
                    messages.success(request, success_message)
                    return redirect('admin_dashboard')
                    
            except Exception as e:
                messages.error(request, f"Error creating student: {str(e)}")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = EnhancedStudentCreationForm()
    
    # Get context data
    context = {
        'form': form,
        'organizations': Organization.objects.filter(is_active=True),
        'courses': Course.objects.filter(is_active=True),
        'teachers': User.objects.filter(user_type='teacher', is_active=True),
        'title': 'Create Student Account'
    }
    
    return render(request, 'accounts/create_student.html', context)

# Add these views to your accounts/views.py file



@login_required
@user_passes_test(is_admin)
def user_management(request):
    """View for comprehensive user management"""
    
    # Get search and filter parameters
    search_query = request.GET.get('search', '')
    user_type_filter = request.GET.get('user_type', '')
    status_filter = request.GET.get('status', '')
    
    # Base queryset
    users = User.objects.all().order_by('-date_joined')
    
    # Apply search filter
    if search_query:
        users = users.filter(
            Q(username__icontains=search_query) |
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query) |
            Q(email__icontains=search_query)
        )
    
    # Apply user type filter
    if user_type_filter:
        users = users.filter(user_type=user_type_filter)
    
    # Apply status filter
    if status_filter == 'active':
        users = users.filter(is_active=True)
    elif status_filter == 'inactive':
        users = users.filter(is_active=False)
    elif status_filter == 'staff':
        users = users.filter(is_staff=True)
    elif status_filter == 'superuser':
        users = users.filter(is_superuser=True)
    
    # Pagination
    paginator = Paginator(users, 20)  # Show 20 users per page
    page_number = request.GET.get('page')
    users_page = paginator.get_page(page_number)
    
    # Get user statistics
    total_users = User.objects.count()
    active_users = User.objects.filter(is_active=True).count()
    students_count = User.objects.filter(user_type='student').count()
    teachers_count = User.objects.filter(user_type='teacher').count()
    admins_count = User.objects.filter(user_type='admin').count()
    
    context = {
        'users': users_page,
        'search_query': search_query,
        'user_type_filter': user_type_filter,
        'status_filter': status_filter,
        'user_type_choices': User.USER_TYPE_CHOICES,
        'total_users': total_users,
        'active_users': active_users,
        'students_count': students_count,
        'teachers_count': teachers_count,
        'admins_count': admins_count,
    }
    
    return render(request, 'accounts/user_management.html', context)


@login_required
@user_passes_test(is_admin)
def create_user(request):
    """View for admin to create a new user with any role"""
    
    if request.method == 'POST':
        form = AdminUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            
            # Send notification based on user type
            try:
                if user.user_type == 'student':
                    from notifications.student_notifications import registration_confirmation_notification
                    registration_confirmation_notification(user)
                # Add teacher/admin notifications if needed
                
            except Exception as e:
                print(f"Failed to send registration notification: {e}")
            
            messages.success(
                request, 
                f'{user.get_user_type_display()} "{user.get_full_name() or user.username}" has been created successfully!'
            )
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = AdminUserCreationForm()
    
    context = {
        'form': form,
        'title': 'Create New User',
        'submit_text': 'Create User'
    }
    
    return render(request, 'accounts/user_form.html', context)


@login_required
@user_passes_test(is_admin)
def edit_user(request, user_id):
    """View for admin to edit user basic information"""
    
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        form = UserEditForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f'User "{user.get_full_name() or user.username}" has been updated successfully!')
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UserEditForm(instance=user)
    
    context = {
        'form': form,
        'user_obj': user,  # Avoid conflict with request.user
        'title': f'Edit User: {user.get_full_name() or user.username}',
        'submit_text': 'Update User'
    }
    
    return render(request, 'accounts/user_form.html', context)


@login_required
@user_passes_test(is_admin)
def change_user_role(request, user_id):
    """View for admin to change user role and permissions"""
    
    user = get_object_or_404(User, id=user_id)
    
    # Prevent admin from changing their own role to avoid lockout
    if user == request.user and request.method == 'POST':
        messages.warning(request, "You cannot change your own role to prevent account lockout.")
        return redirect('user_management')
    
    if request.method == 'POST':
        form = UserRoleChangeForm(request.POST, instance=user)
        if form.is_valid():
            old_user_type = user.user_type
            updated_user = form.save()
            new_user_type = updated_user.user_type
            
            # Log the role change
            if old_user_type != new_user_type:
                messages.success(
                    request, 
                    f'User "{user.get_full_name() or user.username}" role changed from {old_user_type.title()} to {new_user_type.title()}'
                )
            else:
                messages.success(request, f'User "{user.get_full_name() or user.username}" permissions updated successfully!')
            
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UserRoleChangeForm(instance=user)
    
    context = {
        'form': form,
        'user_obj': user,
        'title': f'Change Role: {user.get_full_name() or user.username}',
        'submit_text': 'Update Role'
    }
    
    return render(request, 'accounts/user_role_form.html', context)


@login_required
@user_passes_test(is_admin)
def reset_user_password(request, user_id):
    """View for admin to reset user password"""
    
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        form = AdminPasswordResetForm(request.POST)
        if form.is_valid():
            new_password = form.cleaned_data['new_password2']
            user.set_password(new_password)
            user.save()
            
            # If the admin is changing their own password, update the session
            if user == request.user:
                update_session_auth_hash(request, user)
            
            messages.success(
                request, 
                f'Password for "{user.get_full_name() or user.username}" has been reset successfully!'
            )
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = AdminPasswordResetForm()
    
    context = {
        'form': form,
        'user_obj': user,
        'title': f'Reset Password: {user.get_full_name() or user.username}',
        'submit_text': 'Reset Password'
    }
    
    return render(request, 'accounts/password_reset_form.html', context)


@login_required
@user_passes_test(is_admin)
def delete_user(request, user_id):
    """View for admin to delete a user (with confirmation)"""
    
    user = get_object_or_404(User, id=user_id)
    
    # Prevent admin from deleting themselves
    if user == request.user:
        messages.error(request, "You cannot delete your own account.")
        return redirect('user_management')
    
    if request.method == 'POST':
        username = user.get_full_name() or user.username
        user_type = user.get_user_type_display()
        
        # Delete the user
        user.delete()
        
        messages.success(request, f'{user_type} "{username}" has been deleted successfully!')
        return redirect('user_management')
    
    context = {
        'user_obj': user,
        'title': f'Delete User: {user.get_full_name() or user.username}'
    }
    
    return render(request, 'accounts/delete_user_confirm.html', context)


@login_required
@user_passes_test(is_admin)
def bulk_user_actions(request):
    """View for admin to perform bulk actions on users"""
    
    if request.method == 'POST':
        action = request.POST.get('action')
        user_ids = request.POST.getlist('user_ids')
        
        if not user_ids:
            messages.error(request, 'No users selected.')
            return redirect('user_management')
        
        users = User.objects.filter(id__in=user_ids)
        count = users.count()
        
        if action == 'activate':
            users.update(is_active=True)
            messages.success(request, f'{count} user(s) activated successfully!')
            
        elif action == 'deactivate':
            # Prevent admin from deactivating themselves
            users.exclude(id=request.user.id).update(is_active=False)
            if str(request.user.id) in user_ids:
                messages.warning(request, 'Cannot deactivate your own account.')
            messages.success(request, f'{count} user(s) deactivated successfully!')
            
        elif action == 'delete':
            # Prevent admin from deleting themselves
            users_to_delete = users.exclude(id=request.user.id)
            deleted_count = users_to_delete.count()
            users_to_delete.delete()
            if str(request.user.id) in user_ids:
                messages.warning(request, 'Cannot delete your own account.')
            messages.success(request, f'{deleted_count} user(s) deleted successfully!')
        
        else:
            messages.error(request, 'Invalid action selected.')
    
    return redirect('user_management')
    
@login_required
@user_passes_test(is_admin)
def update_payment_settings(request):
    """Update payment settings from admin dashboard"""
    from courses.models import PaymentSettings
    
    if request.method == 'POST':
        # Get or create payment settings
        payment_settings = PaymentSettings.get_settings()
        
        # Update fields from form
        payment_settings.payment_title = request.POST.get('payment_title', 'Payment Instructions')
        payment_settings.reference_format = request.POST.get('reference_format', 'Your full name + Course title')
        payment_settings.mtn_momo_code = request.POST.get('mtn_momo_code', '*182*8*1#')
        payment_settings.mtn_momo_name = request.POST.get('mtn_momo_name', 'E-Learning Platform')
        
        # Save the settings
        payment_settings.save()
        
        messages.success(request, 'Payment settings updated successfully!')
        return redirect('admin_dashboard')
    
    # If not POST, redirect back to admin dashboard
    return redirect('admin_dashboard')
