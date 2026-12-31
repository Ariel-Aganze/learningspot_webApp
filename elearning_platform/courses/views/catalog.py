"""courses.views: catalog views."""
import logging

from ._common import (  # noqa: F401
    Course,
    PaymentProof,
    PaymentProofForm,
    PaymentSettings,
    check_organization_student_access,
    ensure_organization_course_approval,
    get_object_or_404,
    login_required,
    messages,
    redirect,
    render,
    settings,
)

def course_list(request):
    courses = Course.objects.filter(is_active=True, is_organization_program=False)
    has_org_programs = Course.objects.filter(is_active=True, is_organization_program=True).exists()
    return render(request, 'courses/course_list.html', {
        'courses': courses, 'has_org_programs': has_org_programs,
    })

def course_detail(request, slug):
    """
    Public course detail view - handles organization students automatically
    """
    course = get_object_or_404(Course, slug=slug, is_active=True)
    levels = course.levels.all()
    
    # Check if user is admin - admins can see inactive courses
    if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
        # Admin can see any course
        course = get_object_or_404(Course, slug=slug)
        if not course.is_active:
            messages.warning(request, 'This course is currently inactive and not visible to students.')
    
    # NEW: Check if user is an organization student with access to this course
    can_access_directly = False
    if request.user.is_authenticated and hasattr(request.user, 'student_profile'):
        if check_organization_student_access(request.user, course):
            can_access_directly = True
            # Ensure the student has proper course approval
            ensure_organization_course_approval(request.user, course)
    
    context = {
        'course': course,
        'levels': levels,
        'can_access_directly': can_access_directly,  # NEW: Pass this to template
    }

    if course.is_self_paced:
        from ..selfpaced import can_access_content, course_lessons, progress_for, total_minutes
        lessons = course_lessons(course)
        outline = []
        for lesson in lessons:
            if not outline or outline[-1]['module'].id != lesson.module_id:
                outline.append({'module': lesson.module, 'lessons': []})
            outline[-1]['lessons'].append(lesson)
        from ..selfpaced import current_access, has_deadline
        access = current_access(request.user, course)
        context.update({
            'access': access,
            'has_deadline': has_deadline(course),
            'outline': outline,
            'lesson_count': len(lessons),
            'total_minutes': total_minutes(lessons),
            'has_content_access': can_access_content(request.user, course),
            'progress': progress_for(request.user, course, lessons),
        })
    
    # Presentation: a photo for the course and a few other courses to explore.
    context['related_courses'] = list(
        Course.objects.filter(is_active=True, is_organization_program=course.is_organization_program)
        .exclude(id=course.id).order_by('-created_at')[:3])
    if course.has_levels:
        prices = [level.price for level in levels if level.price]
        context['min_level_price'] = min(prices) if prices else None
    return render(request, 'courses/course_detail.html', context)

@login_required
def course_enroll(request, course_id):
    """
    Handle course enrollment with placement test payment
    UPDATED: Skip enrollment for organization students
    """
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # NEW: Check if user is organization student with access to this course
    if check_organization_student_access(request.user, course):
        # Organization student - ensure approval exists and redirect to course
        ensure_organization_course_approval(request.user, course)
        messages.success(request, f'You have been granted access to {course.title} through your organization.')
        return redirect('student_course_dashboard', slug=course.slug)
    
    # Organization programs are enrolled by organizations, not individuals.
    if course.is_organization_program:
        messages.info(request, "This program is for organizations. Ask your organization to enroll you, or send a request below.")
        return redirect('organization_program_enroll', course_id=course.id)
    
    # Courses without a registration fee: one-click enrollment.
    if not course.charge_registration_fee:
        if request.method != 'POST':
            return redirect('course_detail', slug=course.slug)
        from ..enrollment import next_step, register_without_fee
        already_enrolled = PaymentProof.objects.filter(
            user=request.user, course=course, status='approved'
        ).exists()
        register_without_fee(request.user, course)
        if not already_enrolled:
            try:
                from notifications.admin_notifications import course_enrollment_notification
                course_enrollment_notification(request.user, course)
            except Exception:
                logging.getLogger(__name__).exception("Failed to send enrollment notification")
        url_name, kwargs, message = next_step(request.user, course)
        messages.success(request, message)
        return redirect(url_name, **kwargs)
    
    # Check if user has already submitted payment proof for this course
    existing_payment = PaymentProof.objects.filter(
        user=request.user, 
        course=course
    ).order_by('-submitted_at').first()
    
    # Self-paced course whose time to finish ran out: the student pays again.
    from ..selfpaced import deadline_expired
    if course.is_self_paced and deadline_expired(request.user, course):
        if existing_payment and existing_payment.status == 'pending':
            messages.info(request, 'Your renewal payment is pending approval. Please wait for admin confirmation.')
            return redirect('course_detail', slug=course.slug)
        existing_payment = None
        if request.method != 'POST':
            messages.info(request, f'Renew your access: pay again to get {course.access_days} more days to finish the course. Your progress is kept.')
    
    if existing_payment:
        if existing_payment.status == 'pending':
            messages.info(request, 'Your payment is pending approval. Please wait for admin confirmation.')
        elif existing_payment.status == 'approved':
            messages.info(request, 'You are already enrolled in this course.')
            return redirect('student_course_dashboard', slug=course.slug)
        elif existing_payment.status == 'rejected':
            messages.warning(request, 'Your previous payment was rejected. Please submit a new payment proof.')
            # Allow resubmission if rejected
            if request.method != 'POST':
                existing_payment = None  # Allow form to be shown again
        
        if existing_payment and existing_payment.status != 'rejected':
            return redirect('course_detail', slug=course.slug)
    
    # Get payment settings
    try:
        payment_settings = PaymentSettings.get_settings()
    except:
        payment_settings = None
    
    # Online payments: the student pays on Pesapal/Flutterwave; no screenshot needed.
    from payments.gateway import is_configured as online_payments_on
    if online_payments_on():
        from payments.services import course_payment_purpose
        return render(request, 'courses/course_payment.html', {
            'course': course,
            'online': True,
            'renewal': course_payment_purpose(request.user, course) == 'renewal',
        })

    if request.method == 'POST':
        form = PaymentProofForm(request.POST, request.FILES)
        if form.is_valid():
            payment_proof = form.save(commit=False)
            payment_proof.user = request.user
            payment_proof.course = course
            payment_proof.save()
            
            # Notify admins of the new enrollment (one email, linking to the
            # pending-payments tab). Never block the student on email errors.
            try:
                from notifications.admin_notifications import payment_approval_notification
                payment_approval_notification(payment_proof)
            except Exception:
                logging.getLogger(__name__).exception("Failed to send enrollment notification")
            
            messages.success(request, 'Your payment proof has been submitted successfully. Please wait for admin approval.')
            return redirect('student_dashboard')
    else:
        form = PaymentProofForm()
        
        # Try to send placement test payment notification
        try:
            from notifications.student_notifications import placement_test_payment_notification
            if hasattr(settings, 'SITE_URL'):
                placement_test_payment_notification(request.user, course)
        except Exception as e:
            # Log the error but continue
            print(f"Failed to send placement test payment notification: {e}")
            # Show info message about payment requirement
            if course.placement_test_price:
                messages.info(request, f'Please make a payment of ${course.placement_test_price} for the placement test.')
    
    return render(request, 'courses/course_payment.html', {
        'course': course,
        'form': form,
        'payment_settings': payment_settings
    })


@login_required
def course_payment(request, course_id):
    """
    Course payment view - UPDATED to redirect organization students
    """
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # NEW: Check if user is organization student with access to this course
    if check_organization_student_access(request.user, course):
        # Organization student - ensure approval exists and redirect to course
        ensure_organization_course_approval(request.user, course)
        messages.success(request, f'You have been granted access to {course.title} through your organization.')
        return redirect('student_course_dashboard', slug=course.slug)
    
    # Get payment settings
    payment_settings = PaymentSettings.get_settings()
    
    if request.method == 'POST':
        form = PaymentProofForm(request.POST, request.FILES)
        if form.is_valid():
            payment_proof = form.save(commit=False)
            payment_proof.user = request.user
            payment_proof.course = course
            payment_proof.save()
            messages.success(request, 'Payment proof uploaded successfully. Awaiting admin approval.')
            return redirect('payment_pending', course_id=course.id)
    else:
        form = PaymentProofForm()
    
    return render(request, 'courses/course_payment.html', {
        'course': course,
        'form': form,
        'payment_settings': payment_settings
    })

@login_required
def payment_pending(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    return render(request, 'courses/payment_pending.html', {'course': course})

def course_detail_by_id(request, course_id):
    course = get_object_or_404(Course, id=course_id, is_active=True)
    levels = course.levels.all()
    return render(request, 'courses/course_detail.html', {
        'course': course,
        'levels': levels
    })
