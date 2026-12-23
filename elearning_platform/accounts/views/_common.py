"""Shared imports and helpers for accounts.views (split from the former views.py)."""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, authenticate
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone
from django.db.models import Q, Count
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage

from courses.models import Assignment, Course, CourseMaterial, CourseProgress
from events.forms import EventForm
from events.models import TimeOption
 
from ..models import CoursePeriod, Organization, StudentCourseAssignment, User, StudentProfile, PaymentProof
from ..forms import (
    CoursePeriodForm,
    EnhancedOrganizationForm,
    EnhancedStudentCreationForm,
    PasswordChangeForm,
    StudentCreationForm,
    StudentProfileUpdateForm,
    TeacherProfileUpdateForm,
    UserRegisterForm, 
    OrganizationForm, 
    CustomAuthenticationForm, 
    PaymentProofForm,
    TeacherCreateForm
)
from django.db.models import Max

from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.contrib.auth import get_user_model
from django.conf import settings
from django.urls import reverse
from ..models import User, StudentProfile, Organization, CourseApproval
from datetime import datetime, timedelta  

from django.conf import settings
from django.http import JsonResponse
from pathlib import Path
import mimetypes
from django.utils import timezone
from datetime import datetime

import json
from django.utils import timezone
from django.db.models import Q
from events.models import Event, Timesheet
from quizzes.models import Quiz, QuizAttempt, QuizAnswer, Question
from courses.models import CourseMaterial, Course, Assignment, AssignmentSubmission

from django.contrib.auth import update_session_auth_hash
from ..forms import AdminUserCreationForm, UserRoleChangeForm, UserEditForm, AdminPasswordResetForm
from django.contrib.auth import logout

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.utils import timezone
import json
import logging
from django.db import transaction
from django.views.decorators.http import require_http_methods



logger = logging.getLogger("accounts.views")




def is_admin(user):
    return user.is_staff or user.is_superuser

def is_teacher(user):
    return user.user_type == 'teacher'

import logging

logger = logging.getLogger("accounts.views")
