from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CourseApproval, CoursePeriod, User
from courses.models import Course
from quizzes.models import Choice, Question, Quiz, QuizAnswer, QuizAttempt
from quizzes.views import get_quiz_attempt


class QuizTestBase(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu", password="pw")
        self.course = Course.objects.create(
            title="English", slug="english", description="d", placement_test_price=0, charge_registration_fee=False
        )
        self.quiz = Quiz.objects.create(title="Q1", course=self.course)


class QuizAttemptModelTests(QuizTestBase):
    def test_calculate_score_uses_answers(self):
        q = Question.objects.create(quiz=self.quiz, text="2+2?", points=10)
        right = Choice.objects.create(question=q, text="4", is_correct=True)
        attempt = QuizAttempt.objects.create(student=self.student, quiz=self.quiz)
        QuizAnswer.objects.create(
            quiz_attempt=attempt, question=q, selected_choice=right,
            is_correct=True, points_earned=10,
        )
        self.assertEqual(attempt.get_answers().count(), 1)
        self.assertEqual(attempt.calculate_score(), 100)

    def test_complete_syncs_status(self):
        attempt = QuizAttempt.objects.create(student=self.student, quiz=self.quiz)
        attempt.complete()
        attempt.refresh_from_db()
        self.assertTrue(attempt.completed)
        self.assertEqual(attempt.status, "completed")


class GetQuizAttemptTests(QuizTestBase):
    def test_returns_only_own_attempt(self):
        attempt = QuizAttempt.objects.create(student=self.student, quiz=self.quiz)
        other = User.objects.create_user("other", password="pw")
        self.assertEqual(get_quiz_attempt(attempt.id, self.student), attempt)
        self.assertIsNone(get_quiz_attempt(attempt.id, other))


class StartQuizViewTests(QuizTestBase):
    """Regression: start_quiz used non-existent fields (is_completed,
    started_at) and a wrong CourseApproval import, so it always crashed."""

    def setUp(self):
        super().setUp()
        today = timezone.now().date()
        CoursePeriod.objects.create(
            student=self.student, course=self.course,
            start_date=today - timedelta(days=1), end_date=today + timedelta(days=30),
        )
        self.client.force_login(self.student)

    def test_start_quiz_creates_attempt(self):
        response = self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        attempt = QuizAttempt.objects.get(student=self.student, quiz=self.quiz)
        self.assertRedirects(
            response, reverse("take_quiz", args=[attempt.id]), fetch_redirect_response=False
        )

    def test_start_quiz_resumes_incomplete_attempt(self):
        attempt = QuizAttempt.objects.create(student=self.student, quiz=self.quiz)
        self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        self.assertEqual(QuizAttempt.objects.filter(student=self.student).count(), 1)
        self.assertEqual(QuizAttempt.objects.get().id, attempt.id)

    def test_placement_test_requires_payment(self):
        self.quiz.is_placement_test = True
        self.quiz.save()
        response = self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        self.assertRedirects(
            response, reverse("course_detail", args=[self.course.slug]),
            fetch_redirect_response=False,
        )
        self.assertFalse(QuizAttempt.objects.exists())

    def test_placement_test_with_multiple_approvals(self):
        other_course = Course.objects.create(
            title="French", slug="french", description="d", placement_test_price=0, charge_registration_fee=False
        )
        CourseApproval.objects.create(student=self.student, course=other_course, is_placement_test_paid=True)
        CourseApproval.objects.create(student=self.student, course=self.course, is_placement_test_paid=True)
        self.quiz.is_placement_test = True
        self.quiz.save()
        self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        self.assertTrue(QuizAttempt.objects.filter(student=self.student).exists())

    def test_start_quiz_after_deadline_is_refused(self):
        self.quiz.available_until = timezone.now() - timedelta(days=1)
        self.quiz.grace_period_minutes = 0
        self.quiz.save()
        response = self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        self.assertRedirects(response, reverse("student_quiz_list"), fetch_redirect_response=False)
        self.assertFalse(QuizAttempt.objects.exists())

    def test_start_quiz_before_available_is_refused(self):
        self.quiz.available_from = timezone.now() + timedelta(days=1)
        self.quiz.save()
        response = self.client.get(reverse("start_quiz", args=[self.quiz.id]))
        self.assertRedirects(response, reverse("student_quiz_list"), fetch_redirect_response=False)
        self.assertFalse(QuizAttempt.objects.exists())


class QuizDetailViewTests(QuizTestBase):
    """Regression: quiz_detail read quiz.deadline/start_time, which no longer
    exist, so it crashed for every non-placement quiz."""

    def test_teacher_can_open_quiz_detail_after_deadline(self):
        teacher = User.objects.create_user("t", password="pw", user_type="teacher")
        self.quiz.available_until = timezone.now() - timedelta(days=1)
        self.quiz.save()
        self.client.force_login(teacher)
        response = self.client.get(reverse("quiz_detail", args=[self.quiz.id]))
        self.assertEqual(response.status_code, 200)
