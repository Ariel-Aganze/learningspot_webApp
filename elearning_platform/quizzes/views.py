from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.db.models import Sum, Avg, Count, F, Q, Max, Min
from django.db import transaction
from django.urls import reverse
import json
import logging
from datetime import timedelta
from django.urls import reverse
from django.forms import inlineformset_factory

logger = logging.getLogger(__name__)

from .models import (
    Quiz, Question, Choice, QuizAttempt, QuizAnswer, QuizQuestion,
    TextAnswer, FileAnswer, VoiceRecording
)
from .forms import (
    QuickQuizDeadlineForm, QuizForm, QuestionForm, QuestionFormSet, ChoiceForm, ChoiceFormSet,
    QuizAnswerForm, TextAnswerForm, FileAnswerForm, VoiceRecordingForm
)
from courses.models import Course, ContentView
from accounts.models import PaymentProof, StudentProfile, CourseApproval

# Helper Functions
def get_quiz_questions(quiz):
    """
    Helper function to get all questions for a quiz,
    checking both direct and indirect relationships
    """
    # First try direct relationship
    direct_questions = quiz.questions.all().order_by('order')
    
    # If no direct questions, try through QuizQuestion
    if not direct_questions.exists():
        indirect_questions = Question.objects.filter(
            quizquestion__quiz=quiz
        ).order_by('quizquestion__order')
        return indirect_questions
    
    return direct_questions

def get_quiz_attempt(attempt_id, user):
    """
    Helper function to get quiz attempt,
    checking both student and user fields
    """
    try:
        # First try with student field
        return QuizAttempt.objects.get(id=attempt_id, student=user)
    except Exception:
        # Then try with user field
        try:
            return QuizAttempt.objects.get(id=attempt_id, user=user)
        except Exception:
            return None

def process_quiz_answer_form(form, attempt, question):
    """Helper function to process quiz answer form with field compatibility"""
    answer = form.save(commit=False)
    
    # Set both field patterns for maximum compatibility
    answer.quiz_attempt = attempt
    answer.attempt = attempt
    answer.question = question
    
    # If QuizQuestion exists, set it too
    quiz_question = QuizQuestion.objects.filter(quiz=attempt.quiz, question=question).first()
    if quiz_question:
        answer.quiz_question = quiz_question
    
    answer.save()
    return answer

def is_admin(user):
    return user.is_staff or user.is_superuser

def is_teacher_or_admin(user):
    return user.user_type == 'teacher' or user.is_staff or user.is_superuser

# Quiz Management Views (Teacher/Admin)
@login_required
@user_passes_test(is_teacher_or_admin)
def quiz_list(request):
    """View to list all quizzes for a teacher"""
    quizzes = Quiz.objects.all().order_by('-created_at')
    
    return render(request, 'quizzes/quiz_list.html', {
        'quizzes': quizzes
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def create_quiz(request):
    """View to create a new quiz with email notifications"""
    if request.method == 'POST':
        quiz_form = QuizForm(request.POST)
        
        if quiz_form.is_valid():
            quiz = quiz_form.save(commit=False)
            quiz.created_by = request.user  # Add this field if it doesn't exist
            quiz.save()
            
            # Send notifications to students enrolled in the course
            if quiz.course:
                # Import the notification function
                from notifications.student_notifications import new_quiz_notification
                from accounts.models import PaymentProof
                
                # Get all students enrolled in this course (approved payments)
                approved_payments = PaymentProof.objects.filter(
                    course=quiz.course,
                    status='approved'
                ).select_related('user')
                
                notification_count = 0
                for payment in approved_payments:
                    student = payment.user
                    # Only notify active students
                    if student.user_type == 'student' and student.is_active:
                        try:
                            new_quiz_notification(quiz, student)
                            notification_count += 1
                        except Exception as e:
                            # Log the error but continue sending to other students
                            print(f"Failed to send quiz notification to {student.email}: {str(e)}")
                
                # Success message with notification count
                if notification_count > 0:
                    messages.success(
                        request, 
                        f"Quiz '{quiz.title}' created successfully! "
                        f"Email notifications sent to {notification_count} student(s). "
                        "Now add questions."
                    )
                else:
                    messages.success(
                        request, 
                        f"Quiz '{quiz.title}' created successfully. Now add questions."
                    )
            else:
                messages.success(
                    request, 
                    f"Quiz '{quiz.title}' created successfully. Now add questions."
                )
            
            # Redirect to add questions
            return redirect('edit_quiz_questions', quiz_id=quiz.id)
    else:
        quiz_form = QuizForm()
    
    return render(request, 'quizzes/create_quiz.html', {
        'quiz_form': quiz_form
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def edit_quiz(request, quiz_id):
    """View to edit quiz details"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    if request.method == 'POST':
        form = QuizForm(request.POST, instance=quiz)
        if form.is_valid():
            form.save()
            messages.success(request, f"Quiz '{quiz.title}' updated successfully.")
            return redirect('quiz_detail', quiz_id=quiz.id)
    else:
        form = QuizForm(instance=quiz)
    
    return render(request, 'quizzes/edit_quiz.html', {
        'quiz': quiz,
        'form': form
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def edit_quiz_questions(request, quiz_id):
    """View to edit quiz questions"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Get existing questions from both relationships
    existing_questions = get_quiz_questions(quiz)
    
    # Calculate total points
    total_points = existing_questions.aggregate(total=Sum('points'))['total'] or 0
    max_points = quiz.max_points
    
    if request.method == 'POST':
        formset = QuestionFormSet(request.POST, request.FILES, instance=quiz)
        
        if formset.is_valid():
            # Save formset
            questions = formset.save(commit=False)
            
            # Process each question
            for question in questions:
                question.quiz = quiz
                question.save()
            
            # Handle deleted questions
            for obj in formset.deleted_objects:
                obj.delete()
                
            # Save many-to-many relations
            formset.save_m2m()
            
            messages.success(request, "Questions saved successfully.")
            return redirect('quiz_detail', quiz_id=quiz.id)
        else:
            messages.error(request, "There were errors in the form. Please check below.")
    else:
        formset = QuestionFormSet(instance=quiz)
    
    return render(request, 'quizzes/edit_quiz_questions.html', {
        'quiz': quiz,
        'formset': formset,
        'total_points': total_points,
        'max_points': max_points
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def edit_question_choices(request, question_id):
    """View to edit choices for a question"""
    question = get_object_or_404(Question, id=question_id)
    quiz = question.quiz
    
    # Use the existing ChoiceFormSet from forms.py instead of redefining it here
    
    if request.method == 'POST':
        formset = ChoiceFormSet(request.POST, request.FILES, instance=question)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Choices updated successfully.")
            return redirect('edit_quiz_questions', quiz_id=quiz.id)
    else:
        formset = ChoiceFormSet(instance=question)
    
    return render(request, 'quizzes/edit_question_choices.html', {
        'question': question,
        'quiz': quiz,
        'formset': formset
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def quiz_detail(request, quiz_id):
    """
    Display quiz details and handle quiz taking.
    Teachers/admins can access any quiz without enrollment/payment.
    Students must be enrolled and, for placement tests, have completed payment.
    """
    quiz = get_object_or_404(Quiz, id=quiz_id)
    user = request.user

    # --- Admin/Teacher bypass ---
    if user.user_type in ['teacher', 'admin']:
        bypass_enrollment = True
    else:
        bypass_enrollment = False

    # --- Check enrollment for regular students ---
    if not bypass_enrollment:
        if not hasattr(quiz.course, 'is_user_enrolled') or not quiz.course.is_user_enrolled(user):
            messages.error(request, "You are not enrolled in this course.")
            return redirect('course_detail', slug=quiz.course.slug)

    # --- Placement test payment check for students ---
    if quiz.is_placement_test and not bypass_enrollment:
        try:
            approval = CourseApproval.objects.get(student=user)
            if not approval.is_placement_test_paid:
                messages.warning(request, "Please complete payment before taking the placement test.")
                return redirect('course_detail', slug=quiz.course.slug)
        except CourseApproval.DoesNotExist:
            messages.warning(request, "Please complete payment before taking the placement test.")
            return redirect('course_detail', slug=quiz.course.slug)

    # --- Check if user has already completed this quiz ---
    existing_attempt = QuizAttempt.objects.filter(
        user=user,
        quiz=quiz,
        completed=True
    ).first()

    if existing_attempt:
        if quiz.is_placement_test:
            messages.info(request, "You have already completed this placement test.")
            return redirect('quiz_results', attempt_id=existing_attempt.id)
        elif not getattr(quiz, 'allow_retakes', False):
            messages.info(request, "You have already completed this quiz and retakes are not allowed.")
            return redirect('quiz_results', attempt_id=existing_attempt.id)

    # --- Current time ---
    current_time = timezone.now()

    # --- Deadline check for regular quizzes ---
    if not quiz.is_placement_test and quiz.deadline and current_time > quiz.deadline:
        messages.error(request, f"This quiz deadline has passed on {quiz.deadline.strftime('%B %d, %Y at %I:%M %p')}.")
        return redirect('course_detail', slug=quiz.course.slug)

    # --- Resume incomplete placement test attempt ---
    if quiz.is_placement_test:
        incomplete_attempt = QuizAttempt.objects.filter(
            user=user,
            quiz=quiz,
            completed=False
        ).first()
        if incomplete_attempt:
            messages.info(request, "Resuming your placement test...")
            return redirect('take_quiz', attempt_id=incomplete_attempt.id)

    # --- Quiz start time check for regular quizzes ---
    if not quiz.is_placement_test and quiz.start_time and current_time < quiz.start_time:
        messages.info(request, f"This quiz will be available on {quiz.start_time.strftime('%B %d, %Y at %I:%M %p')}.")
        return redirect('course_detail', slug=quiz.course.slug)

    # --- Render quiz detail ---
    context = {
        'quiz': quiz,
        'existing_attempt': existing_attempt,
        'current_time': current_time,
    }

    return render(request, 'quizzes/quiz_detail.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def delete_quiz(request, quiz_id):
    """View to delete a quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    if request.method == 'POST':
        quiz_title = quiz.title
        quiz.delete()
        messages.success(request, f"Quiz '{quiz_title}' has been deleted.")
        return redirect('quiz_list')
    
    return render(request, 'quizzes/delete_quiz.html', {
        'quiz': quiz
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def quiz_analytics(request, quiz_id):
    """Enhanced view to show detailed analytics for a quiz including individual student results"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Get all completed attempts for this quiz
    completed_attempts = QuizAttempt.objects.filter(
        quiz=quiz
    ).filter(
        Q(completed=True) | Q(status='completed')
    ).select_related('student').order_by('-score', 'student__username')
    
    # Calculate overall statistics
    total_attempts = completed_attempts.count()
    
    if total_attempts > 0:
        avg_score = completed_attempts.aggregate(avg=Avg('score'))['avg'] or 0
        max_score = completed_attempts.aggregate(max=Max('score'))['max'] or 0
        min_score = completed_attempts.aggregate(min=Min('score'))['min'] or 0
        
        # Calculate pass rate
        passing_attempts = completed_attempts.filter(score__gte=quiz.passing_score).count()
        pass_rate = (passing_attempts / total_attempts) * 100 if total_attempts > 0 else 0
    else:
        avg_score = max_score = min_score = pass_rate = 0
    
    # Calculate result distribution
    result_counts = completed_attempts.values('result').annotate(count=Count('id'))
    result_distribution = {item['result']: item['count'] for item in result_counts if item['result']}
    
    # Get quiz questions
    questions = get_quiz_questions(quiz)
    
    # Calculate question statistics
    question_stats = []
    for question in questions:
        # Get all answers for this question from completed attempts
        answers = QuizAnswer.objects.filter(
            Q(quiz_attempt__in=completed_attempts) | Q(attempt__in=completed_attempts)
        ).filter(
            Q(question=question) | Q(quiz_question__question=question)
        )
        
        total_answers = answers.count()
        correct_answers = answers.filter(is_correct=True).count()
        
        if total_answers > 0:
            correct_percentage = (correct_answers / total_answers) * 100
        else:
            correct_percentage = 0
            
        question_stats.append({
            'question': question,
            'total_answers': total_answers,
            'correct_answers': correct_answers,
            'incorrect_answers': total_answers - correct_answers,
            'correct_percentage': correct_percentage
        })
    
    # Sort question stats by correct percentage (lowest first - most difficult questions)
    question_stats.sort(key=lambda x: x['correct_percentage'])
    
    # Prepare detailed student results
    student_results = []
    for attempt in completed_attempts:
        # Get all answers for this attempt
        student_answers = QuizAnswer.objects.filter(
            Q(quiz_attempt=attempt) | Q(attempt=attempt)
        ).select_related('question', 'quiz_question__question')
        
        # Organize answers by question
        answers_by_question = {}
        for answer in student_answers:
            question = answer.get_question()  # Use the helper method from the model
            if question:
                answers_by_question[question.id] = {
                    'answer': answer,
                    'question': question,
                    'is_correct': answer.is_correct,
                    'points_earned': answer.points_earned,
                    'selected_choice': answer.selected_choice,
                    'text_answer': answer.text_answer,
                    'file_answer': answer.file_answer,
                    'voice_answer': answer.voice_answer
                }
        
        # Calculate question-level performance for this student
        correct_questions = []
        incorrect_questions = []
        unanswered_questions = []
        
        for question in questions:
            if question.id in answers_by_question:
                answer_data = answers_by_question[question.id]
                if answer_data['is_correct']:
                    correct_questions.append({
                        'question': question,
                        'answer_data': answer_data
                    })
                else:
                    incorrect_questions.append({
                        'question': question,
                        'answer_data': answer_data
                    })
            else:
                unanswered_questions.append(question)
        
        # Format completion time
        completion_time = None
        completion_time_formatted = None
        if attempt.end_time:
            completion_time = attempt.end_time - attempt.start_time
            total_seconds = int(completion_time.total_seconds())
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            
            if hours > 0:
                completion_time_formatted = f"{hours}h {minutes}m"
            elif minutes > 0:
                completion_time_formatted = f"{minutes}m {seconds}s"
            else:
                completion_time_formatted = f"{seconds}s"

        student_results.append({
            'attempt': attempt,
            'student': attempt.student,
            'score': attempt.score,
            'result': attempt.result,
            'completion_time': completion_time,
            'completion_time_formatted': completion_time_formatted,
            'correct_questions': correct_questions,
            'incorrect_questions': incorrect_questions,
            'unanswered_questions': unanswered_questions,
            'correct_count': len(correct_questions),
            'incorrect_count': len(incorrect_questions),
            'unanswered_count': len(unanswered_questions),
            'total_questions': len(questions)
        })
    
    # Get questions that students struggled with most (lowest correct percentage)
    difficult_questions = [q for q in question_stats if q['correct_percentage'] < 50][:5]
    
    # Get questions that students did well on (highest correct percentage)
    easy_questions = sorted(question_stats, key=lambda x: x['correct_percentage'], reverse=True)[:5]
    
    context = {
        'quiz': quiz,
        'total_attempts': total_attempts,
        'avg_score': avg_score,
        'max_score': max_score,
        'min_score': min_score,
        'pass_rate': pass_rate,
        'result_distribution': result_distribution,
        'question_stats': question_stats,
        'student_results': student_results,
        'difficult_questions': difficult_questions,
        'easy_questions': easy_questions,
        'total_questions': len(questions)
    }
    
    return render(request, 'quizzes/quiz_analytics.html', context)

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
    
    # Find the placement test for this course
    placement_test = Quiz.objects.filter(
        course=course, 
        is_placement_test=True,
        is_active=True
    ).first()
    
    if not placement_test:
        messages.error(request, "No placement test is available for this course.")
        return redirect('course_detail', slug=course.slug)
    
    # Check if the student has already taken this placement test
    existing_attempt = QuizAttempt.objects.filter(
        (Q(student=request.user) | Q(user=request.user)) &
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
        try:
            from courses.models import CourseApproval
            approval = CourseApproval.objects.get(student=request.user)
            if not approval.is_placement_test_paid:
                messages.error(request, "Payment required to take placement test.")
                return redirect('course_detail', slug=quiz.course.slug)
        except CourseApproval.DoesNotExist:
            messages.error(request, "Payment required to take placement test.")
            return redirect('course_detail', slug=quiz.course.slug)
    
    # Check for existing completed attempts
    existing_completed = QuizAttempt.objects.filter(
        user=request.user,
        quiz=quiz,
        is_completed=True
    ).exists()
    
    if existing_completed:
        if quiz.is_placement_test:
            messages.info(request, "You have already completed this placement test.")
            return redirect('quiz_detail', quiz_id=quiz.id)
        elif not getattr(quiz, 'allow_retakes', False):
            messages.error(request, "You have already completed this quiz and retakes are not allowed.")
            return redirect('quiz_detail', quiz_id=quiz.id)
    
    # FIXED: Only check deadline for regular quizzes
    current_time = timezone.now()
    if not quiz.is_placement_test:
        if quiz.deadline and current_time > quiz.deadline:
            messages.error(request, "Quiz deadline has passed.")
            return redirect('quiz_detail', quiz_id=quiz.id)
        
        if quiz.start_time and current_time < quiz.start_time:
            messages.error(request, "Quiz has not started yet.")
            return redirect('quiz_detail', quiz_id=quiz.id)
    
    # Check for incomplete attempts
    incomplete_attempt = QuizAttempt.objects.filter(
        user=request.user,
        quiz=quiz,
        is_completed=False
    ).first()
    
    if incomplete_attempt:
        # Resume existing attempt
        return redirect('take_quiz', attempt_id=incomplete_attempt.id)
    
    # Create new attempt
    attempt = QuizAttempt.objects.create(
        user=request.user,
        quiz=quiz,
        started_at=current_time
    )
    
    messages.success(request, f"Started {'placement test' if quiz.is_placement_test else 'quiz'}: {quiz.title}")
    return redirect('take_quiz', attempt_id=attempt.id)

@login_required
@user_passes_test(is_teacher_or_admin)
def set_quiz_deadline(request, quiz_id):
    """Quick view for setting quiz deadlines"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    if request.method == 'POST':
        form = QuickQuizDeadlineForm(request.POST, instance=quiz)
        if form.is_valid():
            form.save()
            messages.success(request, f'Deadline settings updated for "{quiz.title}"')
            return redirect('quiz_detail', quiz_id=quiz.id)
    else:
        form = QuickQuizDeadlineForm(instance=quiz)
    
    return render(request, 'quizzes/set_quiz_deadline.html', {
        'quiz': quiz,
        'form': form
    })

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
                    if hasattr(org, 'is_subscription_active') and org.is_subscription_active:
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
                    student_ids = StudentProfile.objects.filter(
                        assigned_teacher=request.user
                    ).values_list('user_id', flat=True)
                    
                    if attempt.student.id not in student_ids:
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
                
                # FIXED: Correct level determination logic
                # 0-30% = Beginner
                # 31-70% = Intermediate  
                # 71-100% = Advanced
                if accuracy_percentage <= 30:
                    new_level = 'beginner'
                    beginner_percentage = 100
                    intermediate_percentage = 0
                    advanced_percentage = 0
                    logger.debug(f"Level: Beginner (score: {accuracy_percentage}% <= 30%)")
                elif accuracy_percentage <= 70:  # This will catch 31-70%
                    new_level = 'intermediate'
                    beginner_percentage = 100
                    # Calculate intermediate progress: (score - 31) / (70 - 31) * 100
                    intermediate_percentage = int(((accuracy_percentage - 31) / (70 - 31)) * 100)
                    intermediate_percentage = max(0, min(100, intermediate_percentage))  # Ensure 0-100 range
                    advanced_percentage = 0
                    logger.debug(f"Level: Intermediate (score: {accuracy_percentage}% between 31-70%)")
                else:  # This will catch 71-100%
                    new_level = 'advanced'
                    beginner_percentage = 100
                    intermediate_percentage = 100
                    # Calculate advanced progress: (score - 71) / (100 - 71) * 100
                    advanced_percentage = int(((accuracy_percentage - 71) / (100 - 71)) * 100)
                    advanced_percentage = max(0, min(100, advanced_percentage))  # Ensure 0-100 range
                    logger.debug(f"Level: Advanced (score: {accuracy_percentage}% >= 71%)")
                
                logger.debug(f"Determined level: {new_level} based on score: {accuracy_percentage}%")
                logger.debug(f"Progress bars - Beginner: {beginner_percentage}%, Intermediate: {intermediate_percentage}%, Advanced: {advanced_percentage}%")
                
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
                            
                            if subscription.is_organization_student:
                                # Organization student - free access
                                messages.success(request, 
                                    f"Congratulations! You've been placed at {new_level.title()} level. "
                                    f"As an organization member, you have free access to all course content. "
                                    f"You can start learning immediately!"
                                )
                                logger.debug(f"✅ Organization student - free access granted for {request.user.username}")
                            else:
                                # Regular student - needs to pay
                                if was_existing and level_changed and not is_first_completion:
                                    messages.success(request, 
                                        f"Level updated to {new_level.title()}! "
                                        f"Your subscription has been updated to RWF {subscription.monthly_price:,.0f}/month. "
                                        f"<a href='/subscriptions/payment/{subscription.id}/' class='alert-link fw-bold'>Make payment</a> to continue accessing content."
                                    )
                                else:
                                    messages.success(request, 
                                        f"Congratulations! You've been placed at {new_level.title()} level. "
                                        f"Monthly subscription fee: RWF {subscription.monthly_price:,.0f}. "
                                    )
                                    subscription_created = True
                                
                                logger.debug(f"✅ Subscription {'created' if subscription_created else 'updated'} for {request.user.username} - {new_level} level")
                        
                    except ImportError:
                        subscription_error = "Subscription module not available"
                        logger.warning("Subscription utils not available - placement test completed without subscription creation")
                        messages.info(request, 
                            f"Congratulations! You've been placed at {new_level.title()} level. "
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
                        if hasattr(request.user, 'student_profile') and request.user.student_profile.assigned_teacher:
                            from notifications.teacher_notifications import placement_test_results_teacher_notification
                            from django.conf import settings
                            
                            if hasattr(settings, 'SITE_URL') and settings.SITE_URL:
                                placement_test_results_teacher_notification(request.user, attempt)
                                notifications_sent['teacher'] = True
                                logger.debug(f"✅ Sent placement test results notification to teacher: {request.user.student_profile.assigned_teacher.email}")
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
            try:
                from courses.models import CourseLevel
                course_level = CourseLevel.objects.get(course=quiz.course, level=new_level)
                monthly_price = course_level.price
            except:
                logger.warning(f"No CourseLevel found for {quiz.course.title} - {new_level}")
        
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

# AJAX Endpoints
@login_required
@user_passes_test(is_teacher_or_admin)
def update_question_order(request):
    """AJAX endpoint to update question order"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            question_ids = data.get('question_ids', [])
            
            with transaction.atomic():
                for index, question_id in enumerate(question_ids):
                    question = Question.objects.get(id=question_id)
                    question.order = index
                    question.save(update_fields=['order'])
                    
                    # Update QuizQuestion order if it exists
                    quiz_question = QuizQuestion.objects.filter(question_id=question_id).first()
                    if quiz_question:
                        quiz_question.order = index
                        quiz_question.save(update_fields=['order'])
                        
            return JsonResponse({'success': True})
        except Exception as e:
            logger.error(f"Error updating question order: {str(e)}")
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})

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

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_submissions(request, quiz_id):
    """View for teachers to grade manual submission questions (text, file, voice) in a quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Check if teacher has access to this quiz
    if not (request.user.is_staff or request.user.is_superuser):
        # Get student IDs assigned to this teacher
        student_ids = StudentProfile.objects.filter(
            assigned_teacher=request.user
        ).values_list('user_id', flat=True)
        
        # Check if there are any attempts by these students for this quiz
        if not QuizAttempt.objects.filter(quiz=quiz, student_id__in=student_ids).exists():
            messages.error(request, "You don't have permission to grade submissions for this quiz.")
            return redirect('teacher_dashboard')
    
    # Get all completed attempts for this quiz
    attempts = QuizAttempt.objects.filter(
        quiz=quiz,
        completed=True
    ).select_related('student')
    
    # If the user is a teacher (not admin), filter by assigned students
    if not (request.user.is_staff or request.user.is_superuser):
        attempts = attempts.filter(student_id__in=student_ids)
    
    # Get all answers that need manual grading:
    # 1. Text answers (short_answer, long_answer)
    # 2. File uploads (file_upload)
    # 3. Voice recordings (voice_record)
    # 4. Star ratings (star_rating)
    answers_needing_grading = QuizAnswer.objects.filter(
        quiz_attempt__in=attempts
    ).filter(
        # Either has a text, file, or voice answer
        Q(text_answer__isnull=False) | 
        Q(file_answer__isnull=False) | 
        Q(voice_answer__isnull=False) |
        # Or it's a question type that needs manual grading
        Q(question__question_type__in=['short_answer', 'long_answer', 'file_upload', 'voice_record', 'star_rating'])
    ).select_related('quiz_attempt', 'question', 'quiz_attempt__student')
    
    # Process grading form submission
    if request.method == 'POST':
        answer_id = request.POST.get('answer_id')
        is_correct = request.POST.get('is_correct') == 'true'
        points = int(request.POST.get('points', 0))
        
        if answer_id:
            answer = QuizAnswer.objects.get(id=answer_id)
            answer.is_correct = is_correct
            answer.points_earned = points if is_correct else 0
            answer.save()
            
            # Recalculate attempt score
            attempt = answer.quiz_attempt
            attempt.score = attempt.calculate_score()
            attempt.save()
            
            messages.success(request, "Answer graded successfully.")
            
            # Check if there are more answers to grade
            if answers_needing_grading.filter(~Q(id=answer_id)).exists():
                return redirect('grade_submissions', quiz_id=quiz_id)
            else:
                messages.success(request, "All submissions for this quiz have been graded!")
                return redirect('teacher_dashboard')
    
    # Group answers by attempt and student for the template
    grouped_answers = {}
    for answer in answers_needing_grading:
        attempt = answer.quiz_attempt
        student = attempt.student
        
        if student.id not in grouped_answers:
            grouped_answers[student.id] = {
                'student': student,
                'attempt': attempt,
                'answers': []
            }
        
        grouped_answers[student.id]['answers'].append(answer)
    
    return render(request, 'quizzes/grade_quiz_submissions.html', {
        'quiz': quiz,
        'grouped_answers': grouped_answers.values()
    })

def handle_placement_test_notifications(user, attempt):
    """
    Centralized function to handle all placement test notifications.
    Returns a dictionary with notification status.
    """
    notifications_status = {
        'student': {'sent': False, 'error': None},
        'admin': {'sent': False, 'error': None},
        'teacher': {'sent': False, 'error': None}
    }
    
    from django.conf import settings
    
    # Check basic requirements
    if not hasattr(settings, 'SITE_URL') or not settings.SITE_URL:
        error_msg = "SITE_URL not configured"
        for key in notifications_status:
            notifications_status[key]['error'] = error_msg
        return notifications_status
    
    # Student notification
    try:
        from notifications.student_notifications import placement_test_results_notification
        placement_test_results_notification(user, attempt)
        notifications_status['student']['sent'] = True
    except Exception as e:
        notifications_status['student']['error'] = str(e)
    
    # Admin notification
    try:
        from notifications.admin_notifications import placement_test_completion_notification
        if hasattr(settings, 'ADMINS') and settings.ADMINS:
            placement_test_completion_notification(user, attempt)
            notifications_status['admin']['sent'] = True
        else:
            notifications_status['admin']['error'] = "No ADMINS configured"
    except Exception as e:
        notifications_status['admin']['error'] = str(e) 