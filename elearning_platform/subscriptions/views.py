# subscriptions/views.py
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

from .models import (
    MonthlySubscription, 
    MonthlyPayment, 
    PaymentReminder,
    SubscriptionSettings
)
from .forms import MonthlyPaymentForm, SubscriptionSettingsForm
from .utils import create_monthly_payment, get_subscription_statistics, check_overdue_subscriptions
from courses.models import PaymentSettings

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
    
    if request.method == 'POST':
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
    
    # Get payment settings for display - UPDATED
    from subscriptions.models import SubscriptionSettings
    try:
        payment_settings = SubscriptionSettings.get_settings()
    except:
        payment_settings = None
    
    context = {
        'subscription': subscription,
        'payment': payment,
        'form': form,
        'payment_settings': payment_settings,  # This now includes MTN settings
        'current_month_name': calendar.month_name[current_month.month],
        'current_year': current_month.year,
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
    """Manage subscription settings"""
    settings = SubscriptionSettings.get_settings()
    
    if request.method == 'POST':
        form = SubscriptionSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save()
            messages.success(request, 'Subscription settings updated successfully!')
            return redirect('subscriptions:settings')
    else:
        form = SubscriptionSettingsForm(instance=settings)
    
    context = {
        'form': form,
        'settings': settings,
    }
    
    return render(request, 'subscriptions/settings.html', context)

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