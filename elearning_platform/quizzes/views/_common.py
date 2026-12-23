"""Shared imports and helpers for quizzes.views (split from the former views.py)."""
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

logger = logging.getLogger("quizzes.views")

from ..models import (
    Quiz, Question, Choice, QuizAttempt, QuizAnswer, QuizQuestion,
    TextAnswer, FileAnswer, VoiceRecording
)
from ..forms import (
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
    """Return the user's quiz attempt, or None if it doesn't exist/isn't theirs."""
    return QuizAttempt.objects.filter(id=attempt_id, student=user).first()

def process_quiz_answer_form(form, attempt, question):
    """Helper function to process quiz answer form with field compatibility"""
    answer = form.save(commit=False)
    
    answer.quiz_attempt = attempt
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
