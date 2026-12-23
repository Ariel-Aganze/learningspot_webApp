"""quizzes.views: results views."""
from ._common import (  # noqa: F401
    QuizAttempt,
    StudentProfile,
    Sum,
    get_object_or_404,
    get_quiz_questions,
    logger,
    logging,
    login_required,
    messages,
    redirect,
    render,
    timedelta,
    timezone,
)

@login_required
def quiz_results(request, attempt_id):
    """View to show quiz results after completion"""
    import logging
    from django.db.models import Sum
    from django.utils import timezone
    from datetime import timedelta
    
    logger = logging.getLogger(__name__)
    logger.debug(f"Accessing quiz_results for attempt_id: {attempt_id}")
    
    try:
        # Check if the user is a teacher or admin
        is_teacher_admin = request.user.user_type == 'teacher' or request.user.is_staff or request.user.is_superuser
        
        if is_teacher_admin:
            # Teachers and admins can view any attempt
            attempt = get_object_or_404(QuizAttempt, id=attempt_id)
            
            # Check if teacher is assigned to the student who made this attempt
            if request.user.user_type == 'teacher' and not request.user.is_staff:
                try:
                    from accounts.models import StudentProfile
                    from accounts.teaching import teaches
                    if not teaches(request.user, attempt.student, attempt.quiz.course):
                        messages.error(request, "You don't have permission to view this student's quiz results.")
                        return redirect('quiz_list')
                except Exception as e:
                    logger.error(f"Error checking teacher assignment: {e}")
                    messages.error(request, "Error checking permissions.")
                    return redirect('quiz_list')
        else:
            # Regular students can only view their own attempts
            attempt = get_object_or_404(QuizAttempt, id=attempt_id, student=request.user)
        
        if not attempt:
            messages.error(request, "Quiz attempt not found.")
            if is_teacher_admin:
                return redirect('quiz_list')
            else:
                return redirect('student_quiz_list')
            
        logger.debug(f"Found attempt for quiz: {attempt.quiz.title}, is_placement_test: {attempt.quiz.is_placement_test}")
        quiz = attempt.quiz
        
        # If quiz is not completed yet, redirect to continue (only for the student who owns the attempt)
        is_completed = attempt.completed or attempt.status == 'completed'
        if not is_completed and request.user == attempt.student:
            logger.debug("Attempt not completed, redirecting to take_quiz")
            messages.info(request, f"Please complete your {'placement test' if quiz.is_placement_test else 'quiz'} first.")
            return redirect('take_quiz', attempt_id=attempt.id)
        
        # Ensure both status and completed flags are set correctly
        if is_completed and (attempt.status != 'completed' or not attempt.completed):
            attempt.status = 'completed'
            attempt.completed = True
            attempt.save()
            logger.debug("Updated attempt status to completed")
        
        # Get all answers for this attempt
        answers = attempt.get_answers()
        logger.debug(f"Found {answers.count()} answers for attempt")
        
        # Calculate statistics for the results page
        total_questions = answers.count()
        correct_answers = answers.filter(is_correct=True).count()
        
        # Calculate points
        points_earned = answers.aggregate(total=Sum('points_earned'))['total'] or 0
        total_possible = quiz.get_total_points()
        
        if total_questions > 0:
            accuracy_percentage = int((correct_answers / total_questions) * 100)
        else:
            accuracy_percentage = 0
        
        # Update attempt score if not already calculated
        if not attempt.score or attempt.score == 0:
            attempt.score = accuracy_percentage
            attempt.save()
        
        # For placement tests, show the detailed score breakdown and handle level assignment
        beginner_percentage = 0
        intermediate_percentage = 0
        advanced_percentage = 0
        new_level = None
        subscription = None
        
        if quiz.is_placement_test and is_completed and request.user == attempt.student:
            try:
                logger.debug(f"Processing placement test completion for {request.user.username}")
                
                # Calculate percentages for each level and determine new level
                if accuracy_percentage < 40:
                    new_level = 'beginner'
                    beginner_percentage = 100
                elif accuracy_percentage < 75:
                    new_level = 'intermediate'
                    beginner_percentage = 100
                    intermediate_percentage = accuracy_percentage
                else:
                    new_level = 'advanced'
                    beginner_percentage = 100
                    intermediate_percentage = 100
                    advanced_percentage = (accuracy_percentage - 75) * 4  # Scale to 100
                
                logger.debug(f"Determined level: {new_level} based on score: {accuracy_percentage}%")
                
                # Update the student's proficiency level in their profile
                from accounts.models import StudentProfile
                student_profile, created = StudentProfile.objects.get_or_create(user=request.user)
                old_level = student_profile.proficiency_level
                
                # Update the attempt result first
                attempt.result = new_level
                attempt.save()
                
                # Only proceed with updates if level actually changed or is being set for first time
                level_changed = (old_level != new_level)
                is_first_completion = (old_level is None or old_level == '')
                
                if level_changed or is_first_completion:
                    # Update student profile
                    student_profile.proficiency_level = new_level
                    student_profile.save()
                    logger.debug(f"Updated student proficiency level from '{old_level}' to '{new_level}'")
                    
                    # Create/update monthly subscription after placement test completion
                    subscription_created = False
                    subscription_error = None
                    
                    try:
                        # Try to import subscription utilities
                        from subscriptions.utils import create_subscription_after_placement_test
                        
                        # Create or update subscription
                        subscription = create_subscription_after_placement_test(
                            student=request.user,
                            course=quiz.course,
                            proficiency_level=new_level
                        )
                        
                        if subscription:
                            # Check if this is a new subscription or level update
                            was_existing = subscription.created_at < (timezone.now() - timedelta(seconds=30))
                            
                            if not subscription.is_organization_student and not subscription.requires_payment():
                                # Course without a monthly fee - straight in
                                messages.success(request, 
                                    f"🎉 Congratulations! You've been placed at {new_level.title()} level. "
                                    f"This course has no monthly fee, so you can start learning right away."
                                )
                            elif subscription.is_organization_student:
                                # Organization student - free access
                                messages.success(request, 
                                    f"🎉 Congratulations! You've been placed at {new_level.title()} level. "
                                    f"As an organization member, you have free access to all course content. "
                                    f"You can start learning immediately!"
                                )
                                logger.debug(f"✅ Organization student - free access granted for {request.user.username}")
                            else:
                                # Regular student - needs to pay
                                if was_existing and level_changed and not is_first_completion:
                                    messages.success(request, 
                                        f"🎉 Level updated to {new_level.title()}! "
                                        f"Your subscription has been updated to RWF {subscription.monthly_price:,.0f}/month. "
                                        f"<a href='/subscriptions/payment/{subscription.id}/' class='alert-link fw-bold'>Make payment</a> to continue accessing content."
                                    )
                                else:
                                    messages.success(request, 
                                        f"🎉 Congratulations! You've been placed at {new_level.title()} level. "
                                        f"Monthly subscription fee: RWF {subscription.monthly_price:,.0f}. "
                                    )
                                    subscription_created = True
                                
                                logger.debug(f"✅ Subscription {'created' if subscription_created else 'updated'} for {request.user.username} - {new_level} level")
                        
                    except ImportError:
                        subscription_error = "Subscription module not available"
                        logger.warning("Subscription utils not available - placement test completed without subscription creation")
                        messages.info(request, 
                            f"🎉 Congratulations! You've been placed at {new_level.title()} level. "
                            f"Please contact support to set up your subscription."
                        )
                    except Exception as e:
                        subscription_error = str(e)
                        logger.error(f"❌ Failed to create/update subscription: {e}")
                        messages.warning(request, 
                            "Your test results have been saved, but there was an issue setting up your subscription. "
                            "Please contact support."
                        )
                    
                    # Send placement test completion notifications
                    logger.debug(f"Sending placement test notifications for level: {old_level} -> {new_level}")
                    
                    notifications_sent = {
                        'student': False,
                        'admin': False,
                        'teacher': False
                    }
                    
                    # 1. Send notification to student about their level and monthly price
                    try:
                        from notifications.student_notifications import placement_test_results_notification
                        from django.conf import settings
                        
                        if hasattr(settings, 'SITE_URL') and settings.SITE_URL:
                            placement_test_results_notification(request.user, attempt)
                            notifications_sent['student'] = True
                            logger.debug(f"✅ Sent placement test results notification to student: {request.user.email}")
                        else:
                            logger.warning("SITE_URL not configured - cannot send student notification")
                            
                    except ImportError as e:
                        logger.error(f"❌ Failed to import student notification module: {e}")
                    except Exception as e:
                        logger.error(f"❌ Failed to send student placement test notification: {e}")
                    
                    # 2. Send notification to admin about placement test completion
                    try:
                        from notifications.admin_notifications import placement_test_completion_notification
                        from django.conf import settings
                        
                        if hasattr(settings, 'SITE_URL') and settings.SITE_URL:
                            # Check if ADMINS is configured
                            if hasattr(settings, 'ADMINS') and settings.ADMINS:
                                placement_test_completion_notification(request.user, attempt)
                                notifications_sent['admin'] = True
                                logger.debug(f"✅ Sent placement test completion notification to admin")
                            else:
                                logger.warning("No ADMINS configured in settings - cannot send admin notification")
                        else:
                            logger.warning("SITE_URL not configured - cannot send admin notification")
                            
                    except ImportError as e:
                        logger.error(f"❌ Failed to import admin notification module: {e}")
                    except Exception as e:
                        logger.error(f"❌ Failed to send admin placement test notification: {e}")
                    
                    # 3. Send notification to assigned teacher (if any)
                    try:
                        from accounts.teaching import teacher_for
                        placement_teacher = teacher_for(request.user, attempt.quiz.course)
                        if placement_teacher:
                            from notifications.teacher_notifications import placement_test_results_teacher_notification
                            from django.conf import settings
                            
                            if hasattr(settings, 'SITE_URL') and settings.SITE_URL:
                                placement_test_results_teacher_notification(request.user, attempt)
                                notifications_sent['teacher'] = True
                                logger.debug(f"✅ Sent placement test results notification to teacher: {placement_teacher.email}")
                            else:
                                logger.warning("SITE_URL not configured - cannot send teacher notification")
                        else:
                            logger.debug("No assigned teacher found - skipping teacher notification")
                            
                    except ImportError as e:
                        logger.error(f"❌ Failed to import teacher notification module: {e}")
                    except Exception as e:
                        logger.error(f"❌ Failed to send teacher placement test notification: {e}")
                    
                    # 4. Send level advancement notification if level changed (not first time)
                    if level_changed and not is_first_completion and subscription:
                        try:
                            from subscriptions.notifications import send_level_advancement_notice
                            send_level_advancement_notice(subscription, old_level, new_level)
                            logger.debug(f"✅ Sent level advancement notice for {old_level} -> {new_level}")
                        except ImportError:
                            logger.warning("Level advancement notifications not available")
                        except Exception as e:
                            logger.error(f"❌ Failed to send level advancement notice: {e}")
                    
                    logger.debug(f"Notifications sent: {notifications_sent}")
                else:
                    logger.debug(f"No level change detected: old='{old_level}', new='{new_level}' - skipping notifications")
                    
            except Exception as e:
                logger.error(f"Error processing placement test completion: {str(e)}", exc_info=True)
                messages.error(request, "There was an error processing your placement test results. Please contact support.")
        
        # Get course level and price information for display
        monthly_price = 0
        course_level = None
        if quiz.is_placement_test and new_level:
            monthly_price = quiz.course.get_level_price(new_level) or 0
            course_level = quiz.course.levels.filter(level=new_level).first()
            if monthly_price == 0:
                logger.warning(f"No price configured for {quiz.course.title} - {new_level}")
        
        # Get detailed answer information for display
        detailed_answers = []
        for answer in answers:
            answer_detail = {
                'question': answer.question,
                'answer': answer,
                'is_correct': answer.is_correct,
                'points_earned': answer.points_earned,
                'time_taken': answer.time_taken,
            }
            
            # Add specific answer content based on question type
            if answer.question.question_type == 'multiple_choice' or answer.question.question_type == 'true_false':
                answer_detail['selected_choice'] = answer.selected_choice
                answer_detail['correct_choices'] = answer.question.choices.filter(is_correct=True)
            elif answer.question.question_type == 'multi_select':
                answer_detail['selected_choices'] = answer.selected_choices.all()
                answer_detail['correct_choices'] = answer.question.choices.filter(is_correct=True)
            elif answer.question.question_type in ['short_answer', 'long_answer']:
                answer_detail['text_answer'] = answer.text_answer
            elif answer.question.question_type == 'star_rating':
                answer_detail['rating'] = answer.text_answer
            elif answer.question.question_type == 'voice_record':
                answer_detail['voice_answer'] = answer.voice_answer
            elif answer.question.question_type == 'file_upload':
                answer_detail['file_answer'] = answer.file_answer
            
            detailed_answers.append(answer_detail)
        
        # Calculate time taken for the entire quiz
        time_taken = None
        if attempt.end_time and attempt.start_time:
            time_delta = attempt.end_time - attempt.start_time
            hours = time_delta.seconds // 3600
            minutes = (time_delta.seconds % 3600) // 60
            seconds = time_delta.seconds % 60
            
            if hours > 0:
                time_taken = f"{hours}h {minutes}m {seconds}s"
            elif minutes > 0:
                time_taken = f"{minutes}m {seconds}s"
            else:
                time_taken = f"{seconds}s"
        
        # Get performance statistics
        performance_stats = {
            'total_questions': total_questions,
            'correct_answers': correct_answers,
            'incorrect_answers': total_questions - correct_answers,
            'accuracy_percentage': accuracy_percentage,
            'points_earned': points_earned,
            'total_possible': total_possible,
            'score_percentage': int((points_earned / total_possible * 100)) if total_possible > 0 else 0,
            'time_taken': time_taken,
        }
        
        # Determine grade/result
        grade = attempt.get_grade() if hasattr(attempt, 'get_grade') else 'Completed'
        
        context = {
            'attempt': attempt,
            'quiz': quiz,
            'answers': answers,
            'detailed_answers': detailed_answers,
            'performance_stats': performance_stats,
            'total_questions': total_questions,
            'correct_answers': correct_answers,
            'accuracy_percentage': accuracy_percentage,
            'points_earned': points_earned,
            'total_possible': total_possible,
            'grade': grade,
            'time_taken': time_taken,
            
            # Placement test specific context
            'is_placement_test': quiz.is_placement_test,
            'beginner_percentage': beginner_percentage,
            'intermediate_percentage': intermediate_percentage,
            'advanced_percentage': advanced_percentage,
            'proficiency_level': new_level,
            'monthly_price': monthly_price,
            'course_level': course_level,
            'subscription': subscription,
            
            # View context
            'is_teacher_view': is_teacher_admin,
            'can_retake': getattr(quiz, 'allow_retakes', False) and not quiz.is_placement_test,
        }
        
        logger.debug(f"Rendering quiz results with context: accuracy={accuracy_percentage}%, level={new_level}")
        
        return render(request, 'quizzes/quiz_results.html', context)
        
    except Exception as e:
        logger.error(f"Critical error in quiz_results: {str(e)}", exc_info=True)
        messages.error(request, f"There was an error loading your quiz results. Please contact support.")
        
        # Try to at least show a basic result page without the detailed information
        try:
            if 'attempt' in locals() and attempt:
                basic_context = {
                    'attempt': attempt,
                    'quiz': getattr(attempt, 'quiz', None),
                    'answers': [],
                    'detailed_answers': [],
                    'performance_stats': {
                        'total_questions': 0,
                        'correct_answers': 0,
                        'accuracy_percentage': 0,
                        'points_earned': 0,
                        'total_possible': 0,
                        'score_percentage': 0,
                    },
                    'total_questions': 0,
                    'correct_answers': 0,
                    'accuracy_percentage': 0,
                    'points_earned': 0,
                    'total_possible': 0,
                    'grade': 'Error',
                    'is_placement_test': getattr(attempt, 'quiz', None) and getattr(attempt.quiz, 'is_placement_test', False),
                    'error_message': f"Could not load complete quiz data: {str(e)}",
                    'is_teacher_view': is_teacher_admin if 'is_teacher_admin' in locals() else False,
                    'can_retake': False,
                }
                return render(request, 'quizzes/quiz_results.html', basic_context)
        except Exception as inner_e:
            logger.error(f"Fallback error in quiz_results: {str(inner_e)}", exc_info=True)
            
        # Final fallback - redirect to appropriate dashboard
        if 'is_teacher_admin' in locals() and is_teacher_admin:
            return redirect('quiz_list')
        else:
            return redirect('student_dashboard')

@login_required
def quiz_review(request, attempt_id):
    """View to review a completed quiz with answers"""
    attempt = get_object_or_404(QuizAttempt, id=attempt_id, student=request.user)
    quiz = attempt.quiz
    
    # Only allow reviewing completed quizzes
    is_completed = attempt.completed or attempt.status == 'completed'
    if not is_completed:
        messages.error(request, "You can only review completed quizzes.")
        return redirect('student_quiz_list')
    
    # Get all answers for this attempt
    answers = attempt.get_answers().select_related(
        'question', 'selected_choice', 'quiz_question', 'file_answer', 'voice_answer'
    ).prefetch_related('selected_choices')
    
    # Get all questions for this quiz
    questions = get_quiz_questions(quiz)
    
    # Create a dictionary of answers keyed by question id
    answer_dict = {}
    for answer in answers:
        question_id = answer.question_id if answer.question_id else (
            answer.quiz_question.question_id if answer.quiz_question else None
        )
        if question_id:
            answer_dict[question_id] = answer
    
    # Build a list of questions with their answers directly attached
    question_answers = []
    for question in questions:
        question_answers.append({
            'question': question,
            'answer': answer_dict.get(question.id)
        })
    
    return render(request, 'quizzes/quiz_review.html', {
        'attempt': attempt,
        'quiz': quiz,
        'question_answers': question_answers
    })
