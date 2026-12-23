"""Shared imports and helpers for courses.views (split from the former views.py)."""
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone

from django.db.models import Q
from django.contrib.auth.decorators import login_required, user_passes_test
from ..decorators import check_course_access_required
from quizzes.models import Quiz, QuizAttempt

from ..models import Assignment, AssignmentQuestion, AssignmentQuestionAnswer, AssignmentQuestionChoice, AssignmentStudent, AssignmentSubmission, Course, CourseLevel, CourseProgress, CourseMaterial, PaymentSettings
from ..forms import AssignmentQuestionChoiceFormSet, AssignmentQuestionFormSet, CourseForm, CourseLevelForm, AssignmentForm, AssignmentSubmissionForm, GradeSubmissionForm, CourseMaterialForm
from accounts.models import PaymentProof, StudentProfile, User
from accounts.forms import PaymentProofForm

from django.http import JsonResponse
from ..models import ContentView
from django.db.models import Max
from datetime import timedelta

from django.core.exceptions import ValidationError
import re
from django.db import transaction

try:
    from accounts.models import StudentCourseAssignment, CourseApproval
    HAS_ORGANIZATION_MODELS = True
except ImportError:
    HAS_ORGANIZATION_MODELS = False


def is_admin(user):
    """Check if user is admin or superuser"""
    return user.is_staff or user.is_superuser

def is_teacher(user):
    """Check if user is a teacher"""
    return user.user_type == 'teacher'

def is_teacher_or_admin(user):
    """Check if user is either teacher or admin/superuser"""
    return user.user_type == 'teacher' or user.is_staff or user.is_superuser

def is_student(user):
    """Check if user is a student"""
    return user.user_type == 'student'

def is_active_user(user):
    """Basic check to ensure user is authenticated and active"""
    return user.is_authenticated and user.is_active

def check_organization_student_access(user, course=None):
    """
    Check if an organization student has free access to a course
    """
    if not HAS_ORGANIZATION_MODELS:
        return False
        
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Check the student's training period (their own, else the organization's)
    if not user.student_profile.has_active_training:
        return False
    
    # For general organization access
    if not course:
        return user.student_profile.has_free_access
    
    # For specific course access
    return StudentCourseAssignment.objects.filter(
        student=user,
        course=course,
        organization=organization,
        is_active=True
    ).exists()


def ensure_organization_course_approval(user, course):
    """
    Ensure CourseApproval exists for organization students
    """
    if not HAS_ORGANIZATION_MODELS:
        return False
        
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Create or get course approval for organization students
    approval, created = CourseApproval.objects.get_or_create(
        student=user,
        course=course,
        defaults={
            'is_placement_test_paid': True,
            'approved_by': None,
            'payment_amount': 0.00,
            'payment_reference': f'ORG_{organization.id}_COURSE_{course.id}_FREE',
            'is_organization_student': True
        }
    )
    return True

def get_teacher_courses(teacher):
    """Helper function to get courses a teacher can teach"""
    # Import here to avoid circular imports
    try:
        from accounts.models import TeacherCourse
        # Check if teacher has specific course assignments
        teacher_courses = Course.objects.filter(teachers__teacher=teacher)
        
        # If no specific assignments, teacher can teach all courses
        if not teacher_courses.exists():
            return Course.objects.all()
        
        return teacher_courses
    except ImportError:
        # TeacherCourse model doesn't exist, allow all courses
        return Course.objects.all()
