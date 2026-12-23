"""quizzes.views: taking views."""
from ._common import (  # noqa: F401
    Choice,
    Course,
    CourseApproval,
    FileAnswer,
    JsonResponse,
    PaymentProof,
    Q,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    VoiceRecording,
    get_object_or_404,
    get_quiz_attempt,
    logger,
    logging,
    login_required,
    messages,
    redirect,
    render,
    reverse,
    timezone,
)

# Quiz Taking Views (Students)
@login_required
def student_quiz_list(request):
    """View to list available quizzes for students with deadline checking"""
    # Get quizzes from courses the student is enrolled in
    student_courses = request.user.course_periods.all().values_list('course', flat=True)
    all_quizzes = Quiz.objects.filter(
        course__in=student_courses, 
        is_active=True
    ).order_by('available_until', 'course__title', 'title')
    
    # Get all of the student's completed quiz attempts
    completed_attempts = QuizAttempt.objects.filter(
        student=request.user,
        quiz__in=all_quizzes
    ).filter(
        Q(completed=True) | Q(status='completed')
    ).select_related('quiz')
    
    # Create a dictionary mapping quiz IDs to attempt IDs
    attempt_dict = {attempt.quiz_id: attempt.id for attempt in completed_attempts}
    
    # Filter and enhance quiz objects with availability information
    available_quizzes = []
    expired_quizzes = []
    upcoming_quizzes = []
    
    for quiz in all_quizzes:
        availability_status = quiz.get_availability_status()
        is_attempted = quiz.id in attempt_dict
        
        quiz_data = {
            'quiz': quiz,
            'is_attempted': is_attempted,
            'attempt_id': attempt_dict.get(quiz.id),
            'availability_status': availability_status,
            'can_attempt': availability_status['can_attempt'] and not is_attempted
        }
        
        # Categorize quizzes
        if availability_status['status'] == 'not_yet_available':
            upcoming_quizzes.append(quiz_data)
        elif availability_status['status'] in ['expired'] and not is_attempted:
            expired_quizzes.append(quiz_data)
        else:
            available_quizzes.append(quiz_data)
    
    return render(request, 'quizzes/student_quiz_list.html', {
        'available_quizzes': available_quizzes,
        'expired_quizzes': expired_quizzes,
        'upcoming_quizzes': upcoming_quizzes,
    })

@login_required
def take_placement_test(request, course_id):
    """View to take a placement test for a course"""
    course = get_object_or_404(Course, id=course_id)
    
    if not course.has_placement_test:
        messages.info(request, f"{course.title} doesn't use a placement test.")
        return redirect('course_detail', slug=course.slug)
    
    # Find the placement test for this course
    placement_test = course.get_placement_test()
    
    if not placement_test:
        messages.error(request, "No placement test is available for this course.")
        return redirect('course_detail', slug=course.slug)
    
    # Staff can preview; students must have registered (and paid, if required)
    if request.user.user_type == 'student':
        from courses.enrollment import registration_cleared
        if not registration_cleared(request.user, course):
            if course.charge_registration_fee:
                messages.error(request, "Please pay the registration fee and wait for approval before taking the placement test.")
            else:
                messages.error(request, "Please enroll in this course before taking the placement test.")
            return redirect('course_detail', slug=course.slug)
    
    # Check if the student has already taken this placement test
    existing_attempt = QuizAttempt.objects.filter(
        Q(student=request.user) &
        Q(quiz=placement_test) &
        (Q(completed=True) | Q(status='completed'))
    ).first()
    
    if existing_attempt:
        messages.info(request, "You have already taken the placement test for this course.")
        return redirect('quiz_results', attempt_id=existing_attempt.id)
    
    # Create a new quiz attempt
    attempt = QuizAttempt.objects.create(
        student=request.user,
        quiz=placement_test
    )
    
    return redirect('take_quiz', attempt_id=attempt.id)

@login_required
def start_quiz(request, quiz_id):
    """
    Start a new quiz attempt.
    Fixed version with proper placement test handling.
    """
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Check enrollment
    if not quiz.course.is_user_enrolled(request.user):
        messages.error(request, "You are not enrolled in this course.")
        return redirect('course_detail', slug=quiz.course.slug)
    
    # For placement tests, verify payment
    if quiz.is_placement_test:
        has_paid = CourseApproval.objects.filter(
            Q(course=quiz.course) | Q(course__isnull=True),
            student=request.user,
            is_placement_test_paid=True,
        ).exists()
        if not has_paid:
            messages.error(request, "Payment required to take placement test.")
            return redirect('course_detail', slug=quiz.course.slug)
    
    # Check for existing completed attempts
    existing_completed = QuizAttempt.objects.filter(
        student=request.user,
        quiz=quiz,
        completed=True
    ).exists()
    
    if existing_completed:
        if quiz.is_placement_test:
            messages.info(request, "You have already completed this placement test.")
            return redirect('student_quiz_list')
        elif not getattr(quiz, 'allow_retakes', False):
            messages.error(request, "You have already completed this quiz and retakes are not allowed.")
            return redirect('student_quiz_list')
    
    # FIXED: Only check deadline for regular quizzes
    current_time = timezone.now()
    if not quiz.is_placement_test and not quiz.is_available_now():
        if quiz.available_from and current_time < quiz.available_from:
            messages.error(request, "Quiz has not started yet.")
        else:
            messages.error(request, "Quiz deadline has passed.")
        return redirect('student_quiz_list')
    
    # Check for incomplete attempts
    incomplete_attempt = QuizAttempt.objects.filter(
        student=request.user,
        quiz=quiz,
        completed=False
    ).first()
    
    if incomplete_attempt:
        # Resume existing attempt
        return redirect('take_quiz', attempt_id=incomplete_attempt.id)
    
    # Create new attempt
    attempt = QuizAttempt.objects.create(
        student=request.user,
        quiz=quiz,
    )
    
    messages.success(request, f"Started {'placement test' if quiz.is_placement_test else 'quiz'}: {quiz.title}")
    return redirect('take_quiz', attempt_id=attempt.id)

@login_required
def take_quiz(request, attempt_id):
    """View to take a quiz with enforced time limits, deadline checking, and no ability to change previous answers"""
    import logging
    from django.utils import timezone
    from django.shortcuts import get_object_or_404, redirect, render
    from django.contrib import messages
    from django.urls import reverse
    from django.core.files.base import ContentFile
    import base64
    
    logger = logging.getLogger(__name__)
    
    # Get the attempt, ensuring it belongs to the current user
    attempt = get_object_or_404(QuizAttempt, id=attempt_id, student=request.user)
    quiz = attempt.quiz
    
    logger.debug(f"Taking quiz: {quiz.title}, is_placement_test: {quiz.is_placement_test}")
    
    # FIXED: For placement tests, skip all deadline and time limit checks
    if quiz.is_placement_test:
        logger.debug("Placement test detected - checking payment status comprehensively")
        
        # Check if already completed
        if attempt.completed or attempt.status == 'completed':
            messages.info(request, "You have already completed this placement test.")
            return redirect('quiz_results', attempt_id=attempt.id)
        
        # Comprehensive payment access check
        has_payment_access = False
        access_method = None
        
        # Method 1: Check CourseApproval (primary method)
        try:
            from accounts.models import CourseApproval
            course_approval = CourseApproval.objects.filter(
                student=request.user,
                course=quiz.course,
                is_placement_test_paid=True
            ).first()
            
            if course_approval:
                has_payment_access = True
                access_method = "CourseApproval"
                logger.debug("Access granted via CourseApproval")
        except ImportError:
            logger.warning("CourseApproval model not available")
        except Exception as e:
            logger.error(f"Error checking CourseApproval: {e}")
        
        # Method 2: Check PaymentProof (fallback method)
        if not has_payment_access:
            try:
                # Import PaymentProof - try different locations
                try:
                    from courses.models import PaymentProof
                except ImportError:
                    try:
                        from accounts.models import PaymentProof
                    except ImportError:
                        from django.apps import apps
                        PaymentProof = apps.get_model('courses', 'PaymentProof')
                
                approved_payment = PaymentProof.objects.filter(
                    user=request.user,
                    course=quiz.course,
                    status='approved'
                ).first()
                
                if approved_payment:
                    has_payment_access = True
                    access_method = "PaymentProof"
                    logger.debug("Access granted via approved PaymentProof")
                    
                    # Auto-create CourseApproval for future use
                    try:
                        from accounts.models import CourseApproval
                        course_approval, created = CourseApproval.objects.get_or_create(
                            student=request.user,
                            course=quiz.course,
                            defaults={
                                'is_placement_test_paid': True,
                                'payment_amount': getattr(approved_payment, 'amount', 0.00),
                                'payment_reference': getattr(approved_payment, 'reference_number', ''),
                                'approval_date': getattr(approved_payment, 'processed_at', timezone.now())
                            }
                        )
                        if created:
                            logger.debug("Auto-created CourseApproval from PaymentProof")
                        else:
                            # Update existing approval
                            course_approval.is_placement_test_paid = True
                            course_approval.save()
                            logger.debug("Updated existing CourseApproval")
                    except Exception as e:
                        logger.error(f"Error creating CourseApproval from PaymentProof: {e}")
                        
            except Exception as e:
                logger.error(f"Error checking PaymentProof: {e}")
        
        # Method 3: Check if organization student (final fallback)
        if not has_payment_access:
            try:
                if hasattr(request.user, 'student_profile') and request.user.student_profile.organization:
                    org = request.user.student_profile.organization
                    if request.user.student_profile.has_active_training:
                        has_payment_access = True
                        access_method = "Organization"
                        logger.debug("Access granted as organization student")
                        
                        # Auto-create CourseApproval for organization student
                        try:
                            from accounts.models import CourseApproval
                            CourseApproval.objects.get_or_create(
                                student=request.user,
                                course=quiz.course,
                                defaults={
                                    'is_placement_test_paid': True,
                                    'is_organization_student': True,
                                    'payment_amount': 0.00,
                                    'approval_date': timezone.now()
                                }
                            )
                            logger.debug("Auto-created CourseApproval for organization student")
                        except Exception as e:
                            logger.error(f"Error creating org CourseApproval: {e}")
            except Exception as e:
                logger.error(f"Error checking organization status: {e}")
        
        # Method 4: Check for general CourseApproval without course (legacy support)
        if not has_payment_access:
            try:
                from accounts.models import CourseApproval
                general_approval = CourseApproval.objects.filter(
                    student=request.user,
                    course__isnull=True,
                    is_placement_test_paid=True
                ).first()
                
                if general_approval:
                    has_payment_access = True
                    access_method = "General CourseApproval"
                    logger.debug("Access granted via general CourseApproval")
            except Exception as e:
                logger.error(f"Error checking general CourseApproval: {e}")
        
        # If no payment access found, provide detailed error message
        if not has_payment_access:
            logger.warning(f"No payment access found for user {request.user.username} on course {quiz.course.title}")
            
            # Provide helpful error message based on what we found
            try:
                # Check if they have any payment records at all
                from courses.models import PaymentProof
                any_payment = PaymentProof.objects.filter(user=request.user, course=quiz.course).first()
                
                if any_payment:
                    if any_payment.status == 'pending':
                        messages.warning(request, 
                            "Your payment is still pending approval. "
                            "Please wait for admin confirmation before taking the placement test."
                        )
                    elif any_payment.status == 'rejected':
                        messages.error(request, 
                            "Your payment was rejected. "
                            "Please submit a new payment proof to take the placement test."
                        )
                    else:
                        messages.error(request, 
                            "Payment verification issue. "
                            "Please contact support if your payment was approved."
                        )
                else:
                    messages.error(request, 
                        "Payment required to take placement test. "
                        "Please complete payment and wait for admin approval."
                    )
            except:
                messages.error(request, 
                    "Payment required to take placement test. "
                    "Please ensure your payment has been approved by the admin."
                )
            
            return redirect('course_detail', slug=quiz.course.slug)
            
        logger.debug(f"Payment check passed via {access_method} - proceeding with placement test")
    else:
        # For regular quizzes, check availability and deadline status
        try:
            availability_status = quiz.get_availability_status()
            
            # If quiz is no longer available and attempt is not completed
            if not availability_status['can_attempt'] and not attempt.completed:
                # Auto-complete the attempt with current progress
                attempt.end_time = timezone.now()
                attempt.completed = True
                attempt.status = 'timed_out'
                attempt.score = attempt.calculate_score()
                attempt.result = attempt.determine_result()
                
                # Apply late penalty if applicable
                if availability_status['status'] == 'expired' and hasattr(quiz, 'late_submission_allowed') and quiz.late_submission_allowed:
                    if hasattr(quiz, 'calculate_final_score_with_penalty'):
                        penalized_score = quiz.calculate_final_score_with_penalty(attempt.score)
                        attempt.score = penalized_score
                
                attempt.save()
                
                messages.error(request, f"Quiz deadline has passed. Your attempt has been automatically submitted. {availability_status.get('message', '')}")
                return redirect('quiz_results', attempt_id=attempt.id)
            
            # Check if the attempt is already completed
            if attempt.completed or attempt.status == 'completed':
                messages.info(request, "You have already completed this quiz.")
                return redirect('quiz_results', attempt_id=attempt.id)
        except Exception as e:
            logger.error(f"Error checking quiz availability: {e}")
            # Continue with quiz if availability check fails
            pass
    
    # Check if the student already has a completed attempt for this quiz (any attempt, not just this one)
    existing_completed_attempts = QuizAttempt.objects.filter(
        student=request.user, 
        quiz=quiz,
        completed=True
    ).exclude(id=attempt.id)
    
    if existing_completed_attempts.exists():
        existing_attempt = existing_completed_attempts.first()
        if quiz.is_placement_test:
            messages.info(request, "You have already completed this placement test.")
            return redirect('quiz_results', attempt_id=existing_attempt.id)
        else:
            messages.warning(request, "You have already completed this quiz. Only one attempt is allowed.")
            return redirect('student_quiz_list')
    
    # Get all questions for this quiz
    try:
        questions = quiz.questions.all().order_by('order', 'id')
        if not questions.exists():
            messages.error(request, "This quiz doesn't have any questions.")
            if quiz.is_placement_test:
                return redirect('course_detail', slug=quiz.course.slug)
            else:
                return redirect('student_quiz_list')
    except Exception as e:
        logger.error(f"Error getting quiz questions: {e}")
        messages.error(request, "Error loading quiz questions.")
        return redirect('student_quiz_list')
    
    # Get the current question (from GET parameter or first question)
    try:
        current_question_num = int(request.GET.get('question', 1))
    except (ValueError, TypeError):
        current_question_num = 1
    
    # Check if the student is trying to go back to a previous question
    max_answered_question = QuizAnswer.objects.filter(
        quiz_attempt=attempt
    ).count()
    
    # If trying to access a previous question, redirect to the current unanswered question
    if current_question_num < max_answered_question + 1:
        messages.warning(request, "You cannot go back to previous questions once they are answered.")
        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={max_answered_question + 1}")
    
    # Make sure the question number is valid
    if current_question_num > questions.count():
        # All questions have been answered, complete the quiz
        attempt.end_time = timezone.now()
        attempt.completed = True
        attempt.status = 'completed'
        attempt.score = attempt.calculate_score()
        attempt.result = attempt.determine_result()
        
        # Apply late penalty if submission is late (only for regular quizzes)
        if not quiz.is_placement_test:
            try:
                availability_status = quiz.get_availability_status()
                if availability_status.get('is_late') and hasattr(quiz, 'calculate_final_score_with_penalty'):
                    penalized_score = quiz.calculate_final_score_with_penalty(attempt.score, attempt.end_time)
                    attempt.score = penalized_score
            except Exception as e:
                logger.error(f"Error applying late penalty: {e}")
        
        attempt.save()
        
        # For placement tests, show completion message
        if quiz.is_placement_test:
            messages.success(request, "Placement test completed! Processing your results...")
        
        return redirect('quiz_results', attempt_id=attempt.id)
    
    # Get the current question
    try:
        current_question = questions[current_question_num - 1]
    except IndexError:
        messages.error(request, "Invalid question number.")
        return redirect('take_quiz', attempt_id=attempt.id)
    
    # Check if this question has already been answered
    existing_answer = QuizAnswer.objects.filter(
        quiz_attempt=attempt,
        question=current_question
    ).first()
    
    if existing_answer:
        # Redirect to the next unanswered question
        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num + 1}")
    
    # Get the start time for this question
    # We'll store this in the session to track per-question time
    session_key = f'question_start_time_{attempt.id}_{current_question.id}'
    if session_key not in request.session:
        request.session[session_key] = timezone.now().timestamp()
    
    # Process form submission
    if request.method == 'POST':
        # FIXED: Only check deadline for regular quizzes, not placement tests
        if not quiz.is_placement_test:
            try:
                # Check deadline again before processing submission
                current_availability = quiz.get_availability_status()
                if not current_availability['can_attempt'] and not attempt.completed:
                    messages.error(request, "Quiz deadline has passed during your attempt. Your current progress has been saved.")
                    # Auto-complete with current progress
                    attempt.end_time = timezone.now()
                    attempt.completed = True
                    attempt.status = 'timed_out'
                    attempt.score = attempt.calculate_score()
                    attempt.result = attempt.determine_result()
                    
                    # Apply late penalty
                    if (current_availability.get('is_late') or current_availability['status'] == 'expired') and hasattr(quiz, 'calculate_final_score_with_penalty'):
                        penalized_score = quiz.calculate_final_score_with_penalty(attempt.score)
                        attempt.score = penalized_score
                    
                    attempt.save()
                    return redirect('quiz_results', attempt_id=attempt.id)
            except Exception as e:
                logger.error(f"Error checking deadline during submission: {e}")
        
        # Calculate time taken on this question
        start_time = request.session.get(session_key, timezone.now().timestamp())
        time_taken = int(timezone.now().timestamp() - start_time)
        
        # Clear the session key
        if session_key in request.session:
            del request.session[session_key]
        
        # Initialize variables
        is_correct = False
        points_earned = 0
        answer = None
        
        try:
            # Process the answer based on question type
            if current_question.question_type == 'multiple_choice':
                # Get the selected choice
                selected_choice_id = request.POST.get('choice')
                
                if selected_choice_id:
                    try:
                        selected_choice = Choice.objects.get(id=selected_choice_id)
                        
                        # Check if correct
                        if selected_choice.is_correct:
                            is_correct = True
                            points_earned = current_question.points
                        
                        # Create the answer
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            selected_choice=selected_choice,
                            is_correct=is_correct,
                            points_earned=points_earned,
                            time_taken=time_taken
                        )
                        logger.debug(f"Created multiple choice answer: correct={is_correct}, points={points_earned}")
                    except Choice.DoesNotExist:
                        messages.error(request, "Invalid choice selected.")
                        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
                else:
                    # No choice selected - create blank answer
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            elif current_question.question_type == 'multi_select':
                # Get the selected choices
                selected_choice_ids = request.POST.getlist('choices')
                
                if selected_choice_ids:
                    try:
                        # Get all correct choices for this question
                        correct_choices = current_question.choices.filter(is_correct=True)
                        selected_choices = Choice.objects.filter(id__in=selected_choice_ids)
                        
                        # Check if correct - must select ALL correct choices and NO incorrect choices
                        correct_choice_ids = set(str(c.id) for c in correct_choices)
                        selected_choice_ids_set = set(selected_choice_ids)
                        
                        # Check if the selected choices exactly match the correct choices
                        if correct_choice_ids == selected_choice_ids_set:
                            is_correct = True
                            points_earned = current_question.points
                        
                        # Create the answer
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            is_correct=is_correct,
                            points_earned=points_earned,
                            time_taken=time_taken
                        )
                        
                        # Add the selected choices to the many-to-many relationship
                        answer.selected_choices.add(*selected_choices)
                        logger.debug(f"Created multi-select answer: correct={is_correct}, choices={len(selected_choices)}")
                    except Exception as e:
                        logger.error(f"Error processing multi-select answer: {e}")
                        messages.error(request, "Error processing your answer.")
                        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
                else:
                    # No choices selected
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            elif current_question.question_type in ['short_answer', 'long_answer']:
                # Get the text answer
                text_answer = request.POST.get('text_answer', '').strip()
                
                # Save the answer - teacher will evaluate later
                answer = QuizAnswer.objects.create(
                    quiz_attempt=attempt,
                    question=current_question,
                    text_answer=text_answer,
                    is_correct=False,  # Default to false, teacher will grade later
                    points_earned=0,   # Default to 0, teacher will assign points later
                    time_taken=time_taken
                )
                logger.debug(f"Created text answer: length={len(text_answer)}")
            
            elif current_question.question_type == 'star_rating':
                # Get the rating
                rating = request.POST.get('rating')
                
                if rating:
                    try:
                        rating_value = int(rating)
                        # Store the rating in the text_answer field
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            text_answer=str(rating_value),
                            is_correct=True,  # Star ratings are always "correct"
                            points_earned=current_question.points,  # Give full points for completing
                            time_taken=time_taken
                        )
                        logger.debug(f"Created star rating answer: rating={rating_value}")
                    except ValueError:
                        # Invalid rating value
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            text_answer="0",
                            is_correct=False,
                            points_earned=0,
                            time_taken=time_taken
                        )
                else:
                    # No rating given
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        text_answer="0",
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            elif current_question.question_type == 'voice_record':
                # Get the voice data and duration
                voice_data = request.POST.get('voice_data')
                duration = request.POST.get('duration', 0)
                
                if voice_data and voice_data.startswith('data:audio'):
                    try:
                        # Remove the data URI prefix to get the base64 content
                        format, base64_data = voice_data.split(';base64,')
                        
                        # Decode the base64 data
                        decoded_data = base64.b64decode(base64_data)
                        
                        # Create a voice recording
                        from quizzes.models import VoiceRecording
                        voice_recording = VoiceRecording.objects.create(
                            question=current_question,
                            student=request.user,
                            duration=int(float(duration)) if duration else 0
                        )
                        
                        # Save the audio file
                        file_name = f"voice_recording_{request.user.id}_{current_question.id}_{int(timezone.now().timestamp())}.wav"
                        voice_recording.recording.save(file_name, ContentFile(decoded_data), save=True)
                        
                        # Create the answer and link it to the voice recording
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            voice_answer=voice_recording,
                            is_correct=False,  # Will be graded later
                            points_earned=0,   # Will be assigned by teacher
                            time_taken=time_taken
                        )
                        logger.debug(f"Created voice recording answer: duration={duration}s")
                    except Exception as e:
                        logger.error(f"Error processing voice recording: {e}")
                        # Create blank answer if voice processing fails
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            is_correct=False,
                            points_earned=0,
                            time_taken=time_taken
                        )
                        messages.warning(request, "Voice recording could not be saved.")
                else:
                    # No voice data provided
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            elif current_question.question_type == 'file_upload':
                # Handle file upload questions
                uploaded_file = request.FILES.get('file')
                
                if uploaded_file:
                    try:
                        # Validate file size (max 10MB)
                        if uploaded_file.size > 10 * 1024 * 1024:
                            messages.error(request, "File size too large. Maximum 10MB allowed.")
                            return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
                        
                        # Create a file answer record
                        from quizzes.models import FileAnswer
                        file_answer = FileAnswer.objects.create(
                            question=current_question,
                            student=request.user,
                            file=uploaded_file,
                            file_type=uploaded_file.content_type
                        )
                        
                        # Create the answer and link it to the file
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            file_answer=file_answer,
                            is_correct=False,  # Default to false, teacher will grade later
                            points_earned=0,   # Default to 0, teacher will assign points later
                            time_taken=time_taken
                        )
                        logger.debug(f"Created file upload answer: {uploaded_file.name}")
                    except Exception as e:
                        logger.error(f"Error processing file upload: {e}")
                        messages.error(request, "Error uploading file.")
                        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
                else:
                    # No file uploaded
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            elif current_question.question_type == 'true_false':
                # Handle true/false questions similar to multiple choice
                selected_choice_id = request.POST.get('choice')
                
                if selected_choice_id:
                    try:
                        selected_choice = Choice.objects.get(id=selected_choice_id)
                        
                        # Check if correct
                        if selected_choice.is_correct:
                            is_correct = True
                            points_earned = current_question.points
                        
                        # Create the answer
                        answer = QuizAnswer.objects.create(
                            quiz_attempt=attempt,
                            question=current_question,
                            selected_choice=selected_choice,
                            is_correct=is_correct,
                            points_earned=points_earned,
                            time_taken=time_taken
                        )
                        logger.debug(f"Created true/false answer: correct={is_correct}")
                    except Choice.DoesNotExist:
                        messages.error(request, "Invalid choice selected.")
                        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
                else:
                    # No choice selected
                    answer = QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=time_taken
                    )
            
            else:
                # Handle unknown question types
                logger.warning(f"Unknown question type: {current_question.question_type}")
                answer = QuizAnswer.objects.create(
                    quiz_attempt=attempt,
                    question=current_question,
                    is_correct=False,
                    points_earned=0,
                    time_taken=time_taken
                )
        
        except Exception as e:
            logger.error(f"Error processing answer: {e}")
            messages.error(request, "Error saving your answer. Please try again.")
            return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={current_question_num}")
        
        # Redirect to the next question
        next_question = current_question_num + 1
        
        if next_question <= questions.count():
            return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={next_question}")
        else:
            # Complete the quiz if this was the last question
            attempt.end_time = timezone.now()
            attempt.completed = True
            attempt.status = 'completed'
            attempt.score = attempt.calculate_score()
            attempt.result = attempt.determine_result()
            
            # Apply late penalty if submission is late (only for regular quizzes)
            if not quiz.is_placement_test:
                try:
                    final_availability = quiz.get_availability_status()
                    if final_availability.get('is_late') and hasattr(quiz, 'calculate_final_score_with_penalty'):
                        penalized_score = quiz.calculate_final_score_with_penalty(attempt.score, attempt.end_time)
                        attempt.score = penalized_score
                        messages.info(request, f"Quiz completed with {final_availability.get('penalty', 0)}% late penalty applied.")
                except Exception as e:
                    logger.error(f"Error applying final late penalty: {e}")
            
            attempt.save()
            
            if quiz.is_placement_test:
                messages.success(request, "Placement test completed! Processing your results...")
            
            return redirect('quiz_results', attempt_id=attempt.id)
    
    # Prepare the context for the template
    choices = None
    if current_question.question_type in ['multiple_choice', 'true_false', 'dropdown', 'multi_select']:
        choices = current_question.choices.all()
    
    # Calculate progress
    progress_percentage = int((current_question_num / questions.count()) * 100)
    
    # FIXED: Calculate remaining time - placement tests have no time limits
    remaining_time = None
    deadline_warning = False
    time_until_deadline = None
    availability_status = {}
    
    if not quiz.is_placement_test:
        try:
            # Calculate remaining time considering both question time limit and quiz deadline
            question_time_limit = getattr(current_question, 'time_limit', None)  # This is in seconds
            
            # Calculate time until quiz deadline
            deadline_time_limit = None
            if hasattr(quiz, 'available_until') and quiz.available_until:
                time_until_deadline = (quiz.available_until - timezone.now()).total_seconds()
                deadline_time_limit = max(0, time_until_deadline)
            
            # Use the shorter of the two time limits
            if question_time_limit and deadline_time_limit:
                remaining_time = min(question_time_limit, deadline_time_limit)
            elif question_time_limit:
                remaining_time = question_time_limit
            elif deadline_time_limit:
                remaining_time = deadline_time_limit
            
            # If we've already started this question, calculate the remaining time
            if session_key in request.session:
                elapsed_time = int(timezone.now().timestamp() - request.session[session_key])
                
                if question_time_limit:
                    question_remaining = max(0, question_time_limit - elapsed_time)
                else:
                    question_remaining = None
                
                # Recalculate with elapsed time
                if question_remaining is not None and deadline_time_limit is not None:
                    remaining_time = min(question_remaining, deadline_time_limit)
                elif question_remaining is not None:
                    remaining_time = question_remaining
                elif deadline_time_limit is not None:
                    remaining_time = deadline_time_limit
                
                # If time is up for this question, auto-submit with no answer
                if question_time_limit and elapsed_time >= question_time_limit:
                    # Create a blank answer
                    QuizAnswer.objects.create(
                        quiz_attempt=attempt,
                        question=current_question,
                        is_correct=False,
                        points_earned=0,
                        time_taken=question_time_limit
                    )
                    
                    # Clear the session key
                    del request.session[session_key]
                    
                    # Show message and redirect to next question
                    messages.warning(request, "Time's up for this question! Moving to the next question.")
                    next_question = current_question_num + 1
                    
                    if next_question <= questions.count():
                        return redirect(f"{reverse('take_quiz', args=[attempt.id])}?question={next_question}")
                    else:
                        # Complete the quiz if this was the last question
                        attempt.end_time = timezone.now()
                        attempt.completed = True
                        attempt.status = 'completed'
                        attempt.score = attempt.calculate_score()
                        attempt.result = attempt.determine_result()
                        
                        # Apply late penalty if applicable
                        try:
                            final_availability = quiz.get_availability_status()
                            if final_availability.get('is_late') and hasattr(quiz, 'calculate_final_score_with_penalty'):
                                penalized_score = quiz.calculate_final_score_with_penalty(attempt.score, attempt.end_time)
                                attempt.score = penalized_score
                        except Exception as e:
                            logger.error(f"Error applying penalty on timeout: {e}")
                        
                        attempt.save()
                        
                        return redirect('quiz_results', attempt_id=attempt.id)
            
            # Set deadline warning
            deadline_warning = deadline_time_limit and deadline_time_limit < 1800  # 30 minutes
            
            # Get availability status for context
            availability_status = quiz.get_availability_status()
        
        except Exception as e:
            logger.error(f"Error calculating time limits: {e}")
            # Continue without time limits if calculation fails
            pass
    
    # Prepare context for voice recording questions
    existing_recording = None
    if current_question.question_type == 'voice_record':
        try:
            from quizzes.models import VoiceRecording
            # Check if there's a previous recording (for previewing)
            existing_voice_recording = VoiceRecording.objects.filter(
                question=current_question,
                student=request.user
            ).first()
            
            if existing_voice_recording:
                existing_recording = existing_voice_recording.recording
        except Exception as e:
            logger.error(f"Error loading existing voice recording: {e}")
    
    # Choose the appropriate template based on question type
    context = {
        'attempt': attempt,
        'quiz': quiz,
        'question': current_question,
        'question_number': current_question_num,
        'total_questions': questions.count(),
        'progress_percentage': progress_percentage,
        'choices': choices,
        'time_limit': remaining_time,
        'existing_recording': existing_recording,
        
        # Deadline-related context (only for regular quizzes)
        'availability_status': availability_status,
        'is_late_submission': availability_status.get('is_late', False) if not quiz.is_placement_test else False,
        'penalty_percent': availability_status.get('penalty', 0) if not quiz.is_placement_test else 0,
        'deadline_warning': deadline_warning,
        'time_until_deadline': time_until_deadline,
        
        # Placement test specific context
        'is_placement_test': quiz.is_placement_test,
    }
    
    # Select the template based on question type
    template_mapping = {
        'multiple_choice': 'quizzes/take_quiz.html',
        'true_false': 'quizzes/take_quiz.html',
        'multi_select': 'quizzes/take_quiz_multi_select.html',
        'short_answer': 'quizzes/take_quiz_short_answer.html',
        'long_answer': 'quizzes/take_quiz_long_answer.html',
        'star_rating': 'quizzes/take_quiz_star_rating.html',
        'file_upload': 'quizzes/take_quiz_file.html',
        'voice_record': 'quizzes/take_quiz_voice.html',
    }
    
    template_name = template_mapping.get(
        current_question.question_type, 
        'quizzes/take_quiz_generic.html'
    )
    
    return render(request, template_name, context)

@login_required
def update_timer(request, attempt_id):
    """AJAX endpoint to update timer for a quiz attempt"""
    if request.method == 'POST':
        try:
            # Get the attempt using both field patterns
            attempt = get_quiz_attempt(attempt_id, request.user)
            if not attempt:
                return JsonResponse({'success': False, 'error': 'Quiz attempt not found'})
                
            # Only update if not completed
            is_completed = attempt.completed or attempt.status == 'completed'
            if is_completed:
                return JsonResponse({'success': False, 'error': 'Quiz already completed'})
                
            # Check for time limit
            if attempt.quiz.time_limit:
                elapsed_time = timezone.now() - attempt.start_time
                total_seconds = attempt.quiz.time_limit * 60  # Convert minutes to seconds
                remaining_seconds = total_seconds - elapsed_time.total_seconds()
                
                if remaining_seconds <= 0:
                    # Time's up
                    attempt.status = 'timed_out'
                    attempt.completed = True
                    attempt.end_time = timezone.now()
                    attempt.save()
                    
                    return JsonResponse({
                        'success': True, 
                        'timed_out': True,
                        'redirect_url': reverse('quiz_results', args=[attempt.id])
                    })
                
                return JsonResponse({
                    'success': True,
                    'remaining_seconds': int(remaining_seconds)
                })
            
            return JsonResponse({'success': True})
        except Exception as e:
            logger.error(f"Error updating timer: {str(e)}")
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})

@login_required
def get_timer(request, attempt_id):
    """AJAX endpoint to get timer for a quiz attempt"""
    if request.method == 'GET':
        try:
            # Get the attempt using both field patterns
            attempt = get_quiz_attempt(attempt_id, request.user)
            if not attempt:
                return JsonResponse({'success': False, 'error': 'Quiz attempt not found'})
                
            # Only update if not completed
            is_completed = attempt.completed or attempt.status == 'completed'
            if is_completed:
                return JsonResponse({'success': False, 'error': 'Quiz already completed'})
                
            # Check for time limit
            if attempt.quiz.time_limit:
                elapsed_time = timezone.now() - attempt.start_time
                total_seconds = attempt.quiz.time_limit * 60  # Convert minutes to seconds
                remaining_seconds = total_seconds - elapsed_time.total_seconds()
                
                if remaining_seconds <= 0:
                    # Time's up
                    attempt.status = 'timed_out'
                    attempt.completed = True
                    attempt.end_time = timezone.now()
                    attempt.save()
                    
                    return JsonResponse({
                        'success': True, 
                        'timed_out': True,
                        'redirect_url': reverse('quiz_results', args=[attempt.id])
                    })
                
                return JsonResponse({
                    'success': True,
                    'remaining_seconds': int(remaining_seconds)
                })
            
            return JsonResponse({'success': True})
        except Exception as e:
            logger.error(f"Error getting timer: {str(e)}")
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})
