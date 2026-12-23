"""accounts.views: sessions views."""
from ._common import (  # noqa: F401
    JsonResponse,
    User,
    get_user_model,
    is_admin,
    logger,
    login_required,
    logout,
    messages,
    redirect,
    render,
    require_POST,
    settings,
    timedelta,
    timezone,
    user_passes_test,
)

# Add these views to your accounts/views.py file



@login_required
@require_POST
def session_heartbeat(request):
    """
    Handle session heartbeat requests to keep session alive
    """
    try:
        # Update session activity
        request.session['last_activity'] = timezone.now().isoformat()
        request.session.modified = True
        
        # Calculate time until session expires
        timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        last_activity = request.session.get('last_activity')
        
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            time_remaining = timeout - (timezone.now() - last_activity_time).total_seconds()
        else:
            time_remaining = timeout
        
        return JsonResponse({
            'status': 'success',
            'time_remaining': max(0, int(time_remaining)),
            'session_active': True
        })
        
    except Exception as e:
        logger.error(f"Session heartbeat error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to update session'
        }, status=500)

@login_required
@require_POST
def extend_session(request):
    """
    Extend the user's session
    """
    try:
        # Reset session activity
        now = timezone.now().isoformat()
        request.session['last_activity'] = now
        request.session['session_start_time'] = now  # Reset session start time
        request.session.modified = True
        
        # Log session extension
        logger.info(f"Session extended for user: {request.user.username}")
        
        return JsonResponse({
            'status': 'success',
            'message': 'Session extended successfully',
            'new_timeout': getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        })
        
    except Exception as e:
        logger.error(f"Session extension error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to extend session'
        }, status=500)

@login_required
def session_status(request):
    """
    Get current session status information
    """
    try:
        last_activity = request.session.get('last_activity')
        session_start = request.session.get('session_start_time')
        
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
            time_remaining = timeout - (timezone.now() - last_activity_time).total_seconds()
        else:
            time_remaining = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        
        session_info = {
            'user': request.user.username,
            'time_remaining': max(0, int(time_remaining)),
            'session_active': time_remaining > 0,
            'last_activity': last_activity,
            'session_start': session_start,
            'warning_threshold': getattr(settings, 'SESSION_WARNING_TIME', 300)
        }
        
        return JsonResponse(session_info)
        
    except Exception as e:
        logger.error(f"Session status error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to get session status'
        }, status=500)

def secure_logout(request):
    """
    Enhanced logout view with security logging
    """
    if request.user.is_authenticated:
        username = request.user.username
        logger.info(f"User logout: {username}")
        
        # Clear all session data
        request.session.flush()
        
        # Standard Django logout
        logout(request)
        
        messages.success(request, 'You have been logged out successfully.')
    
    return redirect('login')

@login_required  
def force_logout_all_sessions(request):
    """
    Force logout from all sessions (useful for password changes)
    """
    if request.method == 'POST':
        # Get all sessions for this user
        from django.contrib.sessions.models import Session
        from django.contrib.auth import get_user_model
        
        User = get_user_model()
        
        # Clear all sessions for this user
        user_sessions = Session.objects.filter(
            session_data__contains=f'"_auth_user_id":"{request.user.id}"'
        )
        
        session_count = user_sessions.count()
        user_sessions.delete()
        
        # Log the action
        logger.info(f"Force logout all sessions for user: {request.user.username}, sessions cleared: {session_count}")
        
        # Logout current session
        logout(request)
        
        messages.success(request, f'Logged out from all devices ({session_count} sessions cleared).')
        return redirect('login')
    
    return render(request, 'accounts/force_logout_confirm.html')

# Management command view for admins
@login_required
@user_passes_test(is_admin)
def admin_session_management(request):
    """
    Admin view to manage all active sessions
    """
    from django.contrib.sessions.models import Session
    from django.contrib.auth import get_user_model
    
    User = get_user_model()
    
    # Get all active sessions
    active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
    
    session_data = []
    for session in active_sessions:
        try:
            session_dict = session.get_decoded()
            user_id = session_dict.get('_auth_user_id')
            
            if user_id:
                try:
                    user = User.objects.get(id=user_id)
                    last_activity = session_dict.get('last_activity')
                    
                    session_data.append({
                        'session_key': session.session_key,
                        'user': user,
                        'last_activity': last_activity,
                        'expire_date': session.expire_date,
                        'session_age': timezone.now() - session.expire_date + timedelta(seconds=settings.SESSION_COOKIE_AGE)
                    })
                except User.DoesNotExist:
                    # Orphaned session, mark for cleanup
                    session.delete()
                    
        except Exception as e:
            logger.error(f"Error processing session {session.session_key}: {e}")
    
    # Handle session termination
    if request.method == 'POST':
        session_key = request.POST.get('terminate_session')
        if session_key:
            try:
                Session.objects.filter(session_key=session_key).delete()
                messages.success(request, 'Session terminated successfully.')
            except Exception as e:
                messages.error(request, f'Failed to terminate session: {e}')
        
        return redirect('admin_session_management')
    
    context = {
        'active_sessions': session_data,
        'total_sessions': len(session_data)
    }
    
    return render(request, 'accounts/admin_session_management.html', context)
