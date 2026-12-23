"""quizzes.views: management views."""
from ._common import (  # noqa: F401
    ChoiceFormSet,
    CourseApproval,
    JsonResponse,
    PaymentProof,
    Question,
    QuestionFormSet,
    QuickQuizDeadlineForm,
    Quiz,
    QuizAttempt,
    QuizForm,
    QuizQuestion,
    Sum,
    get_object_or_404,
    get_quiz_questions,
    is_teacher_or_admin,
    json,
    logger,
    login_required,
    messages,
    redirect,
    render,
    timezone,
    transaction,
    user_passes_test,
)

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
        student=user,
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

    # --- Deadline check for regular quizzes (students only; teachers must
    # still be able to manage a quiz after its deadline) ---
    enforce_window = not quiz.is_placement_test and not bypass_enrollment
    if enforce_window and quiz.is_past_deadline() and not quiz.is_available_now():
        messages.error(request, f"This quiz deadline has passed on {quiz.available_until.strftime('%B %d, %Y at %I:%M %p')}.")
        return redirect('course_detail', slug=quiz.course.slug)

    # --- Resume incomplete placement test attempt ---
    if quiz.is_placement_test:
        incomplete_attempt = QuizAttempt.objects.filter(
            student=user,
            quiz=quiz,
            completed=False
        ).first()
        if incomplete_attempt:
            messages.info(request, "Resuming your placement test...")
            return redirect('take_quiz', attempt_id=incomplete_attempt.id)

    # --- Quiz start time check for regular quizzes ---
    if enforce_window and quiz.available_from and current_time < quiz.available_from:
        messages.info(request, f"This quiz will be available on {quiz.available_from.strftime('%B %d, %Y at %I:%M %p')}.")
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
