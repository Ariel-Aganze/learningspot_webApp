"""courses.views: management views."""
from ._common import (  # noqa: F401
    Course,
    CourseForm,
    CourseLevel,
    CourseLevelForm,
    PaymentProof,
    Quiz,
    StudentProfile,
    ValidationError,
    get_object_or_404,
    get_teacher_courses,
    is_admin,
    login_required,
    messages,
    redirect,
    render,
    transaction,
    user_passes_test,
)

@login_required
@user_passes_test(is_admin)
def course_create(request):
    """Create a new course with proper error handling"""
    if request.method == 'POST':
        form = CourseForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                with transaction.atomic():
                    course = form.save(commit=False)
                    
                    # Generate unique slug before saving
                    course.slug = course.generate_unique_slug()
                    course.save()
                    
                    messages.success(request, f'Course "{course.title}" created successfully!')
                    
                    if course.is_self_paced:
                        messages.info(request, 'Now build the course: add modules and lessons.')
                        return redirect('course_curriculum', course_id=course.id)
                    
                    # Redirect based on whether course is active
                    if course.is_active:
                        # Only redirect to public detail if active
                        return redirect('course_detail', slug=course.slug)
                    else:
                        # Redirect to admin dashboard or course list for inactive courses
                        messages.info(request, 'Course created as inactive. Activate it when ready.')
                        return redirect('admin_dashboard')
                        
            except ValidationError as e:
                messages.error(request, f'Validation error: {e}')
            except Exception as e:
                messages.error(request, f'Error creating course: {str(e)}')
                # Log the full error for debugging
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Course creation error: {str(e)}", exc_info=True)
    else:
        form = CourseForm()
    
    return render(request, 'courses/course_form.html', {
        'form': form, 
        'title': 'Create Course'
    })


@login_required
@user_passes_test(is_admin)
def course_update(request, course_id):
    """Update course with proper slug handling"""
    course = get_object_or_404(Course, id=course_id)
    old_slug = course.slug
    
    if request.method == 'POST':
        form = CourseForm(request.POST, request.FILES, instance=course)
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated_course = form.save(commit=False)
                    
                    # Check if title changed and regenerate slug if needed
                    if updated_course.title != Course.objects.get(pk=course.pk).title:
                        updated_course.slug = updated_course.generate_unique_slug()
                        messages.info(request, f'Slug updated from "{old_slug}" to "{updated_course.slug}"')
                    
                    updated_course.save()
                    messages.success(request, f'Course "{updated_course.title}" updated successfully!')
                    
                    # Redirect appropriately
                    if updated_course.is_active:
                        return redirect('course_detail', slug=updated_course.slug)
                    else:
                        return redirect('admin_dashboard')
                        
            except Exception as e:
                messages.error(request, f'Error updating course: {str(e)}')
    else:
        form = CourseForm(instance=course)
    
    return render(request, 'courses/course_form.html', {
        'form': form,
        'title': 'Update Course',
        'course': course
    })


@login_required
@user_passes_test(is_admin)
def course_level_create(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    
    if request.method == 'POST':
        form = CourseLevelForm(request.POST)
        if form.is_valid():
            level = form.save(commit=False)
            level.course = course
            level.save()
            messages.success(request, 'Course level created successfully.')
            return redirect('course_detail', slug=course.slug)
    else:
        form = CourseLevelForm()
    
    return render(request, 'courses/course_level_form.html', {
        'form': form,
        'course': course,
        'title': 'Add Course Level'
    })

@login_required
@user_passes_test(is_admin)
def course_level_update(request, level_id):
    level = get_object_or_404(CourseLevel, id=level_id)
    course = level.course
    
    if request.method == 'POST':
        form = CourseLevelForm(request.POST, instance=level)
        if form.is_valid():
            form.save()
            messages.success(request, 'Course level updated successfully.')
            return redirect('course_detail', slug=course.slug)
    else:
        form = CourseLevelForm(instance=level)
    
    return render(request, 'courses/course_level_form.html', {
        'form': form,
        'course': course,
        'level': level,
        'title': 'Update Course Level'
    })


@login_required
@user_passes_test(lambda u: u.user_type == 'teacher')
def teacher_course_management(request, slug):
    course = get_object_or_404(Course, slug=slug)
    
    # UPDATED: Check if teacher has access to this course using the helper function
    teacher_courses = get_teacher_courses(request.user)
    if course not in teacher_courses:
        messages.error(request, "You don't have permission to manage this course.")
        return redirect('teacher_dashboard')
    
    # Verify that this teacher has students assigned to this course
    from accounts.teaching import students_of
    student_profiles = StudentProfile.objects.filter(
        user__in=students_of(request.user, course)
    ).select_related('user')
    
    # Get course materials
    materials = course.materials.all()
    
    # Get assignments
    assignments = course.assignments.all()
    
    # Get quizzes
    quizzes = Quiz.objects.filter(course=course)
    
    context = {
        'course': course,
        'materials': materials,
        'assignments': assignments,
        'quizzes': quizzes,
        'student_profiles': student_profiles
    }
    
    return render(request, 'courses/teacher_course_management.html', context)


@login_required
@user_passes_test(is_admin)
def course_admin_detail(request, slug):
    """Admin view for course details - can see inactive courses"""
    course = get_object_or_404(Course, slug=slug)
    levels = course.levels.all()
    
    # Count enrolled students
    from accounts.models import PaymentProof
    enrolled_count = PaymentProof.objects.filter(
        course=course, 
        status='approved'
    ).count()
    
    # Get recent enrollments - FIX: use 'submitted_at' instead of 'created_at'
    recent_enrollments = PaymentProof.objects.filter(
        course=course
    ).order_by('-submitted_at')[:5]
    
    return render(request, 'courses/course_admin_detail.html', {
        'course': course,
        'levels': levels,
        'enrolled_count': enrolled_count,
        'recent_enrollments': recent_enrollments
    })

@login_required
@user_passes_test(is_admin)
def toggle_course_status(request, course_id):
    """Toggle course active/inactive status"""
    course = get_object_or_404(Course, id=course_id)
    
    course.is_active = not course.is_active
    course.save()
    
    status = "activated" if course.is_active else "deactivated"
    messages.success(request, f'Course "{course.title}" has been {status}.')
    
    if course.is_active:
        return redirect('course_detail', slug=course.slug)
    else:
        return redirect('admin_dashboard')
    

@login_required
@user_passes_test(is_admin)
def admin_course_list(request):
    """Admin view to see all courses including inactive ones"""
    courses = Course.objects.all().order_by('-created_at')
    
    # Add enrolled count for each course
    from accounts.models import PaymentProof
    for course in courses:
        course.enrolled_count = PaymentProof.objects.filter(
            course=course,
            status='approved'
        ).count()
    
    return render(request, 'courses/admin_course_list.html', {
        'courses': courses
    })
