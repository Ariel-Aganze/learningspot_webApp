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
from .utils import create_monthly_payment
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
    ).select_related('course').order_by('-created_at')
    
    # Get recent payment history (last 6 months)
    six_months_ago = timezone.now().date() - timedelta(days=180)
    recent_payments = MonthlyPayment.objects.filter(
        subscription__student=request.user,
        payment_month__gte=six_months_ago
    ).select_related('subscription__course').order_by('-payment_month')
    
    # Calculate statistics
    active_subscriptions = subscriptions.filter(status__in=['active', 'grace_period'])
    total_monthly = active_subscriptions.aggregate(
        total=Sum('monthly_price')
    )['total'] or 0
    
    # Get overdue payments
    overdue_payments = MonthlyPayment.objects.filter(
        subscription__student=request.user,
        status='pending',
        due_date__lt=timezone.now().date()
    ).select_related('subscription__course')
    
    overdue_amount = overdue_payments.aggregate(
        total=Sum('amount_due')
    )['total'] or 0
    
    # Get upcoming payments (next 30 days)
    thirty_days_from_now = timezone.now().date() + timedelta(days=30)
    upcoming_subscriptions = subscriptions.filter(
        next_billing_date__lte=thirty_days_from_now,
        status__in=['active', 'pending_payment', 'grace_period']
    )
    
    context = {
        'subscriptions': subscriptions,
        'active_subscriptions': active_subscriptions,
        'recent_payments': recent_payments[:10],  # Show last 10 payments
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
    
    # Get all payments for this subscription
    payments = subscription.payments.all().order_by('-payment_month')
    
    # Paginate payments
    paginator = Paginator(payments, 12)  # 12 payments per page (1 year)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Get recent reminders
    recent_reminders = subscription.reminders.all()[:5]
    
    context = {
        'subscription': subscription,
        'payments': payments_page,
        'recent_reminders': recent_reminders,
        'can_make_payment': subscription.status in ['pending_payment', 'grace_period', 'active'],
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
    
    # Check if subscription allows payments
    if subscription.status not in ['pending_payment', 'grace_period', 'active']:
        messages.error(request, 'Cannot make payment for this subscription.')
        return redirect('subscription_detail', subscription_id=subscription.id)
    
    # Get or create current month's payment
    current_month = timezone.now().date().replace(day=1)
    payment = create_monthly_payment(subscription, current_month)
    
    # Check if payment already submitted for this month
    if payment.status != 'pending' or payment.payment_proof:
        messages.info(request, 'Payment for this month has already been submitted.')
        return redirect('subscription_detail', subscription_id=subscription.id)
    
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
            return redirect('subscription_detail', subscription_id=subscription.id)
    else:
        form = MonthlyPaymentForm(instance=payment)
    
    # Get payment settings for display
    payment_settings = PaymentSettings.get_settings()
    
    context = {
        'subscription': subscription,
        'payment': payment,
        'form': form,
        'payment_settings': payment_settings,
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
    
    # Filter by status if requested
    status_filter = request.GET.get('status')
    if status_filter:
        payments = payments.filter(status=status_filter)
    
    # Filter by course if requested
    course_filter = request.GET.get('course')
    if course_filter:
        payments = payments.filter(subscription__course_id=course_filter)
    
    # Paginate
    paginator = Paginator(payments, 20)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Get available courses for filter
    available_courses = MonthlySubscription.objects.filter(
        student=request.user
    ).values('course__id', 'course__title').distinct()
    
    # Calculate totals
    total_paid = payments.filter(status='verified').aggregate(
        total=Sum('amount_paid')
    )['total'] or 0
    
    context = {
        'payments': payments_page,
        'status_filter': status_filter,
        'course_filter': course_filter,
        'available_courses': available_courses,
        'total_paid': total_paid,
    }
    
    return render(request, 'subscriptions/payment_history.html', context)

# ===== ADMIN VIEWS =====

@login_required
@user_passes_test(is_admin)
def admin_dashboard(request):
    """Admin subscription management dashboard"""
    
    # Get overview statistics
    total_subscriptions = MonthlySubscription.objects.count()
    active_subscriptions = MonthlySubscription.objects.filter(
        status__in=['active', 'grace_period']
    ).count()
    suspended_subscriptions = MonthlySubscription.objects.filter(
        status='suspended'
    ).count()
    
    # Monthly revenue
    current_month = timezone.now().date().replace(day=1)
    monthly_revenue = MonthlyPayment.objects.filter(
        payment_month=current_month,
        status='verified'
    ).aggregate(total=Sum('amount_paid'))['total'] or 0
    
    # Pending payments
    pending_payments = MonthlyPayment.objects.filter(
        status='pending'
    ).count()
    
    # Overdue subscriptions
    today = timezone.now().date()
    overdue_subscriptions = MonthlySubscription.objects.filter(
        next_billing_date__lt=today,
        status__in=['pending_payment', 'grace_period']
    ).count()
    
    # Recent activity
    recent_payments = MonthlyPayment.objects.filter(
        submitted_at__gte=timezone.now() - timedelta(days=7)
    ).select_related('subscription__student', 'subscription__course').order_by('-submitted_at')[:10]
    
    recent_subscriptions = MonthlySubscription.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=7)
    ).select_related('student', 'course').order_by('-created_at')[:10]
    
    context = {
        'total_subscriptions': total_subscriptions,
        'active_subscriptions': active_subscriptions,
        'suspended_subscriptions': suspended_subscriptions,
        'monthly_revenue': monthly_revenue,
        'pending_payments': pending_payments,
        'overdue_subscriptions': overdue_subscriptions,
        'recent_payments': recent_payments,
        'recent_subscriptions': recent_subscriptions,
        'current_month_name': calendar.month_name[current_month.month],
    }
    
    return render(request, 'subscriptions/admin_dashboard.html', context)

@login_required
@user_passes_test(is_admin)
def payment_verification_queue(request):
    """Admin queue for verifying payments"""
    
    # Get pending payments
    pending_payments = MonthlyPayment.objects.filter(
        status='pending'
    ).select_related('subscription__student', 'subscription__course').order_by('submitted_at')
    
    # Filter options
    course_filter = request.GET.get('course')
    if course_filter:
        pending_payments = pending_payments.filter(subscription__course_id=course_filter)
    
    # Paginate
    paginator = Paginator(pending_payments, 20)
    page = request.GET.get('page')
    payments_page = paginator.get_page(page)
    
    # Get available courses for filter
    available_courses = MonthlySubscription.objects.values(
        'course__id', 'course__title'
    ).distinct()
    
    context = {
        'payments': payments_page,
        'course_filter': course_filter,
        'available_courses': available_courses,
    }
    
    return render(request, 'subscriptions/payment_verification_queue.html', context)

@login_required
@user_passes_test(is_admin)
def verify_payment(request, payment_id):
    """Verify a specific payment"""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    
    payment = get_object_or_404(MonthlyPayment, id=payment_id)
    action = request.POST.get('action')
    notes = request.POST.get('notes', '')
    
    if action == 'verify':
        payment.verify_payment(request.user, notes)
        messages.success(request, f'Payment verified for {payment.subscription.student.username}')
        
    elif action == 'reject':
        reason = request.POST.get('reason', 'Payment rejected by admin')
        payment.reject_payment(request.user, reason)
        messages.warning(request, f'Payment rejected for {payment.subscription.student.username}')
    
    return redirect('payment_verification_queue')

@login_required
@user_passes_test(is_admin)
def subscription_management(request):
    """Manage all subscriptions"""
    
    # Get all subscriptions with filters
    subscriptions = MonthlySubscription.objects.select_related(
        'student', 'course'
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
        'search': search,
        'available_courses': available_courses,
        'status_choices': MonthlySubscription.SUBSCRIPTION_STATUS,
        'level_choices': [('beginner', 'Beginner'), ('intermediate', 'Intermediate'), ('advanced', 'Advanced')],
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
            return redirect('subscription_settings')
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
def subscription_stats_ajax(request):
    """AJAX endpoint for subscription statistics"""
    
    # Get date range from request (default to last 30 days)
    days = int(request.GET.get('days', 30))
    end_date = timezone.now().date()
    start_date = end_date - timedelta(days=days)
    
    # Get subscription stats
    total_subscriptions = MonthlySubscription.objects.count()
    active_subscriptions = MonthlySubscription.objects.filter(
        status__in=['active', 'grace_period']
    ).count()
    suspended_subscriptions = MonthlySubscription.objects.filter(
        status='suspended'
    ).count()
    cancelled_subscriptions = MonthlySubscription.objects.filter(
        status='cancelled'
    ).count()
    
    # Get new subscriptions in the period
    new_subscriptions = MonthlySubscription.objects.filter(
        created_at__date__gte=start_date,
        created_at__date__lte=end_date
    ).count()
    
    # Get subscription by proficiency level
    level_stats = {}
    levels = ['beginner', 'intermediate', 'advanced']
    
    for level in levels:
        count = MonthlySubscription.objects.filter(
            proficiency_level=level,
            status__in=['active', 'grace_period']
        ).count()
        level_stats[level] = count
    
    # Get subscription by course
    course_stats = list(MonthlySubscription.objects.filter(
        status__in=['active', 'grace_period']
    ).values('course__title').annotate(
        count=Count('id')
    ).order_by('-count')[:10])
    
    # Get monthly trends (last 12 months)
    monthly_trends = []
    for i in range(12):
        month_date = end_date.replace(day=1) - timedelta(days=30*i)
        month_subs = MonthlySubscription.objects.filter(
            created_at__year=month_date.year,
            created_at__month=month_date.month
        ).count()
        
        monthly_trends.append({
            'month': month_date.strftime('%b %Y'),
            'subscriptions': month_subs
        })
    
    monthly_trends.reverse()  # Show oldest to newest
    
    return JsonResponse({
        'total_subscriptions': total_subscriptions,
        'active_subscriptions': active_subscriptions,
        'suspended_subscriptions': suspended_subscriptions,
        'cancelled_subscriptions': cancelled_subscriptions,
        'new_subscriptions': new_subscriptions,
        'level_stats': level_stats,
        'course_stats': course_stats,
        'monthly_trends': monthly_trends,
        'date_range': {
            'start': start_date.isoformat(),
            'end': end_date.isoformat(),
            'days': days
        }
    })

@login_required
@user_passes_test(is_admin)
def revenue_chart_ajax(request):
    """AJAX endpoint for revenue chart data"""
    
    # Get date range from request (default to last 12 months)
    months = int(request.GET.get('months', 12))
    end_date = timezone.now().date()
    
    revenue_data = []
    payment_count_data = []
    
    # Generate data for each month
    for i in range(months):
        # Calculate the month
        if i == 0:
            month_date = end_date.replace(day=1)
        else:
            # Go back i months
            month_date = end_date.replace(day=1)
            for _ in range(i):
                if month_date.month == 1:
                    month_date = month_date.replace(year=month_date.year - 1, month=12)
                else:
                    month_date = month_date.replace(month=month_date.month - 1)
        
        # Get revenue for this month
        monthly_revenue = MonthlyPayment.objects.filter(
            payment_month__year=month_date.year,
            payment_month__month=month_date.month,
            status='verified'
        ).aggregate(total=Sum('amount_paid'))['total'] or 0
        
        # Get payment count for this month
        payment_count = MonthlyPayment.objects.filter(
            payment_month__year=month_date.year,
            payment_month__month=month_date.month,
            status='verified'
        ).count()
        
        revenue_data.append({
            'month': month_date.strftime('%b %Y'),
            'revenue': float(monthly_revenue),
            'year': month_date.year,
            'month_num': month_date.month
        })
        
        payment_count_data.append({
            'month': month_date.strftime('%b %Y'),
            'count': payment_count
        })
    
    # Reverse to show oldest to newest
    revenue_data.reverse()
    payment_count_data.reverse()
    
    # Calculate totals and averages
    total_revenue = sum(item['revenue'] for item in revenue_data)
    total_payments = sum(item['count'] for item in payment_count_data)
    avg_monthly_revenue = total_revenue / len(revenue_data) if revenue_data else 0
    avg_monthly_payments = total_payments / len(payment_count_data) if payment_count_data else 0
    
    # Get current month statistics
    current_month = end_date.replace(day=1)
    current_month_revenue = MonthlyPayment.objects.filter(
        payment_month=current_month,
        status='verified'
    ).aggregate(total=Sum('amount_paid'))['total'] or 0
    
    current_month_payments = MonthlyPayment.objects.filter(
        payment_month=current_month,
        status='verified'
    ).count()
    
    # Get pending revenue (submitted but not verified)
    pending_revenue = MonthlyPayment.objects.filter(
        status='pending'
    ).aggregate(total=Sum('amount_due'))['total'] or 0
    
    return JsonResponse({
        'revenue_data': revenue_data,
        'payment_count_data': payment_count_data,
        'summary': {
            'total_revenue': float(total_revenue),
            'total_payments': total_payments,
            'avg_monthly_revenue': float(avg_monthly_revenue),
            'avg_monthly_payments': float(avg_monthly_payments),
            'current_month_revenue': float(current_month_revenue),
            'current_month_payments': current_month_payments,
            'pending_revenue': float(pending_revenue),
        },
        'meta': {
            'months_requested': months,
            'data_points': len(revenue_data),
            'currency': 'RWF'  # Adjust as needed
        }
    })


@login_required
@user_passes_test(is_admin)
def bulk_subscription_action(request):
    """Handle bulk actions on subscriptions"""
    if request.method != 'POST':
        messages.error(request, 'Invalid request method.')
        return redirect('subscriptions:subscription_management')
    
    subscription_ids = request.POST.getlist('subscription_ids')
    action = request.POST.get('action')
    
    if not subscription_ids:
        messages.error(request, 'No subscriptions selected.')
        return redirect('subscriptions:subscription_management')
    
    if not action:
        messages.error(request, 'No action selected.')
        return redirect('subscriptions:subscription_management')
    
    # Get the selected subscriptions
    subscriptions = MonthlySubscription.objects.filter(id__in=subscription_ids)
    count = subscriptions.count()
    
    try:
        if action == 'extend_30':
            # Extend all selected subscriptions by 30 days
            for subscription in subscriptions:
                if subscription.next_billing_date:
                    subscription.next_billing_date = subscription.next_billing_date + timedelta(days=30)
                else:
                    subscription.next_billing_date = timezone.now().date() + timedelta(days=30)
                subscription.save()
            
            messages.success(request, f'{count} subscription(s) extended by 30 days.')
            
        elif action == 'extend_60':
            # Extend all selected subscriptions by 60 days
            for subscription in subscriptions:
                if subscription.next_billing_date:
                    subscription.next_billing_date = subscription.next_billing_date + timedelta(days=60)
                else:
                    subscription.next_billing_date = timezone.now().date() + timedelta(days=60)
                subscription.save()
            
            messages.success(request, f'{count} subscription(s) extended by 60 days.')
            
        elif action == 'suspend':
            # Suspend all selected subscriptions
            subscriptions.update(status='suspended')
            messages.success(request, f'{count} subscription(s) suspended.')
            
        elif action == 'activate':
            # Activate all selected subscriptions
            subscriptions.update(status='active')
            messages.success(request, f'{count} subscription(s) activated.')
            
        elif action == 'send_reminders':
            # Send payment reminders to selected subscription holders
            reminder_count = 0
            for subscription in subscriptions:
                try:
                    # Create a payment reminder
                    PaymentReminder.objects.create(
                        subscription=subscription,
                        reminder_type='manual',
                        sent_by=request.user
                    )
                    
                    # Here you would typically send an email
                    # For now, we'll just count successful reminders
                    reminder_count += 1
                    
                except Exception as e:
                    print(f"Failed to send reminder for subscription {subscription.id}: {e}")
                    continue
            
            messages.success(request, f'Payment reminders sent to {reminder_count} student(s).')
            
        else:
            messages.error(request, 'Invalid action selected.')
            
    except Exception as e:
        messages.error(request, f'Error processing bulk action: {str(e)}')
    
    return redirect('subscriptions:subscription_management')


@login_required
@user_passes_test(is_admin)
def subscription_action(request, subscription_id):
    """Handle individual subscription actions"""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    
    subscription = get_object_or_404(MonthlySubscription, id=subscription_id)
    action = request.POST.get('action')
    
    try:
        if action == 'extend':
            days = int(request.POST.get('days', 30))
            if subscription.next_billing_date:
                subscription.next_billing_date = subscription.next_billing_date + timedelta(days=days)
            else:
                subscription.next_billing_date = timezone.now().date() + timedelta(days=days)
            subscription.save()
            
            messages.success(request, f'Subscription extended by {days} days.')
            
        elif action == 'suspend':
            subscription.status = 'suspended'
            subscription.save()
            messages.success(request, 'Subscription suspended.')
            
        elif action == 'activate':
            subscription.status = 'active'
            subscription.save()
            messages.success(request, 'Subscription activated.')
            
        elif action == 'cancel':
            subscription.status = 'cancelled'
            subscription.save()
            messages.success(request, 'Subscription cancelled.')
            
        elif action == 'send_reminder':
            # Create and send payment reminder
            PaymentReminder.objects.create(
                subscription=subscription,
                reminder_type='manual',
                sent_by=request.user
            )
            messages.success(request, 'Payment reminder sent.')
            
        else:
            messages.error(request, 'Invalid action.')
            
    except Exception as e:
        messages.error(request, f'Error: {str(e)}')
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'status': 'success'})
    
    return redirect('subscriptions:subscription_management')