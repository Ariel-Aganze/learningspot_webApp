"""accounts.views: auth views."""
from ._common import (  # noqa: F401
    CustomAuthenticationForm,
    StudentProfile,
    User,
    UserRegisterForm,
    authenticate,
    default_token_generator,
    force_bytes,
    force_str,
    logger,
    login,
    messages,
    redirect,
    render,
    render_to_string,
    reverse,
    send_mail,
    settings,
    urlsafe_base64_decode,
    urlsafe_base64_encode,
)

def signup_view(request):
    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        
        if form.is_valid():
            user = form.save()
            
            # Create student profile for the new user
            StudentProfile.objects.create(user=user)
            
            # Try to send notifications if the notification system is configured
            try:
                # Only send notifications if SITE_URL is configured
                if hasattr(settings, 'SITE_URL'):
                    # Send registration confirmation notification
                    try:
                        from notifications.student_notifications import registration_confirmation_notification
                        registration_confirmation_notification(user)
                    except Exception as e:
                        # Log the error but don't stop the registration process
                        print(f"Failed to send student notification: {e}")
                    
                    # Send admin notification about new user
                    try:
                        from notifications.admin_notifications import new_user_registration_notification
                        new_user_registration_notification(user)
                    except Exception as e:
                        # Log the error but don't stop the registration process
                        print(f"Failed to send admin notification: {e}")
            except Exception as e:
                # If there's any error with notifications, just continue
                # The registration is more important than the notifications
                print(f"Notification error: {e}")
            
            # Log the user in immediately after signup
            login(request, user)
            
            # Success message
            messages.success(request, 'Welcome! Your account has been created successfully.')
            
            # Redirect to student dashboard
            return redirect('student_dashboard')
    else:
        form = UserRegisterForm()
    
    return render(request, 'accounts/signup.html', {
        'form': form
    })

def login_view(request):
    logger.info(f"Login attempt from IP: {request.META.get('REMOTE_ADDR', 'Unknown')}")
    
    if request.method == 'POST':
        form = CustomAuthenticationForm(request, data=request.POST)
        username = request.POST.get('username', '')
        logger.info(f"Login attempt for username: {username}")
        
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            
            if user is not None:
                logger.info(f"Authentication successful for user: {user.username}, user_type: {user.user_type}")
                
                if not user.is_active:
                    logger.warning(f"Login blocked - inactive user: {user.username}")
                    messages.error(request, 'Your account is deactivated or has expired.')
                    return render(request, 'accounts/login.html', {'form': form})
                
                login(request, user)
                logger.info(f"User {user.username} logged in successfully")
                
                # Redirect based on user type
                if user.is_staff or user.is_superuser:
                    logger.info(f"Redirecting {user.username} to admin dashboard")
                    return redirect('admin_dashboard')
                elif user.user_type == 'teacher':
                    logger.info(f"Redirecting {user.username} to teacher dashboard")
                    return redirect('teacher_dashboard')
                else:
                    logger.info(f"Redirecting {user.username} to student dashboard")
                    # Check if user has student profile
                    if not hasattr(user, 'student_profile'):
                        logger.warning(f"Student {user.username} missing student profile - creating one")
                        StudentProfile.objects.get_or_create(user=user)
                    return redirect('student_dashboard')
            else:
                # Authentication failed
                logger.warning(f"Authentication failed for username: {username}")
                messages.error(request, 'Invalid username or password. Please try again.')
                return render(request, 'accounts/login.html', {'form': form})
        else:
            # Form validation failed
            logger.warning(f"Form validation failed for username: {username}")
            logger.warning(f"Form errors: {form.errors}")
            messages.error(request, 'Please correct the errors below.')
            return render(request, 'accounts/login.html', {'form': form})
    else:
        form = CustomAuthenticationForm()
    
    return render(request, 'accounts/login.html', {'form': form})


def forgot_password(request):
    """View for initiating the password reset process"""
    if request.method == 'POST':
        email = request.POST.get('email')
        try:
            user = User.objects.get(email=email)
            # Generate token
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            
            # Build the reset URL
            reset_url = request.build_absolute_uri(
                reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
            )
            
            # Prepare email
            subject = 'Reset Your Password'
            message = render_to_string('accounts/password_reset_email.html', {
                'user': user,
                'reset_url': reset_url,
                'site_name': settings.SITE_NAME,
            })
            
            # Send email
            send_mail(
                subject,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
                html_message=message,
            )
            
            messages.success(request, 'Password reset instructions have been sent to your email.')
            return redirect('password_reset_done')
        except User.DoesNotExist:
            # Don't reveal if the email exists for security reasons
            messages.success(request, 'Password reset instructions have been sent to your email if the account exists.')
            return redirect('password_reset_done')
    
    return render(request, 'accounts/forgot_password.html')

def password_reset_done(request):
    """View shown after password reset email is sent"""
    return render(request, 'accounts/password_reset_done.html')

def password_reset_confirm(request, uidb64, token):
    """View for confirming the reset token and setting new password"""
    try:
        # Decode the user id
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
        
        # Verify token
        if default_token_generator.check_token(user, token):
            if request.method == 'POST':
                # Process the form
                password1 = request.POST.get('password1')
                password2 = request.POST.get('password2')
                
                if password1 and password2 and password1 == password2:
                    # Set new password
                    user.set_password(password1)
                    user.save()
                    messages.success(request, 'Your password has been reset successfully. You can now log in with your new password.')
                    return redirect('login')
                else:
                    messages.error(request, 'Passwords do not match.')
            
            # Show the form
            return render(request, 'accounts/password_reset_confirm.html', {'validlink': True})
        else:
            # Invalid token
            return render(request, 'accounts/password_reset_confirm.html', {'validlink': False})
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        # Invalid user id
        return render(request, 'accounts/password_reset_confirm.html', {'validlink': False})
