"""courses.views: assignments views."""
from ._common import (  # noqa: F401
    Assignment,
    AssignmentForm,
    AssignmentQuestion,
    AssignmentQuestionAnswer,
    AssignmentQuestionChoice,
    AssignmentQuestionChoiceFormSet,
    AssignmentQuestionFormSet,
    AssignmentStudent,
    AssignmentSubmission,
    AssignmentSubmissionForm,
    Course,
    GradeSubmissionForm,
    PaymentProof,
    StudentProfile,
    get_object_or_404,
    get_teacher_courses,
    is_teacher_or_admin,
    login_required,
    messages,
    redirect,
    render,
    timezone,
    user_passes_test,
)

# Teacher views for assignments
@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_list(request):
    """View for teachers and admins to see all assignments they can manage"""
    # For admins, show all assignments
    if request.user.is_staff or request.user.is_superuser:
        assignments = Assignment.objects.all().order_by('-created_at')
    else:
        # UPDATED: For teachers, show only assignments for courses they can teach
        teacher_courses = get_teacher_courses(request.user)
        assignments = Assignment.objects.filter(course__in=teacher_courses).order_by('-created_at')
    
    # Get submission counts and questions for each assignment
    for assignment in assignments:
        assignment.submission_count = assignment.submissions.count()
        assignment.ungraded_count = assignment.submissions.filter(status='submitted').count()
        
        # Only prefetch questions if it's a structured questions assignment
        if assignment.submission_type == 'structured_questions':
            assignment.questions_count = assignment.questions.count()
    
    context = {
        'assignments': assignments
    }
    
    return render(request, 'courses/assignment_list.html', context)

# @login_required
# @user_passes_test(is_teacher_or_admin)
# def assignment_create(request):
#     """View for teachers and admins to create a new assignment"""
#     if request.method == 'POST':
#         form = AssignmentForm(request.POST)
#         if form.is_valid():
#             form.save()
#             messages.success(request, "Assignment created successfully!")
#             return redirect('assignment_list')
#     else:
#         form = AssignmentForm()
    
#     # UPDATED: For teachers, limit course choices to courses they can teach
#     if not (request.user.is_staff or request.user.is_superuser):
#         teacher_courses = get_teacher_courses(request.user)
#         form.fields['course'].queryset = teacher_courses
    
#     return render(request, 'courses/assignment_form.html', {
#         'form': form,
#         'title': 'Create Assignment'
#     })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_update(request, assignment_id):
    """View for teachers and admins to update an existing assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # UPDATED: Check permissions for teachers (admins can access any assignment)
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = AssignmentForm(request.POST, instance=assignment)
        if form.is_valid():
            form.save()
            messages.success(request, "Assignment updated successfully!")
            return redirect('assignment_list')
    else:
        form = AssignmentForm(instance=assignment)
    
    # UPDATED: For teachers, limit course choices to courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'assignment': assignment,
        'title': 'Update Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_submissions(request, assignment_id):
    """View for teachers and admins to see all submissions for an assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # UPDATED: Check permissions for teachers (admins can access any assignment)
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to view submissions for this assignment.")
            return redirect('teacher_dashboard')
    
    # Get all submissions or filter by teacher's students for teachers
    if request.user.is_staff or request.user.is_superuser:
        submissions = assignment.submissions.all().select_related('student')
    else:
        # Get submissions from students assigned to this teacher
        from accounts.teaching import students_of
        student_ids = students_of(request.user, assignment.course).values_list('id', flat=True)
        submissions = assignment.submissions.filter(student_id__in=student_ids).select_related('student')
    
    return render(request, 'courses/assignment_submissions.html', {
        'assignment': assignment,
        'submissions': submissions
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_submission(request, submission_id):
    """View for teachers and admins to grade student submissions"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id)
    assignment = submission.assignment
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to grade this submission.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = GradeSubmissionForm(request.POST, instance=submission)
        if form.is_valid():
            graded_submission = form.save(commit=False)
            graded_submission.graded_by = request.user
            graded_submission.graded_at = timezone.now()
            graded_submission.status = 'graded'
            graded_submission.save()
            
            # Send notification to student
            from notifications.student_notifications import assignment_graded_notification
            assignment_graded_notification(graded_submission)
            
            messages.success(request, 'Submission graded successfully.')
            return redirect('assignment_submissions', assignment_id=assignment.id)
    else:
        form = GradeSubmissionForm(instance=submission)
    
    return render(request, 'courses/grade_submission.html', {
        'submission': submission,
        'assignment': assignment,
        'form': form
    })

# Student views for assignments
@login_required
def student_assignments(request, course_slug):
    """View for students to see all assignments for a course that are assigned to them"""
    course = get_object_or_404(Course, slug=course_slug, is_active=True)
    
    # Verify the student is enrolled in the course
    if not PaymentProof.objects.filter(user=request.user, course=course, status='approved').exists():
        messages.error(request, "You are not enrolled in this course.")
        return redirect('student_dashboard')
    
    # Get all assignments for this course that are published AND assigned to this student
    assignments = Assignment.objects.filter(
        course=course, 
        status='published',
        assigned_students__student=request.user  # Only get assignments assigned to this student
    ).distinct()
    
    # Add submission status for each assignment
    for assignment in assignments:
        submission = AssignmentSubmission.objects.filter(
            assignment=assignment,
            student=request.user
        ).first()
        
        if submission:
            assignment.submission_status = submission.status
            assignment.submission_id = submission.id
        else:
            assignment.submission_status = None
        
        # Check if past due
        assignment.is_past_due = assignment.is_past_due()
    
    return render(request, 'courses/student_assignments.html', {
        'course': course,
        'assignments': assignments
    })


@login_required
def submission_detail(request, submission_id):
    """View for students to see their submission details and grades"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id, student=request.user)
    assignment = submission.assignment
    
    # For structured questions, get all the answers
    question_answers = None
    if assignment.submission_type == 'structured_questions':
        question_answers = submission.question_answers.all()
        questions = assignment.questions.all().order_by('order')
    
    return render(request, 'courses/submission_detail.html', {
        'submission': submission,
        'assignment': assignment,
        'question_answers': question_answers,
        'questions': questions if assignment.submission_type == 'structured_questions' else None
    })


@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_create(request):
    """View for teachers and admins to create assignments with email notifications"""
    if request.method == 'POST':
        form = AssignmentForm(request.POST, teacher=request.user)
        if form.is_valid():
            assignment = form.save(commit=False)
            assignment.created_by = request.user
            assignment.save()
            
            # Handle the assigned students from the form
            assigned_students = form.cleaned_data.get('assigned_students', [])
            
            # Determine which students should get the assignment
            students_to_notify = []
            
            if assigned_students:
                # If specific students were selected, assign to them
                for student in assigned_students:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student=student
                    )
                    students_to_notify.append(student)
            else:
                # If no specific students selected, assign to all students in the course
                # who have approved payments
                from accounts.models import PaymentProof
                approved_payments = PaymentProof.objects.filter(
                    course=assignment.course,
                    status='approved'
                ).select_related('user')
                
                for payment in approved_payments:
                    student = payment.user
                    # Only assign to students (not teachers/admins)
                    if student.user_type == 'student':
                        AssignmentStudent.objects.create(
                            assignment=assignment,
                            student=student
                        )
                        students_to_notify.append(student)
            
            # Send email notifications to all assigned students
            from notifications.student_notifications import new_assignment_notification
            notification_count = 0
            for student in students_to_notify:
                try:
                    new_assignment_notification(assignment, student)
                    notification_count += 1
                except Exception as e:
                    # Log the error but continue sending to other students
                    print(f"Failed to send notification to {student.email}: {str(e)}")
            
            # Success message with notification count
            if notification_count > 0:
                messages.success(
                    request, 
                    f'Assignment created successfully! Email notifications sent to {notification_count} student(s).'
                )
            else:
                messages.success(request, 'Assignment created successfully!')
            
            # If structured questions type, redirect to add questions
            if assignment.submission_type == 'structured_questions':
                return redirect('assignment_questions', assignment_id=assignment.id)
            
            return redirect('assignment_list')
    else:
        form = AssignmentForm(teacher=request.user)
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'title': 'Create Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_edit(request, assignment_id):
    """View for teachers and admins to edit an existing assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = AssignmentForm(request.POST, instance=assignment, teacher=request.user)
        if form.is_valid():
            assignment = form.save()
            messages.success(request, "Assignment updated successfully!")
            
            # Handle student assignments
            assigned_students = form.cleaned_data.get('assigned_students', [])
            
            # Clear existing assignments
            AssignmentStudent.objects.filter(assignment=assignment).delete()
            
            # Create new assignments
            if assigned_students:
                for student in assigned_students:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student=student
                    )
            else:
                # If no students selected, assign to all students of this teacher
                from accounts.teaching import students_of
                student_ids = students_of(request.user, assignment.course).values_list('id', flat=True)
                
                for student_id in student_ids:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student_id=student_id
                    )
            
            # If structured questions type, redirect to edit questions
            if assignment.submission_type == 'structured_questions':
                return redirect('assignment_questions', assignment_id=assignment.id)
            return redirect('assignment_list')
    else:
        form = AssignmentForm(instance=assignment, teacher=request.user)
    
    # For teachers, limit course choices to courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'assignment': assignment,
        'title': 'Edit Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_questions(request, assignment_id):
    """View for teachers and admins to add/edit questions for a structured assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Check if this is a structured questions assignment
    if assignment.submission_type != 'structured_questions':
        messages.error(request, "This assignment doesn't support structured questions.")
        return redirect('assignment_list')
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        formset = AssignmentQuestionFormSet(request.POST, instance=assignment)
        if formset.is_valid():
            questions = formset.save(commit=False)
            
            # Save each question
            for question in questions:
                question.assignment = assignment
                question.save()
            
            # Delete questions marked for deletion
            for obj in formset.deleted_objects:
                obj.delete()
            
            messages.success(request, "Questions updated successfully!")
            
            # Check if total question points match assignment points
            total_question_points = assignment.get_total_question_points()
            if total_question_points != assignment.points:
                messages.warning(request, 
                    f"Total question points ({total_question_points}) don't match assignment points ({assignment.points}). "
                    f"Consider updating either the question points or the assignment total points."
                )
            
            return redirect('assignment_list')
    else:
        formset = AssignmentQuestionFormSet(instance=assignment)
    
    return render(request, 'courses/assignment_questions.html', {
        'assignment': assignment,
        'formset': formset,
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_question_choices(request, question_id):
    """View for teachers and admins to add/edit choices for a multiple-choice question"""
    question = get_object_or_404(AssignmentQuestion, id=question_id)
    assignment = question.assignment
    
    # Check if this question type supports choices
    if question.question_type not in ['multiple_choice', 'multi_select', 'true_false']:
        messages.error(request, "This question type doesn't support choices.")
        return redirect('assignment_questions', assignment_id=assignment.id)
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this question.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        formset = AssignmentQuestionChoiceFormSet(request.POST, instance=question)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Choices updated successfully!")
            return redirect('assignment_questions', assignment_id=assignment.id)
    else:
        formset = AssignmentQuestionChoiceFormSet(instance=question)
    
    return render(request, 'courses/assignment_question_choices.html', {
        'question': question,
        'assignment': assignment,
        'formset': formset,
    })

@login_required
def assignment_detail(request, assignment_id):
    """View for students to see assignment details and submit work"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Verify the student is enrolled in the course
    if not PaymentProof.objects.filter(user=request.user, course=assignment.course, status='approved').exists():
        messages.error(request, "You are not enrolled in this course.")
        return redirect('student_dashboard')
    
    # Check if assignment is past due
    is_past_due = assignment.is_past_due()
    
    # Check if student has already submitted
    submission = AssignmentSubmission.objects.filter(
        assignment=assignment,
        student=request.user
    ).first()
    
    # For structured questions assignments
    if assignment.submission_type == 'structured_questions':
        # If assignment is past due and no submission exists, don't allow submission
        if is_past_due and not submission:
            messages.warning(request, "The due date for this assignment has passed. You can no longer submit.")
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission_closed': True
            })
        
        # If student has already submitted and status is not 'resubmit', show their answers
        if submission and submission.status != 'resubmit':
            # Get all question answers for this submission
            question_answers = submission.question_answers.all()
            questions = assignment.questions.all().order_by('order')
            
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission': submission,
                'questions': questions,
                'question_answers': question_answers,
                'view_only': True
            })
        
        # Handle submission of structured questions
        if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
            # Create or update submission
            if not submission:
                submission = AssignmentSubmission(
                    assignment=assignment,
                    student=request.user
                )
                # Set status based on due date
                if is_past_due:
                    submission.status = 'late'
                else:
                    submission.status = 'submitted'
                submission.save()
            
            # Process each question answer
            questions = assignment.questions.all()
            for question in questions:
                # Get or create the answer for this question
                answer, created = AssignmentQuestionAnswer.objects.get_or_create(
                    submission=submission,
                    question=question
                )
                
                # Handle different question types
                if question.question_type == 'multiple_choice':
                    choice_id = request.POST.get(f'question_{question.id}')
                    if choice_id:
                        answer.selected_choice = AssignmentQuestionChoice.objects.get(id=choice_id)
                        # Auto-grade if it's a multiple choice question
                        if answer.selected_choice.is_correct:
                            answer.points_earned = question.points
                        else:
                            answer.points_earned = 0
                
                elif question.question_type == 'multi_select':
                    # For multi-select, we need to check multiple choices
                    selected_choices = []
                    correct_choices = []
                    incorrect_selections = 0
                    
                    # Get all possible choices
                    all_choices = question.choices.all()
                    
                    # Track which choices were selected
                    for choice in all_choices:
                        choice_selected = request.POST.get(f'question_{question.id}_choice_{choice.id}') == 'selected'
                        if choice_selected:
                            selected_choices.append(choice)
                            if not choice.is_correct:
                                incorrect_selections += 1
                        if choice.is_correct:
                            correct_choices.append(choice)
                    
                    # Calculate points - full points if all correct choices selected and no incorrect ones
                    # Zero points if any incorrect selections
                    # Partial points based on correct selections if no incorrect ones
                    if incorrect_selections == 0 and selected_choices:
                        correct_selections = sum(1 for c in selected_choices if c.is_correct)
                        if correct_selections == len(correct_choices):
                            # All correct answers selected
                            answer.points_earned = question.points
                        else:
                            # Partial credit
                            answer.points_earned = int((correct_selections / len(correct_choices)) * question.points)
                    else:
                        answer.points_earned = 0
                
                elif question.question_type == 'true_false':
                    answer_value = request.POST.get(f'question_{question.id}')
                    if answer_value:
                        # Find the correct choice based on the true/false value
                        is_true = (answer_value == 'true')
                        
                        # Get the choice that corresponds to the answer
                        choices = question.choices.all()
                        selected_choice = None
                        
                        for choice in choices:
                            if (is_true and choice.text.lower() == 'true') or \
                               (not is_true and choice.text.lower() == 'false'):
                                selected_choice = choice
                                break
                        
                        if selected_choice:
                            answer.selected_choice = selected_choice
                            # Auto-grade
                            if selected_choice.is_correct:
                                answer.points_earned = question.points
                            else:
                                answer.points_earned = 0
                
                elif question.question_type in ['short_answer', 'long_answer']:
                    answer.text_answer = request.POST.get(f'question_{question.id}')
                    # These require manual grading, so leave points_earned as 0
                
                elif question.question_type == 'file_upload':
                    if f'question_{question.id}' in request.FILES:
                        answer.file_answer = request.FILES[f'question_{question.id}']
                    # These require manual grading, so leave points_earned as 0
                
                answer.save()
            
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', course_slug=assignment.course.slug)
        
        # Display the form with all questions
        questions = assignment.questions.all().order_by('order')
        return render(request, 'courses/assignment_detail.html', {
            'assignment': assignment,
            'is_past_due': is_past_due,
            'questions': questions,
            'submission': submission
        })
    
    # For file upload assignments (original functionality)
    if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
        form = AssignmentSubmissionForm(request.POST, request.FILES, instance=submission)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.assignment = assignment
            submission.student = request.user
            
            # Set status based on due date
            if is_past_due:
                submission.status = 'late'
            else:
                submission.status = 'submitted'
                
            # Store the original filename
            if submission.submission_file:
                submission.submission_file_name = submission.submission_file.name
                
            submission.save()
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', course_slug=assignment.course.slug)
    else:
        form = AssignmentSubmissionForm(instance=submission)
    
    return render(request, 'courses/assignment_detail.html', {
        'assignment': assignment,
        'form': form,
        'is_past_due': is_past_due,
        'submission': submission
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_assignment_submission(request, submission_id):
    """View for teachers and admins to grade a submission"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id)
    assignment = submission.assignment
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to grade this submission.")
            return redirect('teacher_dashboard')
    
    # Get all question answers for structured assignments
    question_answers = None
    if assignment.submission_type == 'structured_questions':
        # Try to get answers directly
        question_answers = submission.question_answers.all()
        
        # If no answers found, check if we need to create default answers
        if not question_answers.exists():
            print(f"No answers found for submission {submission.id}, attempting to create default answers")
            questions = assignment.questions.all()
            
            for question in questions:
                # Create a default answer for each question
                answer = AssignmentQuestionAnswer.objects.create(
                    submission=submission,
                    question=question,
                    points_earned=0
                )
                print(f"Created default answer {answer.id} for question {question.id}")
            
            # Refresh the answers
            question_answers = submission.question_answers.all()
    
    if request.method == 'POST':
        # For structured questions, handle grading of each question
        if assignment.submission_type == 'structured_questions':
            total_points = 0
            
            for answer in question_answers:
                points_key = f'points_{answer.id}'
                if points_key in request.POST:
                    try:
                        points = int(request.POST[points_key])
                        # Ensure points are within valid range
                        max_points = answer.question.points
                        if 0 <= points <= max_points:
                            answer.points_earned = points
                            total_points += points
                            answer.save()
                            print(f"Updated answer {answer.id} with {points} points")
                    except ValueError:
                        print(f"Invalid points value for answer {answer.id}")
                        pass
            
            # Set the grade
            submission.grade = total_points
            submission.feedback = request.POST.get('feedback', '')
            submission.status = 'graded'
            submission.graded_at = timezone.now()
            submission.save()
            print(f"Updated submission {submission.id} with total grade {total_points}")
            
            messages.success(request, f"Assignment graded successfully! Student earned {total_points} out of {assignment.points} points.")
            return redirect('assignment_submissions', assignment_id=assignment.id)
        
        # For file uploads, use the original grading form
        else:
            form = GradeSubmissionForm(request.POST, instance=submission)
            if form.is_valid():
                graded_submission = form.save(commit=False)
                graded_submission.status = 'graded'
                graded_submission.graded_at = timezone.now()
                graded_submission.save()
                
                messages.success(request, "Assignment graded successfully!")
                return redirect('assignment_submissions', assignment_id=assignment.id)
    else:
        if assignment.submission_type == 'file_upload':
            form = GradeSubmissionForm(instance=submission)
        else:
            form = None
    
    return render(request, 'courses/grade_submission.html', {
        'submission': submission,
        'assignment': assignment,
        'form': form,
        'question_answers': question_answers,
        # Pass all questions to the template, even if no answers exist yet
        'questions': assignment.questions.all() if assignment.submission_type == 'structured_questions' else None
    })
