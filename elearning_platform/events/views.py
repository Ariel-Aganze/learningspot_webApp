from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.utils import timezone
from django.db.models import Q
from datetime import datetime, timedelta


from .models import Timesheet, TimeOption, Event
from .forms import (
    TimesheetForm, 
    TimeOptionForm, 
    TimeOptionFormSet,
    TimeOptionModelFormSet,
    TimeOptionSelectionForm,
    EventForm
)
from accounts.models import User, StudentProfile

def is_teacher(user):
    return user.user_type == 'teacher'

def is_student(user):
    return user.user_type == 'student'

@login_required
@user_passes_test(is_teacher)
def send_timesheet(request, student_id):
    """
    Teacher sends timesheet to student with email notification
    """
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    # Verify that the student is assigned to this teacher
    if not StudentProfile.objects.filter(user=student, assigned_teacher=request.user).exists():
        messages.error(request, "This student is not assigned to you.")
        return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = TimesheetForm(request.POST)
        formset = TimeOptionFormSet(request.POST)
        
        if form.is_valid() and formset.is_valid():
            timesheet = form.save(commit=False)
            timesheet.teacher = request.user
            timesheet.student = student
            timesheet.save()
            
            # Save time options
            time_options_count = 0
            for form in formset:
                if form.cleaned_data and not form.cleaned_data.get('DELETE', False):
                    time_option = form.save(commit=False)
                    time_option.timesheet = timesheet
                    time_option.save()
                    time_options_count += 1
            
            # Send notification to student with error handling
            notification_sent = False
            try:
                from notifications.student_notifications import timesheet_request_notification
                if hasattr(settings, 'SITE_URL'):
                    timesheet_request_notification(timesheet)
                    notification_sent = True
                    messages.success(request, 
                        f"✅ Timesheet with {time_options_count} time slot(s) sent to {student.get_full_name() or student.username}. "
                        f"📧 Email notification sent to {student.email}"
                    )
                else:
                    messages.warning(request, 
                        f"Timesheet sent to {student.get_full_name() or student.username}, "
                        "but email notification failed (SITE_URL not configured)."
                    )
            except Exception as e:
                print(f"Failed to send timesheet notification: {e}")
                messages.success(request, 
                    f"Timesheet sent to {student.get_full_name() or student.username}. "
                    f"(Email notification failed: check email configuration)"
                )
            
            return redirect('teacher_dashboard')
    else:
        form = TimesheetForm()
        formset = TimeOptionFormSet()
    
    return render(request, 'events/send_timesheet.html', {
        'form': form,
        'formset': formset,
        'student': student
    })

@login_required
@user_passes_test(is_student)
def view_timesheets(request):
    """
    Student views all received timesheets
    """
    timesheets = Timesheet.objects.filter(student=request.user).order_by('-created_at')
    
    # Count pending timesheets
    pending_count = timesheets.filter(status='pending').count()
    if pending_count > 0:
        messages.info(request, f"You have {pending_count} timesheet(s) waiting for your response.")
    
    return render(request, 'events/view_timesheets.html', {
        'timesheets': timesheets,
        'pending_count': pending_count
    })

@login_required
@user_passes_test(is_student)
def select_time_options(request, timesheet_id):
    """
    Student selects preferred time slots and teacher receives notification
    """
    timesheet = get_object_or_404(Timesheet, id=timesheet_id, student=request.user)
    
    if timesheet.status != 'pending':
        messages.info(request, "This timesheet has already been processed.")
        return redirect('view_timesheets')
    
    time_options = timesheet.time_options.all()
    
    if request.method == 'POST':
        # Get the selected time option IDs
        selected_ids = request.POST.getlist('selected_options')
        
        if not selected_ids:
            messages.error(request, "Please select at least one time option.")
            return redirect('select_time_options', timesheet_id=timesheet.id)
        
        # Update the time options
        selected_count = 0
        for option in time_options:
            option.is_selected = str(option.id) in selected_ids
            option.save()
            if option.is_selected:
                selected_count += 1
        
        # Update the timesheet status
        timesheet.status = 'confirmed'
        timesheet.save()
        
        # Send notification to teacher with error handling
        notification_sent = False
        try:
            from notifications.teacher_notifications import timesheet_response_notification
            if hasattr(settings, 'SITE_URL'):
                timesheet_response_notification(timesheet)
                notification_sent = True
                messages.success(request, 
                    f"✅ You've selected {selected_count} time slot(s). "
                    f"📧 Your teacher ({timesheet.teacher.get_full_name() or timesheet.teacher.username}) "
                    f"has been notified via email."
                )
            else:
                messages.success(request, 
                    f"Time preferences saved successfully ({selected_count} slot(s) selected). "
                    "Teacher notification email failed (SITE_URL not configured)."
                )
        except Exception as e:
            print(f"Failed to send teacher notification: {e}")
            messages.success(request, 
                f"Time preferences saved successfully ({selected_count} slot(s) selected). "
                "(Email notification to teacher failed)"
            )
        
        return redirect('view_timesheets')
    
    return render(request, 'events/select_time_options.html', {
        'timesheet': timesheet,
        'time_options': time_options
    })

@login_required
@user_passes_test(is_teacher)
def create_event(request):
    """
    Teacher creates an event/class and students receive email notifications
    """
    if request.method == 'POST':
        form = EventForm(request.user, request.POST)
        
        if form.is_valid():
            event = form.save(commit=False)
            event.teacher = request.user
            event.save()
            
            # Save students (many-to-many relationship)
            form.save_m2m()
            
            # Get the list of students for notification tracking
            students_list = event.students.all()
            students_count = students_list.count()
            
            # Track notification results
            notifications_sent = 0
            notification_failures = []
            
            # Send notification to teacher (optional - you can skip this if not needed)
            try:
                from notifications.teacher_notifications import event_scheduling_notification
                if hasattr(settings, 'SITE_URL'):
                    event_scheduling_notification(event)
            except Exception as e:
                print(f"Failed to send teacher notification: {e}")
            
            # Send notifications to all students in the event
            for student in students_list:
                try:
                    from notifications.student_notifications import event_scheduled_notification
                    if hasattr(settings, 'SITE_URL'):
                        event_scheduled_notification(event, student)
                        notifications_sent += 1
                    else:
                        notification_failures.append(f"{student.username}: SITE_URL not configured")
                except Exception as e:
                    notification_failures.append(f"{student.username}: {str(e)}")
                    print(f"Failed to send notification to {student.email}: {e}")
            
            # Create success message with notification status
            if notifications_sent == students_count:
                messages.success(request, 
                    f"✅ Event '{event.title}' created successfully! "
                    f"📧 All {students_count} student(s) have been notified via email."
                )
            elif notifications_sent > 0:
                messages.warning(request, 
                    f"Event created successfully! "
                    f"Email sent to {notifications_sent}/{students_count} students. "
                    f"Some notifications failed."
                )
            else:
                messages.success(request, 
                    f"Event '{event.title}' created successfully! "
                    f"(Email notifications failed - check configuration)"
                )
            
            # Log any failures for debugging
            if notification_failures:
                for failure in notification_failures:
                    print(f"Notification failure: {failure}")
            
            # Redirect to view_events for better user flow
            return redirect('view_events')
    else:
        # Pre-populate with only students assigned to this teacher
        form = EventForm(request.user)
    
    return render(request, 'events/event_form.html', {
        'form': form,
        'title': 'Create New Event'
    })

@login_required
@user_passes_test(is_teacher)
def update_event(request, event_id):
    event = get_object_or_404(Event, id=event_id, teacher=request.user)
    
    if request.method == 'POST':
        form = EventForm(request.user, request.POST, instance=event)
        
        if form.is_valid():
            form.save()
            messages.success(request, "Event updated successfully.")
            return redirect('view_events')
    else:
        form = EventForm(request.user, instance=event)
    
    return render(request, 'events/event_form.html', {
        'form': form,
        'event': event,
        'title': 'Update Event'
    })

@login_required
def view_events(request):
    today = timezone.now()
    
    if request.user.user_type == 'teacher':
        # For teachers, show events they created
        events = Event.objects.filter(teacher=request.user, end_datetime__gte=today).order_by('start_datetime')
    elif request.user.user_type == 'student':
        # For students, show events they are enrolled in
        events = Event.objects.filter(students=request.user, end_datetime__gte=today).order_by('start_datetime')
    else:
        events = []
    
    return render(request, 'events/view_events.html', {
        'events': events
    })

@login_required
def event_detail(request, event_id):
    if request.user.user_type == 'teacher':
        event = get_object_or_404(Event, id=event_id, teacher=request.user)
    elif request.user.user_type == 'student':
        event = get_object_or_404(Event, id=event_id, students=request.user)
    else:
        messages.error(request, "You don't have permission to view this event.")
        return redirect('home')
    
    return render(request, 'events/event_detail.html', {
        'event': event
    })

@login_required
@user_passes_test(is_teacher)
def create_event_from_timesheet(request):
    """
    Create an event from a selected timesheet slot
    Uses Django's built-in timezone support instead of pytz
    """
    # Get the required parameters
    student_id = request.GET.get('student_id')
    slot_id = request.GET.get('selected_slot')
    
    if not student_id or not slot_id:
        messages.error(request, "Missing required parameters.")
        return redirect('teacher_dashboard')
    
    try:
        # Get the student
        student = User.objects.get(id=student_id)
        
        # Get the selected time option
        time_option = TimeOption.objects.get(id=slot_id)
        
        # Convert the day of week and time to an actual datetime
        day_of_week_map = {
            'Monday': 0, 'Tuesday': 1, 'Wednesday': 2, 
            'Thursday': 3, 'Friday': 4, 'Saturday': 5, 'Sunday': 6
        }
        
        # Get the current date and time
        now = timezone.now()
        today = now.date()
        
        # Calculate the target day of the week
        target_day_index = day_of_week_map.get(time_option.day_of_week)
        
        if target_day_index is None:
            messages.error(request, f"Invalid day of week: {time_option.day_of_week}")
            return redirect('teacher_dashboard')
        
        # Get the current day of the week
        current_day_index = today.weekday()
        
        # Calculate days to add to get to the target day
        days_ahead = (target_day_index - current_day_index) % 7
        
        # If days_ahead is 0, it means today is the target day
        # Schedule for next week if the time has already passed
        if days_ahead == 0:
            # Create a datetime for today with the start time
            today_start = datetime.combine(today, time_option.start_time)
            
            # Make it timezone-aware using Django's timezone
            if timezone.is_naive(today_start):
                today_start = timezone.make_aware(today_start)
            
            # If the time has passed, schedule for next week
            if now > today_start:
                days_ahead = 7
        
        # Calculate the event date
        event_date = today + timedelta(days=days_ahead)
        
        # Create datetime objects for start and end
        start_datetime = datetime.combine(event_date, time_option.start_time)
        end_datetime = datetime.combine(event_date, time_option.end_time)
        
        # Make them timezone-aware using Django's timezone
        if timezone.is_naive(start_datetime):
            start_datetime = timezone.make_aware(start_datetime)
        if timezone.is_naive(end_datetime):
            end_datetime = timezone.make_aware(end_datetime)
        
        # Get the title and meeting link from query parameters if provided
        event_title = request.GET.get('title', f'Class with {student.get_full_name() or student.username}')
        meeting_link = request.GET.get('meet_link', '')
        
        # If this is a POST request, create the event
        if request.method == 'POST':
            form = EventForm(request.user, request.POST)
            if form.is_valid():
                event = form.save(commit=False)
                event.teacher = request.user
                event.save()
                form.save_m2m()
                
                # Send notifications
                try:
                    from notifications.student_notifications import event_scheduled_notification
                    if hasattr(settings, 'SITE_URL'):
                        for student_obj in event.students.all():
                            event_scheduled_notification(event, student_obj)
                        messages.success(request, 
                            f"✅ Event created and students notified! "
                            f"Scheduled for {event_date.strftime('%A, %B %d, %Y')}"
                        )
                    else:
                        messages.success(request, f"Event created successfully!")
                except Exception as e:
                    print(f"Notification error: {e}")
                    messages.success(request, f"Event created! (Email notification failed)")
                
                return redirect('view_events')
        else:
            # Prepopulate form data
            form = EventForm(
                request.user,
                initial={
                    'title': event_title,
                    'start_datetime': start_datetime,
                    'end_datetime': end_datetime,
                    'students': [student.id],
                    'meeting_link': meeting_link,
                    'description': f'Class scheduled based on availability for {time_option.day_of_week}, '
                                 f'{time_option.start_time.strftime("%I:%M %p")} - '
                                 f'{time_option.end_time.strftime("%I:%M %p")}'
                }
            )
        
        return render(request, 'events/event_form.html', {
            'title': 'Create Event from Timesheet',
            'form': form,
            'student': student,
            'time_option': time_option,
            'event_date': event_date
        })
    
    except User.DoesNotExist:
        messages.error(request, "Student not found.")
        return redirect('teacher_dashboard')
    except TimeOption.DoesNotExist:
        messages.error(request, "Selected time option not found.")
        return redirect('teacher_dashboard')
    except Exception as e:
        messages.error(request, f"An error occurred: {str(e)}")
        return redirect('teacher_dashboard')