"""quizzes.views: analytics views."""
from ._common import (  # noqa: F401
    Avg,
    Count,
    Max,
    Min,
    Q,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    StudentProfile,
    get_object_or_404,
    get_quiz_questions,
    is_teacher_or_admin,
    login_required,
    messages,
    redirect,
    render,
    user_passes_test,
)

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
            quiz_attempt__in=completed_attempts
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
            quiz_attempt=attempt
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

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_submissions(request, quiz_id):
    """View for teachers to grade manual submission questions (text, file, voice) in a quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Check if teacher has access to this quiz
    if not (request.user.is_staff or request.user.is_superuser):
        # Get student IDs assigned to this teacher
        from accounts.models import User
        student_ids = User.objects.filter(
            teacher_assignments__teacher=request.user
        ).values_list('id', flat=True)
        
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
