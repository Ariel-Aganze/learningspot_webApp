import tempfile
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Sum, Count, Q
from django.core.paginator import Paginator
from django.utils import timezone
from datetime import timedelta
import calendar
import json
from django.http import HttpResponse, Http404
from django.conf import settings
from django.template.loader import get_template
from xhtml2pdf import pisa
import os
from PIL import Image as PILImage
import qrcode

from .models import (
    MonthlySubscription, 
    MonthlyPayment, 
    PaymentReminder,
    SubscriptionSettings
)
from .forms import MonthlyPaymentForm
from .forms import SubscriptionSettingsForm
from .utils import create_monthly_payment, get_subscription_statistics, check_overdue_subscriptions
from courses.models import PaymentSettings
from .models import CourseSubscriptionSettings, get_effective_subscription_settings
from .forms import CourseSubscriptionSettingsForm, GlobalSubscriptionSettingsForm
from courses.models import Course

from django.http import HttpResponse, Http404
from django.conf import settings
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.contrib import messages
from django.db.models import Sum
from django.core.paginator import Paginator
from django.shortcuts import render

from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, mm
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT, TA_JUSTIFY
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
import io
import os
from datetime import datetime
import calendar
from subscriptions.models import get_effective_subscription_settings



def is_admin(user):
    """Check if user is admin"""
    return user.is_staff or user.is_superuser or user.user_type == 'admin'

# ===== STUDENT VIEWS =====

@login_required
def subscription_dashboard(request):
    """Student subscription dashboard"""
    if request.user.user_type != 'student':
        messages.error(request, "Access denied. Students only.")
        return redirect('home')
    
    # Get all subscriptions for this student
    subscriptions = MonthlySubscription.objects.filter(
        student=request.user
    ).select_related('course', 'organization').order_by('-created_at')
    
    # Get recent payment history (last 6 months)
    six_months_ago = timezone.now().date() - timedelta(days=180)
    recent_payments = MonthlyPayment.objects.filter(
        subscription__student=request.user,
        payment_month__gte=six_months_ago
    ).select_related('subscription__course').order_by('-payment_month')
    
    # Calculate statistics for paying subscriptions only
    paying_subscriptions = subscriptions.filter(is_organization_student=False)
    active_subscriptions = subscriptions.filter(status__in=['active', 'grace_period'])
    total_monthly = paying_subscriptions.filter(
        status__in=['active', 'grace_period']
    ).aggregate(total=Sum('monthly_price'))['total'] or 0
    
    # Get overdue payments (only for paying students)
    overdue_payments = MonthlyPayment.objects.filter(
        subscription__student=request.user,
        subscription__is_organization_student=False,
        status='pending',
        due_date__lt=timezone.now().date()
    ).select_related('subscription__course')
    
    overdue_amount = overdue_payments.aggregate(
        total=Sum('amount_due')
    )['total'] or 0
    
    # Get upcoming payments (next 30 days) - only for paying students
    thirty_days_from_now = timezone.now().date() + timedelta(days=30)
    upcoming_subscriptions = paying_subscriptions.filter(
        next_billing_date__lte=thirty_days_from_now,
        status__in=['active', 'pending_payment', 'grace_period']
    )
    
    context = {
        'subscriptions': subscriptions,
        'active_subscriptions': active_subscriptions,
        'paying_subscriptions': paying_subscriptions,
        'recent_payments': recent_payments[:10],
        'total_monthly': total_monthly,
        'overdue_payments': overdue_payments,
        'overdue_count': overdue_payments.count(),
        'overdue_amount': overdue_amount,
        'upcoming_subscriptions': upcoming_subscriptions,
        'today': timezone.now().date(),
    }
    
    return render(request, 'subscriptions/student_dashboard.html', context)

@login_required
def subscription_detail(request, subscription_id):
    """Detailed view of a specific subscription"""
    subscription = get_object_or_404(
        MonthlySubscription,
        id=subscription_id,
        student=request.user
    )
    
    # Get all payments for this subscription (only if not organization student)
    payments = []
    if not subscription.is_organization_student:
        payments = subscription.payments.all().order_by('-payment_month')
    
    # Paginate payments
    paginator = Paginator(payments, 12) if payments else None
    page = request.GET.get('page')
    payments_page = paginator.get_page(page) if paginator else None
    
    # Get recent reminders
    recent_reminders = subscription.reminders.all()[:5]
    
    context = {
        'subscription': subscription,
        'payments': payments_page,
        'recent_reminders': recent_reminders,
        'can_make_payment': (subscription.requires_payment() and 
                           subscription.status in ['pending_payment', 'grace_period', 'active']),
    }
    
    return render(request, 'subscriptions/subscription_detail.html', context)


@login_required
def make_payment(request, subscription_id):
    """Handle monthly payment submission"""
    subscription = get_object_or_404(
        MonthlySubscription,
        id=subscription_id,
        student=request.user
    )
    
    # Check if this is an organization student
    if subscription.is_organization_student:
        messages.info(request, 'Organization students do not need to make payments.')
        return redirect('subscriptions:detail', subscription_id=subscription.id)
    
    # Check if subscription allows payments
    if subscription.status not in ['pending_payment', 'grace_period', 'active']:
        messages.error(request, 'Cannot make payment for this subscription.')
        return redirect('subscriptions:detail', subscription_id=subscription.id)
    
    # Get or create current month's payment
    current_month = timezone.now().date().replace(day=1)
    payment = create_monthly_payment(subscription, current_month)
    
    if not payment:
        messages.error(request, 'Unable to create payment record.')
        return redirect('subscriptions:detail', subscription_id=subscription.id)
    
    # Check if payment already submitted for this month
    if payment.status != 'pending' or payment.payment_proof:
        messages.info(request, 'Payment for this month has already been submitted.')
        return redirect('subscriptions:detail', subscription_id=subscription.id)
    
    from payments.gateway import is_configured as online_payments_on
    online = online_payments_on()

    if request.method == 'POST' and not online:
        form = MonthlyPaymentForm(request.POST, request.FILES, instance=payment)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.amount_paid = subscription.monthly_price  # Set amount paid
            payment.save()
            
            messages.success(request, 
                'Payment proof uploaded successfully! '
                'Your payment will be verified within 24 hours.'
            )
            return redirect('subscriptions:detail', subscription_id=subscription.id)
    else:
        form = MonthlyPaymentForm(instance=payment)
    
    # Use effective settings for this course
    payment_settings = get_effective_subscription_settings(subscription.course)
    
    context = {
        'subscription': subscription,
        'payment': payment,
        'form': form,
        'payment_settings': payment_settings,  # Now includes course-specific or global MTN settings
        'current_month_name': calendar.month_name[current_month.month],
        'current_year': current_month.year,
        'online': online,
    }
    
    return render(request, 'subscriptions/make_payment.html', context)


@login_required
def payment_history(request):
    """Student's complete payment history"""
    if request.user.user_type != 'student':
        messages.error(request, "Access denied.")
        return redirect('home')
    
    # Get all payments for this student
    payments = MonthlyPayment.objects.filter(
        subscription__student=request.user
    ).select_related('subscription__course').order_by('-payment_month')
    
    # Paginate payments
    paginator = Paginator(payments, 20)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Calculate statistics
    total_paid = payments.filter(status='verified').aggregate(
        total=Sum('amount_paid')
    )['total'] or 0
    
    pending_amount = payments.filter(status='pending').aggregate(
        total=Sum('amount_due')
    )['total'] or 0
    
    context = {
        'payments': payments_page,
        'total_paid': total_paid,
        'pending_amount': pending_amount,
        'total_payments': payments.count(),
        'verified_payments': payments.filter(status='verified').count(),
    }
    
    return render(request, 'subscriptions/payment_history.html', context)

# ===== ADMIN VIEWS =====

@login_required
@user_passes_test(is_admin)
def admin_dashboard(request):
    """Admin subscription dashboard"""
    
    # Get statistics
    stats = get_subscription_statistics()
    
    # Get recent activity
    recent_payments = MonthlyPayment.objects.filter(
        submitted_at__gte=timezone.now() - timedelta(days=7)
    ).select_related('subscription__student', 'subscription__course').order_by('-submitted_at')[:10]
    
    recent_subscriptions = MonthlySubscription.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=7)
    ).select_related('student', 'course').order_by('-created_at')[:10]
    
    # Current month name
    current_month = timezone.now().date()
    current_month_name = calendar.month_name[current_month.month]
    
    context = {
        'total_subscriptions': stats['total_subscriptions'],
        'active_subscriptions': stats['active_subscriptions'],
        'organization_subscriptions': stats['organization_subscriptions'],
        'paying_subscriptions': stats['paying_subscriptions'],
        'monthly_revenue': stats['monthly_revenue'],
        'pending_payments': stats['pending_payments'],
        'overdue_subscriptions': stats['overdue_subscriptions'],
        'recent_payments': recent_payments,
        'recent_subscriptions': recent_subscriptions,
        'current_month_name': current_month_name,
    }
    
    return render(request, 'subscriptions/admin_dashboard.html', context)

@login_required
@user_passes_test(is_admin)
def payment_verification_queue(request):
    """Admin queue for verifying payments"""
    
    # Get pending payments (only from paying students)
    pending_payments = MonthlyPayment.objects.filter(
        status='pending',
        subscription__is_organization_student=False
    ).select_related('subscription__student', 'subscription__course').order_by('submitted_at')
    
    # Apply filters
    course_filter = request.GET.get('course')
    if course_filter:
        pending_payments = pending_payments.filter(subscription__course_id=course_filter)
    
    search = request.GET.get('search')
    if search:
        pending_payments = pending_payments.filter(
            Q(subscription__student__username__icontains=search) |
            Q(subscription__student__email__icontains=search) |
            Q(payment_reference__icontains=search)
        )
    
    # Paginate
    paginator = Paginator(pending_payments, 20)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Get filter options
    available_courses = MonthlyPayment.objects.filter(
        status='pending'
    ).values('subscription__course__id', 'subscription__course__title').distinct()
    
    context = {
        'payments': payments_page,
        'course_filter': course_filter,
        'search': search,
        'available_courses': available_courses,
    }
    
    return render(request, 'subscriptions/verification_queue.html', context)

@login_required
@user_passes_test(is_admin)
def verify_payment(request, payment_id):
    """Verify a specific payment"""
    payment = get_object_or_404(MonthlyPayment, id=payment_id)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        notes = request.POST.get('notes', '')
        
        if action == 'verify':
            payment.verify_payment(request.user, notes)
            messages.success(request, f'Payment verified for {payment.subscription.student.get_full_name()}')
        
        elif action == 'reject':
            reason = request.POST.get('rejection_reason', 'Payment rejected by admin')
            payment.reject_payment(request.user, reason)
            messages.warning(request, f'Payment rejected for {payment.subscription.student.get_full_name()}')
        
        return redirect('subscriptions:verification_queue')
    
    context = {
        'payment': payment,
    }
    
    return render(request, 'subscriptions/verify_payment.html', context)

@login_required
@user_passes_test(is_admin)
def subscription_management(request):
    """Manage all subscriptions"""
    
    subscriptions = MonthlySubscription.objects.all().select_related(
        'student', 'course', 'organization'
    ).order_by('-created_at')
    
    # Apply filters
    status_filter = request.GET.get('status')
    if status_filter:
        subscriptions = subscriptions.filter(status=status_filter)
    
    course_filter = request.GET.get('course')
    if course_filter:
        subscriptions = subscriptions.filter(course_id=course_filter)
    
    level_filter = request.GET.get('level')
    if level_filter:
        subscriptions = subscriptions.filter(proficiency_level=level_filter)
    
    student_type = request.GET.get('student_type')
    if student_type == 'organization':
        subscriptions = subscriptions.filter(is_organization_student=True)
    elif student_type == 'paying':
        subscriptions = subscriptions.filter(is_organization_student=False)
    
    search = request.GET.get('search')
    if search:
        subscriptions = subscriptions.filter(
            Q(student__username__icontains=search) |
            Q(student__email__icontains=search) |
            Q(student__first_name__icontains=search) |
            Q(student__last_name__icontains=search)
        )
    
    # Paginate
    paginator = Paginator(subscriptions, 25)
    page = request.GET.get('page')
    subscriptions_page = paginator.get_page(page)
    
    # Get filter options
    available_courses = MonthlySubscription.objects.values(
        'course__id', 'course__title'
    ).distinct()
    
    context = {
        'subscriptions': subscriptions_page,
        'status_filter': status_filter,
        'course_filter': course_filter,
        'level_filter': level_filter,
        'student_type': student_type,
        'search': search,
        'available_courses': available_courses,
        'status_choices': MonthlySubscription.SUBSCRIPTION_STATUS,
        'level_choices': MonthlySubscription.LEVEL_CHOICES,
    }
    
    return render(request, 'subscriptions/subscription_management.html', context)

@login_required
@user_passes_test(is_admin)
def subscription_settings(request):
    """Redirect to new course settings system"""
    return redirect('subscriptions:course_settings_list')

# ===== AJAX VIEWS =====

@login_required
@user_passes_test(is_admin)
def check_overdue_ajax(request):
    """AJAX endpoint to check overdue subscriptions"""
    try:
        updated_count = check_overdue_subscriptions()
        return JsonResponse({
            'status': 'success',
            'updated_count': updated_count,
            'message': f'Updated {updated_count} subscription statuses'
        })
    except Exception as e:
        return JsonResponse({
            'status': 'error',
            'message': str(e)
        }, status=500)
    

@login_required
@user_passes_test(is_admin)
def bulk_subscription_action(request):
    """Handle bulk actions on subscriptions"""
    if request.method == 'POST':
        action = request.POST.get('action')
        subscription_ids = request.POST.getlist('subscription_ids')
        custom_days = request.POST.get('custom_days')  # For custom extend/deduct
        
        if not action or not subscription_ids:
            messages.error(request, 'No action selected or no subscriptions selected.')
            return redirect('subscriptions:subscription_management')
        
        # Get selected subscriptions
        subscriptions = MonthlySubscription.objects.filter(
            id__in=subscription_ids
        ).select_related('student', 'course')
        
        if not subscriptions.exists():
            messages.error(request, 'No valid subscriptions found.')
            return redirect('subscriptions:subscription_management')
        
        success_count = 0
        error_count = 0
        
        try:
            # Process bulk actions
            if action == 'extend_30':
                # Extend billing date by 30 days
                for subscription in subscriptions:
                    try:
                        subscription.next_billing_date = subscription.next_billing_date + timedelta(days=30)
                        subscription.save()
                        success_count += 1
                    except Exception as e:
                        error_count += 1
                        print(f"Error extending subscription {subscription.id}: {e}")
                
                messages.success(request, f'Extended {success_count} subscription(s) by 30 days.')
                
            elif action == 'extend_60':
                # Extend billing date by 60 days
                for subscription in subscriptions:
                    try:
                        subscription.next_billing_date = subscription.next_billing_date + timedelta(days=60)
                        subscription.save()
                        success_count += 1
                    except Exception as e:
                        error_count += 1
                        print(f"Error extending subscription {subscription.id}: {e}")
                
                messages.success(request, f'Extended {success_count} subscription(s) by 60 days.')
                
            elif action == 'extend_custom':
                # Extend billing date by custom number of days
                if not custom_days:
                    messages.error(request, 'Please specify the number of days to extend.')
                    return redirect('subscriptions:subscription_management')
                
                try:
                    days_to_extend = int(custom_days)
                    if days_to_extend <= 0:
                        messages.error(request, 'Number of days must be greater than 0.')
                        return redirect('subscriptions:subscription_management')
                        
                    for subscription in subscriptions:
                        try:
                            subscription.next_billing_date = subscription.next_billing_date + timedelta(days=days_to_extend)
                            subscription.save()
                            success_count += 1
                        except Exception as e:
                            error_count += 1
                            print(f"Error extending subscription {subscription.id}: {e}")
                    
                    messages.success(request, f'Extended {success_count} subscription(s) by {days_to_extend} days.')
                    
                except ValueError:
                    messages.error(request, 'Please enter a valid number of days.')
                    return redirect('subscriptions:subscription_management')
                    
            elif action == 'deduct_30':
                # Deduct 30 days from billing date
                for subscription in subscriptions:
                    try:
                        new_date = subscription.next_billing_date - timedelta(days=30)
                        # Don't allow deducting to a past date before today
                        if new_date < timezone.now().date():
                            new_date = timezone.now().date()
                        subscription.next_billing_date = new_date
                        subscription.save()
                        success_count += 1
                    except Exception as e:
                        error_count += 1
                        print(f"Error deducting from subscription {subscription.id}: {e}")
                
                messages.success(request, f'Deducted 30 days from {success_count} subscription(s).')
                
            elif action == 'deduct_60':
                # Deduct 60 days from billing date
                for subscription in subscriptions:
                    try:
                        new_date = subscription.next_billing_date - timedelta(days=60)
                        # Don't allow deducting to a past date before today
                        if new_date < timezone.now().date():
                            new_date = timezone.now().date()
                        subscription.next_billing_date = new_date
                        subscription.save()
                        success_count += 1
                    except Exception as e:
                        error_count += 1
                        print(f"Error deducting from subscription {subscription.id}: {e}")
                
                messages.success(request, f'Deducted 60 days from {success_count} subscription(s).')
                
            elif action == 'deduct_custom':
                # Deduct custom number of days from billing date
                if not custom_days:
                    messages.error(request, 'Please specify the number of days to deduct.')
                    return redirect('subscriptions:subscription_management')
                
                try:
                    days_to_deduct = int(custom_days)
                    if days_to_deduct <= 0:
                        messages.error(request, 'Number of days must be greater than 0.')
                        return redirect('subscriptions:subscription_management')
                        
                    for subscription in subscriptions:
                        try:
                            new_date = subscription.next_billing_date - timedelta(days=days_to_deduct)
                            # Don't allow deducting to a past date before today
                            if new_date < timezone.now().date():
                                new_date = timezone.now().date()
                            subscription.next_billing_date = new_date
                            subscription.save()
                            success_count += 1
                        except Exception as e:
                            error_count += 1
                            print(f"Error deducting from subscription {subscription.id}: {e}")
                    
                    messages.success(request, f'Deducted {days_to_deduct} days from {success_count} subscription(s).')
                    
                except ValueError:
                    messages.error(request, 'Please enter a valid number of days.')
                    return redirect('subscriptions:subscription_management')
                    
            elif action == 'send_reminders':
                # Send payment reminders
                from .notifications import send_payment_reminder
                
                for subscription in subscriptions:
                    try:
                        # Only send reminders to paying students who need reminders
                        if (not subscription.is_organization_student and 
                            subscription.status in ['pending_payment', 'grace_period']):
                            
                            # Determine reminder type based on current status
                            if subscription.next_billing_date <= timezone.now().date():
                                reminder_type = 'due_today'
                            else:
                                reminder_type = 'upcoming'
                            
                            if send_payment_reminder(subscription, reminder_type):
                                success_count += 1
                            else:
                                error_count += 1
                        else:
                            # Skip organization students or those who don't need reminders
                            continue
                    except Exception as e:
                        error_count += 1
                        print(f"Error sending reminder for subscription {subscription.id}: {e}")
                
                if success_count > 0:
                    messages.success(request, f'Sent payment reminders to {success_count} student(s).')
                if error_count > 0:
                    messages.warning(request, f'Failed to send {error_count} reminder(s).')
                    
            elif action == 'suspend':
                # Suspend subscriptions
                for subscription in subscriptions:
                    try:
                        if subscription.status not in ['cancelled', 'suspended']:
                            subscription.status = 'suspended'
                            subscription.suspension_date = timezone.now().date()
                            subscription.save()
                            success_count += 1
                        else:
                            # Already suspended or cancelled
                            continue
                    except Exception as e:
                        error_count += 1
                        print(f"Error suspending subscription {subscription.id}: {e}")
                
                messages.success(request, f'Suspended {success_count} subscription(s).')
                
            elif action == 'unsuspend':
                # Unsuspend (reactivate) subscriptions
                for subscription in subscriptions:
                    try:
                        if subscription.status == 'suspended':
                            # Determine new status based on payment situation
                            if subscription.next_billing_date <= timezone.now().date():
                                subscription.status = 'pending_payment'
                            else:
                                subscription.status = 'active'
                            
                            subscription.suspension_date = None
                            subscription.save()
                            success_count += 1
                        else:
                            # Not suspended, skip
                            continue
                    except Exception as e:
                        error_count += 1
                        print(f"Error unsuspending subscription {subscription.id}: {e}")
                
                messages.success(request, f'Reactivated {success_count} subscription(s).')
                
            elif action == 'reactivate':
                # Reactivate any non-active subscription (alias for unsuspend but broader)
                for subscription in subscriptions:
                    try:
                        if subscription.status in ['suspended', 'cancelled']:
                            # Determine new status based on payment situation
                            if subscription.next_billing_date <= timezone.now().date():
                                subscription.status = 'pending_payment'
                            else:
                                subscription.status = 'active'
                            
                            subscription.suspension_date = None
                            subscription.save()
                            success_count += 1
                        else:
                            # Already active, skip
                            continue
                    except Exception as e:
                        error_count += 1
                        print(f"Error reactivating subscription {subscription.id}: {e}")
                
                messages.success(request, f'Reactivated {success_count} subscription(s).')
                
            else:
                messages.error(request, 'Invalid action selected.')
                
        except Exception as e:
            messages.error(request, f'An error occurred: {str(e)}')
        
        if error_count > 0:
            messages.warning(request, f'{error_count} action(s) failed. Check logs for details.')
    
    return redirect('subscriptions:subscription_management')

@login_required
@user_passes_test(is_admin)
def admin_subscription_detail(request, subscription_id):
    """Admin view for subscription details"""
    subscription = get_object_or_404(MonthlySubscription, id=subscription_id)
    
    # Get all payments for this subscription
    payments = subscription.payments.all().order_by('-payment_month')
    
    # Paginate payments
    paginator = Paginator(payments, 12)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Get recent reminders
    recent_reminders = subscription.reminders.all().order_by('-sent_at')[:10]
    
    # Calculate statistics
    total_paid = payments.filter(status='verified').aggregate(
        total=Sum('amount_paid')
    )['total'] or 0
    
    pending_payments = payments.filter(status='pending').count()
    overdue_payments = payments.filter(
        status='pending', 
        due_date__lt=timezone.now().date()
    ).count()
    
    context = {
        'subscription': subscription,
        'payments': payments_page,
        'recent_reminders': recent_reminders,
        'total_paid': total_paid,
        'pending_payments': pending_payments,
        'overdue_payments': overdue_payments,
        'is_admin_view': True,  # Flag to customize template behavior
    }
    
    return render(request, 'subscriptions/admin_subscription_detail.html', context)

# Add these new views to your subscriptions/views.py file


@login_required
@user_passes_test(is_admin)
def course_settings_list(request):
    """List all courses with their subscription settings"""
    courses = Course.objects.all().order_by('title')
    
    # Get settings for each course
    course_settings = []
    for course in courses:
        settings = get_effective_subscription_settings(course)
        course_settings.append({
            'course': course,
            'settings': settings,
            'has_custom_settings': hasattr(course, 'subscription_settings'),
            'subscribers_count': settings.get_current_subscribers_count(),
            'is_available': settings.is_subscription_available(),
        })
    
    context = {
        'course_settings': course_settings,
        'global_settings': SubscriptionSettings.get_settings(),
    }
    
    return render(request, 'subscriptions/course_settings_list.html', context)


@login_required
@user_passes_test(is_admin)
def course_settings_detail(request, course_id):
    """Manage subscription settings for a specific course"""
    course = get_object_or_404(Course, id=course_id)
    
    # Get or create course-specific settings
    try:
        course_settings = course.subscription_settings
    except CourseSubscriptionSettings.DoesNotExist:
        course_settings = CourseSubscriptionSettings.get_or_create_for_course(course)
    
    if request.method == 'POST':
        form = CourseSubscriptionSettingsForm(request.POST, instance=course_settings)
        if form.is_valid():
            form.save()
            messages.success(request, f'Settings for {course.title} updated successfully!')
            return redirect('subscriptions:course_settings_detail', course_id=course.id)
    else:
        form = CourseSubscriptionSettingsForm(instance=course_settings)
    
    # Get statistics
    subscribers = course.subscriptions.all().order_by('-created_at')
    active_subscribers = subscribers.filter(status__in=['active', 'pending_payment', 'grace_period'])
    recent_payments = MonthlyPayment.objects.filter(
        subscription__course=course
    ).order_by('-submitted_at')[:10]
    
    # Calculate revenue
    monthly_revenue = active_subscribers.aggregate(
        total=Sum('monthly_price')
    )['total'] or 0
    
    context = {
        'course': course,
        'form': form,
        'course_settings': course_settings,
        'subscribers': subscribers[:10],  # Show recent 10
        'active_subscribers_count': active_subscribers.count(),
        'total_subscribers_count': subscribers.count(),
        'monthly_revenue': monthly_revenue,
        'recent_payments': recent_payments,
        'is_subscription_available': course_settings.is_subscription_available(),
    }
    
    return render(request, 'subscriptions/course_settings_detail.html', context)


@login_required
@user_passes_test(is_admin)
def global_settings(request):
    """Manage global subscription settings (defaults)"""
    settings = SubscriptionSettings.get_settings()
    
    if request.method == 'POST':
        form = GlobalSubscriptionSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save()
            messages.success(request, 'Global subscription settings updated successfully!')
            return redirect('subscriptions:global_settings')
    else:
        form = GlobalSubscriptionSettingsForm(instance=settings)
    
    # Get statistics
    total_courses = Course.objects.count()
    courses_with_custom_settings = CourseSubscriptionSettings.objects.count()
    courses_using_defaults = total_courses - courses_with_custom_settings
    
    context = {
        'form': form,
        'settings': settings,
        'total_courses': total_courses,
        'courses_with_custom_settings': courses_with_custom_settings,
        'courses_using_defaults': courses_using_defaults,
    }
    
    return render(request, 'subscriptions/global_settings.html', context)


@login_required
@user_passes_test(is_admin)
def reset_course_settings(request, course_id):
    """Reset course to use global default settings"""
    if request.method == 'POST':
        course = get_object_or_404(Course, id=course_id)
        
        try:
            course.subscription_settings.delete()
            messages.success(request, f'{course.title} now uses global default settings.')
        except CourseSubscriptionSettings.DoesNotExist:
            messages.info(request, f'{course.title} already uses global default settings.')
        
        return redirect('subscriptions:course_settings_list')
    
    return redirect('subscriptions:course_settings_list')


@login_required
@user_passes_test(is_admin)
def copy_settings_to_course(request, source_course_id, target_course_id):
    """Copy settings from one course to another"""
    if request.method == 'POST':
        source_course = get_object_or_404(Course, id=source_course_id)
        target_course = get_object_or_404(Course, id=target_course_id)
        
        try:
            source_settings = source_course.subscription_settings
            
            # Create or update target course settings
            target_settings, created = CourseSubscriptionSettings.objects.get_or_create(
                course=target_course,
                defaults={
                    'beginner_price': source_settings.beginner_price,
                    'intermediate_price': source_settings.intermediate_price,
                    'advanced_price': source_settings.advanced_price,
                    'mtn_payment_number': source_settings.mtn_payment_number,
                    'mtn_merchant_code': source_settings.mtn_merchant_code,
                    'mtn_payment_instructions': source_settings.mtn_payment_instructions,
                    'default_grace_period_days': source_settings.default_grace_period_days,
                    'reminder_days_before': source_settings.reminder_days_before,
                    'first_overdue_reminder_days': source_settings.first_overdue_reminder_days,
                    'final_notice_days': source_settings.final_notice_days,
                    'auto_suspend_after_grace': source_settings.auto_suspend_after_grace,
                    'allow_partial_payments': source_settings.allow_partial_payments,
                    'is_subscription_enabled': source_settings.is_subscription_enabled,
                    'max_subscribers': source_settings.max_subscribers,
                    'subscription_start_date': source_settings.subscription_start_date,
                    'subscription_end_date': source_settings.subscription_end_date,
                }
            )
            
            if not created:
                # Update existing settings
                for field in ['beginner_price', 'intermediate_price', 'advanced_price',
                            'mtn_payment_number', 'mtn_merchant_code', 'mtn_payment_instructions',
                            'default_grace_period_days', 'reminder_days_before',
                            'first_overdue_reminder_days', 'final_notice_days',
                            'auto_suspend_after_grace', 'allow_partial_payments',
                            'is_subscription_enabled', 'max_subscribers',
                            'subscription_start_date', 'subscription_end_date']:
                    setattr(target_settings, field, getattr(source_settings, field))
                target_settings.save()
            
            action = "Created" if created else "Updated"
            messages.success(request, f'{action} settings for {target_course.title} copied from {source_course.title}.')
            
        except CourseSubscriptionSettings.DoesNotExist:
            messages.error(request, f'{source_course.title} does not have custom settings to copy.')
    
    return redirect('subscriptions:course_settings_list')


class WatermarkCanvas(canvas.Canvas):
    """Custom canvas class to add subtle watermark"""
    
    def __init__(self, *args, **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self.pages = []

    def showPage(self):
        self.pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        page_count = len(self.pages)
        for page_num, page in enumerate(self.pages, 1):
            self.__dict__.update(page)
            self.draw_watermark()
            self.draw_page_elements(page_num, page_count)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_watermark(self):
        """Draw subtle watermark"""
        self.saveState()
        self.setFillAlpha(0.05)
        self.translate(A4[0]/2, A4[1]/2)
        self.rotate(45)
        self.setFont("Helvetica-Bold", 80)
        self.setFillColor(colors.grey)
        self.drawCentredText(0, 0, "LEARNINGSPOT")
        self.restoreState()

    def draw_page_elements(self, page_num, page_count):
        """Draw minimal page elements"""
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.grey)
        self.drawRightString(A4[0] - 20*mm, 15*mm, f"Page {page_num}")
        self.restoreState()

def generate_qr_code(data, size=(60, 60)):
    """Generate QR code for receipt verification"""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=4,
        border=1,
    )
    qr.add_data(data)
    qr.make(fit=True)
    
    # Create QR code image
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    # Resize if needed
    qr_img = qr_img.resize(size, PILImage.Resampling.LANCZOS)
    
    # Save to temporary file for ReportLab
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
    qr_img.save(temp_file.name, format='PNG')
    temp_file.close()
    
    return temp_file.name
@login_required
def download_payment_receipt(request, payment_id):
    """Generate clean professional PDF receipt with QR code"""
    if request.user.user_type != 'student':
        messages.error(request, "Access denied.")
        return redirect('home')
    
    try:
        payment = MonthlyPayment.objects.select_related(
            'subscription__student',
            'subscription__course',
            'verified_by'
        ).get(
            id=payment_id,
            subscription__student=request.user,
            status='verified'
        )
    except MonthlyPayment.DoesNotExist:
        raise Http404("Payment receipt not found or not available.")
    
    # Create PDF buffer
    buffer = io.BytesIO()
    
    # Create document with custom canvas
    doc = SimpleDocTemplate(
        buffer, 
        pagesize=A4,
        topMargin=20*mm,
        bottomMargin=20*mm,
        leftMargin=20*mm,
        rightMargin=20*mm,
        canvasmaker=WatermarkCanvas
    )
    
    # Generate receipt data
    receipt_number = f"RCP-{payment.payment_month.strftime('%Y%m')}{payment.id:04d}"
    issue_date = timezone.now()
    
    # Generate QR code data for verification
    verification_url = f"{settings.SITE_URL}/subscriptions/verify-receipt/{receipt_number}/"
    qr_data = {
        'receipt_number': receipt_number,
        'student_id': payment.subscription.student.id,
        'amount': str(payment.amount_paid),
        'date': payment.verified_at.strftime('%Y-%m-%d'),
        'verification_url': verification_url
    }
    qr_string = f"Receipt: {receipt_number}\nStudent: {payment.subscription.student.get_full_name() or payment.subscription.student.username}\nAmount: RWF {payment.amount_paid:,.0f}\nDate: {payment.verified_at.strftime('%Y-%m-%d')}\nVerify: {verification_url}"
    
    # Generate QR code
    qr_image_path = generate_qr_code(qr_string, size=(80, 80))
    
    # Build content
    content = []
    styles = getSampleStyleSheet()
    
    try:
        # ===============================
        # HEADER SECTION
        # ===============================
        
        # Create header table with QR code
        header_data = [
            [
                Paragraph('<font size="28"><b>RECEIPT</b></font>', 
                         ParagraphStyle('HeaderLeft', parent=styles['Normal'], alignment=TA_LEFT, 
                                       fontName='Helvetica-Bold')),
                Paragraph('<font size="18"><b>LEARNINGSPOT</b></font>', 
                         ParagraphStyle('HeaderRight', parent=styles['Normal'], alignment=TA_RIGHT,
                                       fontName='Helvetica-Bold')),
                Image(qr_image_path, width=20*mm, height=20*mm)
            ],
            [
                Paragraph(f'Receipt Number: <b>{receipt_number}</b><br/>'
                         f'Date: <b>{issue_date.strftime("%B %d, %Y")}</b>', 
                         ParagraphStyle('HeaderLeft', parent=styles['Normal'], alignment=TA_LEFT,
                                       fontSize=10)),
                Paragraph('+250 784 602 752<br/>'
                         'Kigali, Rwanda', 
                         ParagraphStyle('HeaderRight', parent=styles['Normal'], alignment=TA_RIGHT,
                                       fontSize=10)),
                Paragraph('<font size="7">Scan to verify</font>', 
                         ParagraphStyle('QRText', parent=styles['Normal'], alignment=TA_CENTER,
                                       fontSize=7))
            ]
        ]
        
        header_table = Table(header_data, colWidths=[70*mm, 70*mm, 30*mm])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
            ('BOTTOMPADDING', (0, 1), (-1, 1), 20),
            ('ALIGN', (2, 0), (2, -1), 'CENTER'),
            ('VALIGN', (2, 0), (2, -1), 'MIDDLE'),
        ]))
        
        content.append(header_table)
        content.append(Spacer(1, 8*mm))
    
    except Exception as e:
        print(f"Error creating header section: {e}")
        messages.error(request, "An error occurred while generating the receipt.")
        return redirect('subscriptions:receipts_list')
    
    # ===============================
    # BILL TO SECTION
    # ===============================
    
    bill_to_style = ParagraphStyle('BillTo', parent=styles['Normal'], fontSize=16, 
                                  fontName='Helvetica-Bold', spaceAfter=5, spaceBefore=0)
    student_info_style = ParagraphStyle('StudentInfo', parent=styles['Normal'], fontSize=10, 
                                       spaceAfter=10, spaceBefore=0)
    
    content.append(Paragraph('BILL TO:', bill_to_style))
    content.append(Paragraph(
        f'{payment.subscription.student.get_full_name() or payment.subscription.student.username}<br/>'
        f'{payment.subscription.student.email}<br/>'
        f'Student ID: LS-{payment.subscription.student.id:04d}',
        student_info_style
    ))
    
    content.append(Spacer(1, 8*mm))
    
    # ===============================
    # PAYMENT DETAILS TABLE
    # ===============================
    
    # Table header
    table_data = [
        ['ITEM', 'DESCRIPTION', 'PERIOD', 'AMOUNT']
    ]
    
    # Payment row
    course_description = f'{payment.subscription.course.title}'
    level_description = f'({payment.subscription.proficiency_level.title()} Level)'
    
    table_data.append([
        '1.',
        f'{course_description}\n{level_description}',
        f'{payment.payment_month.strftime("%B %Y")}',
        f'RWF {payment.amount_paid:,.0f}'
    ])
    
    # Subtotal
    table_data.append([
        '', '', 'Sub Total:', f'RWF {payment.amount_paid:,.0f}'
    ])
    
    # Create table with optimized column widths
    payment_table = Table(table_data, colWidths=[12*mm, 70*mm, 30*mm, 30*mm])
    payment_table.setStyle(TableStyle([
        # Header row styling
        ('BACKGROUND', (0, 0), (-1, 0), colors.black),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        
        # Data rows
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('ALIGN', (0, 1), (0, -1), 'LEFT'),
        ('ALIGN', (1, 1), (1, -1), 'LEFT'),
        ('ALIGN', (2, 1), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        
        # Borders and padding
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        
        # Subtotal styling
        ('FONTNAME', (2, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (2, -1), (-1, -1), 9),
    ]))
    
    content.append(payment_table)
    content.append(Spacer(1, 6*mm))
    
    # ===============================
    # TOTAL SECTION
    # ===============================
    
    total_style = ParagraphStyle('Total', parent=styles['Normal'], fontSize=20, 
                                fontName='Helvetica-Bold', alignment=TA_RIGHT, 
                                spaceAfter=8, spaceBefore=0)
    content.append(Paragraph(f'TOTAL: RWF {payment.amount_paid:,.0f}', total_style))
    
    content.append(Spacer(1, 8*mm))
    
    # ===============================
    # PAYMENT INFORMATION
    # ===============================
    
    payment_info_style = ParagraphStyle('PaymentInfo', parent=styles['Normal'], fontSize=12, 
                                       fontName='Helvetica-Bold', spaceAfter=3, spaceBefore=0)
    payment_details_style = ParagraphStyle('PaymentDetails', parent=styles['Normal'], fontSize=9, 
                                          spaceAfter=8, spaceBefore=0)
    
    content.append(Paragraph('PAYMENT INFORMATION:', payment_info_style))
    content.append(Paragraph(
        f'Payment Method: {payment.payment_method}<br/>'
        f'Transaction Reference: {payment.payment_reference}<br/>'
        f'Payment Date: {payment.submitted_at.strftime("%B %d, %Y")}<br/>'
        f'Verified Date: {payment.verified_at.strftime("%B %d, %Y")}',
        payment_details_style
    ))
    
    # ===============================
    # VERIFICATION STATUS
    # ===============================
    
    verification_data = [['✓ PAYMENT VERIFIED AND PROCESSED']]
    verification_table = Table(verification_data, colWidths=[142*mm])
    verification_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f0f8f0')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor('#2d5a2d')),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('BOX', (0, 0), (-1, -1), 1.5, colors.HexColor('#4CAF50')),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    
    content.append(verification_table)
    content.append(Spacer(1, 8*mm))
    
    # ===============================
    # TERMS AND CONDITIONS
    # ===============================
    
    terms_style = ParagraphStyle('Terms', parent=styles['Normal'], fontSize=10, 
                                 fontName='Helvetica-Bold', spaceAfter=3, spaceBefore=0)
    terms_detail_style = ParagraphStyle('TermsDetail', parent=styles['Normal'], fontSize=8, 
                                       spaceAfter=5, spaceBefore=0)
    
    content.append(Paragraph('TERMS AND CONDITIONS:', terms_style))
    content.append(Paragraph(
        'This receipt confirms payment for the specified subscription period. '
        'Access to course materials is valid for the indicated month. '
        'For support or billing inquiries, please contact us within 30 days.',
        terms_detail_style
    ))
    
    # ===============================
    # FOOTER
    # ===============================
    
    # Add bottom border
    footer_line_data = [['']]
    footer_line_table = Table(footer_line_data, colWidths=[142*mm])
    footer_line_table.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, -1), 2, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    
    content.append(Spacer(1, 5*mm))
    content.append(footer_line_table)
    
    # Build PDF
    doc.build(content)
    
    # Return response
    buffer.seek(0)
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="LearningSpot_Receipt_{receipt_number}.pdf"'
    buffer.close()
    
    return response

@login_required
def receipts_list(request):
    """List all verified payments with receipt download options"""
    if request.user.user_type != 'student':
        messages.error(request, "Access denied.")
        return redirect('home')
    
    # Get all verified payments for the current user
    verified_payments = MonthlyPayment.objects.filter(
        subscription__student=request.user,
        status='verified'
    ).select_related(
        'subscription__course',
        'verified_by'
    ).order_by('-payment_month')
    
    # Paginate results
    paginator = Paginator(verified_payments, 12)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    context = {
        'payments': payments_page,
        'total_verified_payments': verified_payments.count(),
        'total_amount_paid': verified_payments.aggregate(
            total=Sum('amount_paid')
        )['total'] or 0,
    }
    
    return render(request, 'subscriptions/receipts_list.html', context)

def verify_receipt(request, receipt_number):
    """Verify receipt authenticity via QR code scan"""
    try:
        # Extract payment ID from receipt number (format: RCP-YYYYMM0001)
        payment_id = int(receipt_number.split('RCP-')[1][-4:])
        receipt_month = receipt_number.split('RCP-')[1][:6]  # YYYYMM
        
        # Find the payment
        payment = MonthlyPayment.objects.select_related(
            'subscription__student',
            'subscription__course'
        ).get(
            id=payment_id,
            status='verified',
            payment_month__year=int(receipt_month[:4]),
            payment_month__month=int(receipt_month[4:6])
        )
        
        # Generate expected receipt number to verify
        expected_receipt_number = f"RCP-{payment.payment_month.strftime('%Y%m')}{payment.id:04d}"
        
        if receipt_number != expected_receipt_number:
            raise MonthlyPayment.DoesNotExist()
            
        context = {
            'payment': payment,
            'receipt_number': receipt_number,
            'is_valid': True
        }
        
    except (MonthlyPayment.DoesNotExist, ValueError, IndexError):
        context = {
            'receipt_number': receipt_number,
            'is_valid': False
        }
    
    return render(request, 'subscriptions/verify_receipt.html', context)