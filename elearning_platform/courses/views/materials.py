"""courses.views: materials views."""
from ._common import (  # noqa: F401
    Course,
    CourseMaterial,
    CourseMaterialForm,
    PaymentProof,
    get_object_or_404,
    get_teacher_courses,
    is_teacher_or_admin,
    login_required,
    messages,
    redirect,
    render,
    settings,
    timezone,
    user_passes_test,
)

# Course Materials Management Views
@login_required
@user_passes_test(is_teacher_or_admin)
def material_list(request, course_id=None):
    """View for listing course materials, can be filtered by course_id"""
    
    if course_id:
        course = get_object_or_404(Course, id=course_id)
        materials = CourseMaterial.objects.filter(course=course).order_by('order', 'title')
        title = f"Materials for {course.title}"
    else:
        # For admin/teachers, show materials for courses they can access
        if request.user.is_staff or request.user.is_superuser:
            # Admins can see all materials
            materials = CourseMaterial.objects.all().order_by('course__title', 'order', 'title')
        else:
            # UPDATED: Teachers can see materials for courses they can teach
            teacher_courses = get_teacher_courses(request.user)
            materials = CourseMaterial.objects.filter(course__in=teacher_courses).order_by('course__title', 'order', 'title')
        
        title = "All Course Materials"
        course = None
    
    context = {
        'materials': materials,
        'title': title,
        'course': course
    }
    
    return render(request, 'courses/material_list.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_create(request, course_id=None):
    """
    View for creating a new course material with email notifications to enrolled students
    """
    # If course_id is provided, pre-select that course
    initial_data = {}
    if course_id:
        course = get_object_or_404(Course, id=course_id)
        initial_data = {'course': course}
    
    if request.method == 'POST':
        form = CourseMaterialForm(request.POST, request.FILES)
        if form.is_valid():
            material = form.save()
            messages.success(request, "Learning material created successfully!")
            
            # Get all enrolled students for this course
            enrolled_students = []
            
            # Method 1: Students with approved payments
            from accounts.models import PaymentProof
            approved_payments = PaymentProof.objects.filter(
                course=material.course,
                status='approved'
            ).select_related('user')
            
            for payment in approved_payments:
                if payment.user not in enrolled_students:
                    enrolled_students.append(payment.user)
            
            # Method 2: If using course periods
            try:
                from accounts.models import CoursePeriod
                active_periods = CoursePeriod.objects.filter(
                    course=material.course,
                    start_date__lte=timezone.now().date(),
                    end_date__gte=timezone.now().date()
                ).select_related('student')
                
                for period in active_periods:
                    if period.student not in enrolled_students:
                        enrolled_students.append(period.student)
            except:
                pass
            
            # Send notifications to enrolled students
            notifications_sent = 0
            notification_failures = []
            
            for student in enrolled_students:
                try:
                    from notifications.student_notifications import new_course_material_notification
                    if hasattr(settings, 'SITE_URL'):
                        new_course_material_notification(material, student)
                        notifications_sent += 1
                    else:
                        notification_failures.append(f"{student.username}: SITE_URL not configured")
                except Exception as e:
                    notification_failures.append(f"{student.username}: {str(e)}")
                    print(f"Failed to send material notification to {student.email}: {e}")
            
            # Add notification status to success message
            if enrolled_students:
                if notifications_sent == len(enrolled_students):
                    messages.success(request, 
                        f"📧 All {notifications_sent} enrolled student(s) have been notified about the new material!"
                    )
                elif notifications_sent > 0:
                    messages.warning(request, 
                        f"Material added! Notified {notifications_sent}/{len(enrolled_students)} students. "
                        f"Some notifications failed."
                    )
                else:
                    messages.info(request, 
                        f"Material added but email notifications failed. "
                        f"Students will see it when they log in."
                    )
            
            # Log failures for debugging
            if notification_failures:
                for failure in notification_failures:
                    print(f"Material notification failure: {failure}")
            
            # Redirect back to course management if we came from there
            if course_id:
                return redirect('teacher_course_management', slug=material.course.slug)
            else:
                return redirect('material_list')
    else:
        form = CourseMaterialForm(initial=initial_data)
    
    # Filter course choices for teachers based on which courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    context = {
        'form': form,
        'title': 'Add Learning Material',
        'course_id': course_id
    }
    
    return render(request, 'courses/material_form.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_update(request, material_id):
    """View for updating an existing course material"""
    material = get_object_or_404(CourseMaterial, id=material_id)
    
    # UPDATED: For teachers, check if they have access to this course
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if material.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this material.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = CourseMaterialForm(request.POST, request.FILES, instance=material)
        if form.is_valid():
            form.save()
            messages.success(request, "Learning material updated successfully!")
            return redirect('material_list', course_id=material.course.id)
    else:
        form = CourseMaterialForm(instance=material)
    
    # UPDATED: Filter course choices for teachers based on which courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    context = {
        'form': form,
        'material': material,
        'title': 'Update Learning Material'
    }
    
    return render(request, 'courses/material_form.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_delete(request, material_id):
    """View for deleting a course material"""
    material = get_object_or_404(CourseMaterial, id=material_id)
    course = material.course
    
    # UPDATED: For teachers, check if they have access to this course
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if course not in teacher_courses:
            messages.error(request, "You don't have permission to delete this material.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        material.delete()
        messages.success(request, "Learning material deleted successfully!")
        
        # Redirect to course management if we have a slug
        if 'course_slug' in request.POST:
            return redirect('teacher_course_management', slug=request.POST['course_slug'])
        else:
            return redirect('material_list', course_id=course.id)
    
    context = {
        'material': material,
        'course': course
    }
    
    return render(request, 'courses/material_confirm_delete.html', context)
