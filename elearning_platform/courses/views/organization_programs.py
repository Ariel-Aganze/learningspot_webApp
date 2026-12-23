"""courses.views: public pages for organization programs."""
import logging

from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages

from ..forms import OrganizationEnrollmentRequestForm
from ..models import Course

logger = logging.getLogger("courses.views")


def organization_programs(request):
    """Public list of programs organizations can enroll their employees in."""
    programs = Course.objects.filter(is_active=True, is_organization_program=True).order_by('title')
    return render(request, 'courses/organization_programs.html', {'programs': programs})


def organization_program_enroll(request, course_id):
    """Public form: an organization requests training for N employees."""
    course = get_object_or_404(Course, id=course_id, is_active=True, is_organization_program=True)
    if request.method == 'POST':
        form = OrganizationEnrollmentRequestForm(request.POST)
        if form.is_valid():
            enrollment = form.save(commit=False)
            enrollment.course = course
            enrollment.price_per_employee = course.price_per_employee or 0
            enrollment.save()
            try:
                from notifications.admin_notifications import organization_enrollment_request_notification
                organization_enrollment_request_notification(enrollment)
            except Exception:
                logger.exception("Failed to send organization enrollment notification")
            return render(request, 'courses/organization_program_enroll.html', {
                'course': course, 'enrollment': enrollment, 'submitted': True,
            })
    else:
        initial = {}
        if request.user.is_authenticated:
            initial = {
                'contact_person': request.user.get_full_name(),
                'contact_email': request.user.email,
            }
        form = OrganizationEnrollmentRequestForm(initial=initial)
    return render(request, 'courses/organization_program_enroll.html', {
        'course': course, 'form': form,
    })
