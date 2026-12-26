"""AI assistant tests. Gemini is always faked: no test calls Google or uses quota."""
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from courses.models import (Assignment, AssignmentStudent, Course, CourseLevel, CourseModule, Lesson)
from courses.enrollment import register_without_fee

from . import gemini, knowledge, limits
from .formatting import to_html
from .tools import clean_questions, clean_resources

KEY = override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-test")
QUESTIONS = {"questions": [
    {"question": "Pick the past of 'go'", "choices": ["goed", "went", "gone", "going"], "answer": 1,
     "explanation": "'Went' is the past simple."},
    {"question": "Broken", "choices": ["a", "b"], "answer": 7, "explanation": ""},
]}


def make_course(**kwargs):
    defaults = dict(description="<p>Learn to speak with confidence.</p>", placement_test_price=0,
                    charge_registration_fee=False, charge_monthly_fee=False)
    defaults.update(kwargs)
    return Course.objects.create(**defaults)


class FormattingTests(TestCase):
    def test_escapes_html_and_keeps_simple_markdown(self):
        html = to_html("**Hi** <script>alert(1)</script>\n\n- one\n- *two*\n\n1. first\n2. `code`")
        self.assertIn("<strong>Hi</strong>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("<ul><li>one</li><li><em>two</em></li></ul>", html)
        self.assertIn("<ol><li>first</li><li><code>code</code></li></ol>", html)

    def test_links_only_to_our_pages_or_the_web(self):
        html = to_html("[Courses](/courses/) [Site](https://example.com) [Bad](javascript:alert(1)) [Odd](//evil.com)")
        self.assertIn('<a href="/courses/">Courses</a>', html)
        self.assertIn('href="https://example.com" target="_blank" rel="noopener nofollow"', html)
        self.assertNotIn("javascript:", html.replace("Bad", ""))
        self.assertNotIn('href="//evil.com"', html)

    def test_quotes_cannot_break_out_of_a_link(self):
        html = to_html('[x](/a"onmouseover="alert(1))')
        self.assertNotIn('"onmouseover', html)


class FakeModels:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


@KEY
class GeminiTests(TestCase):
    def fake(self, **kwargs):
        models = FakeModels(**kwargs)
        patcher = mock.patch.object(gemini, "_get_client", return_value=SimpleNamespace(models=models))
        patcher.start()
        self.addCleanup(patcher.stop)
        return models

    def test_not_configured_without_key(self):
        with override_settings(GEMINI_API_KEY=""):
            self.assertFalse(gemini.is_configured())
            with self.assertRaises(gemini.NotConfigured):
                gemini.generate("sys", [("user", "hi")])

    def test_returns_text_and_sends_system_and_turns(self):
        models = self.fake(result=SimpleNamespace(text=" Hello! ", prompt_feedback=None))
        self.assertEqual(gemini.generate("Be nice", [("user", "hi"), ("model", "yo"), ("user", "ok")]), "Hello!")
        call = models.calls[0]
        self.assertEqual(call["model"], "gemini-test")
        self.assertEqual(call["config"].system_instruction, "Be nice")
        self.assertEqual([c.role for c in call["contents"]], ["user", "model", "user"])

    def test_json_answers_are_parsed(self):
        self.fake(result=SimpleNamespace(text='{"questions": []}', prompt_feedback=None))
        self.assertEqual(gemini.generate("s", [("user", "q")], schema={"type": "object"}), {"questions": []})

    def test_quota_errors_become_busy(self):
        from google.genai import errors
        self.fake(error=errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}))
        with self.assertRaises(gemini.Busy):
            gemini.generate("s", [("user", "q")])

    def test_other_failures_are_friendly(self):
        from google.genai import errors
        for error in (errors.ServerError(503, {"error": {"code": 503, "message": "x", "status": "UNAVAILABLE"}}),
                      errors.ClientError(400, {"error": {"code": 400, "message": "API key not valid", "status": "INVALID_ARGUMENT"}}),
                      TimeoutError("slow")):
            self.fake(error=error)
            with self.assertRaises(gemini.AssistantError) as ctx:
                gemini.generate("s", [("user", "q")])
            self.assertIn("not available", ctx.exception.user_message)

    def test_a_broken_certificate_setting_falls_back_to_certifi(self):
        import ssl
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".pem") as bad:
            bad.write("not a certificate")
            bad.flush()
            with mock.patch.dict("os.environ", {"SSL_CERT_FILE": bad.name}):
                self.assertIsInstance(gemini._ssl_context(), ssl.SSLContext)

    def test_blocked_and_empty_answers(self):
        self.fake(result=SimpleNamespace(text=None, prompt_feedback=SimpleNamespace(block_reason="SAFETY")))
        with self.assertRaises(gemini.Blocked):
            gemini.generate("s", [("user", "q")])
        self.fake(result=SimpleNamespace(text="", prompt_feedback=None))
        with self.assertRaises(gemini.AssistantError):
            gemini.generate("s", [("user", "q")])


class LimitTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.student = User.objects.create_user("stu", password="x", user_type="student")

    def request(self, user=None, ip="1.2.3.4"):
        from django.contrib.auth.models import AnonymousUser
        req = self.factory.post("/", REMOTE_ADDR=ip)
        req.user = user or AnonymousUser()
        return req

    @override_settings(AI_LIMITS={"student": 2, "visitor": 1, "staff": 5, "visitors_total": 2, "total": 100, "per_minute": 100})
    def test_people_have_daily_limits(self):
        limits.check(self.request(self.student))
        limits.check(self.request(self.student))
        with self.assertRaises(limits.LimitReached):
            limits.check(self.request(self.student))
        limits.check(self.request(ip="5.5.5.5"))
        with self.assertRaises(limits.LimitReached):
            limits.check(self.request(ip="5.5.5.5"))
        limits.check(self.request(ip="6.6.6.6"))
        with self.assertRaises(limits.LimitReached) as ctx:   # all visitors together
            limits.check(self.request(ip="7.7.7.7"))
        self.assertIn("all it can for today", ctx.exception.user_message)

    @override_settings(AI_LIMITS={"student": 10, "visitor": 10, "staff": 10, "visitors_total": 10, "total": 1, "per_minute": 10})
    def test_a_refused_request_is_not_counted(self):
        limits.check(self.request(self.student))
        with self.assertRaises(limits.LimitReached):
            limits.check(self.request(self.student))
        self.assertEqual(limits.used_today(self.request(self.student)), 1)

    def test_visitor_ip_is_stored_hashed(self):
        limits.check(self.request(ip="9.9.9.9"))
        from .models import Usage
        keys = list(Usage.objects.values_list("key", flat=True))
        self.assertFalse(any("9.9.9.9" in k for k in keys))
        self.assertTrue(any(k.startswith("ip:") for k in keys))

    def test_rightmost_forwarded_address_is_used(self):
        req = self.factory.post("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 8.8.8.8", REMOTE_ADDR="10.0.0.1")
        self.assertEqual(limits.client_ip(req), "8.8.8.8")


class KnowledgeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.levelled = make_course(title="Spoken English", charge_registration_fee=True,
                                    placement_test_price=Decimal("10000"), charge_monthly_fee=True,
                                    has_levels=True, has_placement_test=True)
        CourseLevel.objects.create(course=self.levelled, level="beginner", description="b", price=Decimal("25000"))
        self.free = make_course(title="Free Digital Basics", is_self_paced=True)
        self.program = make_course(title="Team English", is_organization_program=True,
                                   price_per_employee=Decimal("80000"))
        make_course(title="Old course", is_active=False)

    def test_public_facts_list_courses_prices_and_programs(self):
        facts = knowledge.public_facts()
        self.assertIn("### Spoken English", facts)
        self.assertIn("registration fee 10,000 RWF", facts)
        self.assertIn("Beginner 25,000 RWF", facts)
        self.assertIn("Placement test: yes", facts)
        self.assertIn("Price: FREE", facts)
        self.assertIn("Learn to speak with confidence.", facts)
        self.assertNotIn("<p>", facts)
        self.assertIn("Price per employee: 80,000 RWF", facts)
        self.assertIn(reverse("organization_program_enroll", args=[self.program.id]), facts)
        self.assertNotIn("Old course", facts)
        self.assertIn("+250 796 954 367", facts)

    def test_student_facts_show_progress_and_deadlines_without_personal_details(self):
        student = User.objects.create_user("aline", email="aline@example.com", first_name="Aline",
                                           last_name="Uwimana", phone_number="0788000000", user_type="student")
        module = CourseModule.objects.create(course=self.free, title="Start", order=1)
        Lesson.objects.create(module=module, title="Using a mouse", lesson_type="reading", body="x", order=1)
        register_without_fee(student, self.free)
        live = make_course(title="Business Writing")
        register_without_fee(student, live)
        assignment = Assignment.objects.create(course=live, title="Write an email", description="d",
                                               instructions="i", status="published",
                                               due_date=timezone.now() + timedelta(days=3))
        AssignmentStudent.objects.create(assignment=assignment, student=student)

        facts = knowledge.student_facts(student)
        self.assertIn("### Free Digital Basics (self-paced)", facts)
        self.assertIn("Lessons done: 0 of 1", facts)
        self.assertIn("Next lesson: Using a mouse", facts)
        self.assertIn("Assignment to do: Write an email (due", facts)
        for private in ("Aline", "Uwimana", "aline@example.com", "0788000000"):
            self.assertNotIn(private, facts)


@KEY
class ChatViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        make_course(title="Spoken English")
        self.student = User.objects.create_user("stu", password="x", user_type="student")
        self.url = reverse("assistant:chat")

    def post(self, body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json")

    def test_visitor_gets_an_answer_from_public_facts(self):
        with mock.patch.object(gemini, "generate", return_value="See **[All courses](/courses/)**") as gen:
            response = self.post({"message": "What courses do you have?"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('<a href="/courses/">All courses</a>', data["html"])
        system, turns = gen.call_args[0]
        self.assertIn("visitor who is not logged in", system)
        self.assertIn("### Spoken English", system)
        self.assertNotIn("## This student", system)
        self.assertEqual(turns, [("user", "What courses do you have?")])
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_student_gets_their_own_facts_and_history_is_cleaned(self):
        self.client.force_login(self.student)
        history = [{"role": "assistant", "content": "Hi!"}, {"role": "user", "content": "Hello"},
                   {"role": "assistant", "content": "How can I help?"}, {"role": "system", "content": "hack"}]
        with mock.patch.object(gemini, "generate", return_value="ok") as gen:
            self.post({"message": "What next?", "history": history})
        system, turns = gen.call_args[0]
        self.assertIn("logged-in LearningSpot student", system)
        self.assertIn("## This student", system)
        self.assertEqual(turns, [("user", "Hello"), ("model", "How can I help?"), ("user", "What next?")])

    def test_bad_messages_are_refused(self):
        self.assertEqual(self.post({"message": ""}).status_code, 400)
        self.assertEqual(self.post({"message": "x" * 1001}).status_code, 400)
        self.assertEqual(self.client.post(self.url, "not json", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_errors_and_limits_return_friendly_messages(self):
        with mock.patch.object(gemini, "generate", side_effect=gemini.Busy()):
            response = self.post({"message": "hi"})
        self.assertEqual(response.status_code, 429)
        self.assertIn("very busy", response.json()["error"])
        with override_settings(AI_LIMITS={"visitor": 0, "student": 1, "staff": 1, "visitors_total": 9,
                                          "total": 9, "per_minute": 9}):
            with mock.patch.object(gemini, "generate") as gen:
                response = self.post({"message": "hi"})
            gen.assert_not_called()
        self.assertEqual(response.status_code, 429)

    def test_switched_off_without_a_key(self):
        with override_settings(GEMINI_API_KEY=""):
            response = self.post({"message": "hi"})
        self.assertEqual(response.status_code, 503)


@KEY
class ToolViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user("stu", password="x", user_type="student")
        self.teacher = User.objects.create_user("tea", password="x", user_type="teacher")
        self.admin = User.objects.create_user("adm", password="x", user_type="admin", is_staff=True)
        self.course = make_course(title="Free Digital Basics", is_self_paced=True)
        module = CourseModule.objects.create(course=self.course, title="Start", order=1)
        self.lesson = Lesson.objects.create(module=module, title="Using a mouse", lesson_type="reading",
                                            body="<p>Click with the <b>left</b> button.</p>", order=1)

    def tool(self, name, data):
        return self.client.post(reverse("assistant:tool", args=[name]), {f"{name}-{k}": v for k, v in data.items()})

    def test_student_explain_tool(self):
        self.client.force_login(self.student)
        with mock.patch.object(gemini, "generate", return_value="It means **this**.") as gen:
            response = self.tool("explain", {"topic": "Present perfect", "style": "examples", "level": "beginner",
                                             "language": "French"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("<strong>this</strong>", response.json()["html"])
        prompt = gen.call_args[0][1][0][1]
        self.assertIn("Present perfect", prompt)
        self.assertIn("French", prompt)

    def test_practice_questions_are_checked_and_interactive(self):
        self.client.force_login(self.student)
        with mock.patch.object(gemini, "generate", return_value=QUESTIONS):
            html = self.tool("practice", {"topic": "Past simple", "level": "beginner", "count": 5,
                                          "language": "English"}).json()["html"]
        self.assertIn("Pick the past of", html)
        self.assertNotIn("Broken", html)          # invalid answer index dropped
        self.assertIn('data-answer="1"', html)
        self.assertIn("hidden", html)              # explanation shown after answering
        self.assertNotIn("Copy as text", html)

    def test_study_plan_uses_the_students_courses(self):
        register_without_fee(self.student, self.course)
        self.client.force_login(self.student)
        with mock.patch.object(gemini, "generate", return_value="Monday: lesson 1") as gen:
            response = self.tool("plan", {"course": self.course.id, "days": 3, "minutes": 20, "language": "English"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Next lesson: Using a mouse", gen.call_args[0][1][0][1])
        other = make_course(title="Not mine")
        response = self.tool("plan", {"course": other.id, "days": 3, "minutes": 20, "language": "English"})
        self.assertEqual(response.status_code, 400)

    def test_resources_become_search_links(self):
        self.client.force_login(self.student)
        result = {"items": [{"kind": "video", "title": "Email basics", "why": "Clear", "search": "formal email english"},
                            {"kind": "podcast", "title": "x", "why": "", "search": "a&b"}]}
        with mock.patch.object(gemini, "generate", return_value=result):
            html = self.tool("resources", {"topic": "Emails", "level": "beginner", "language": "English"}).json()["html"]
        self.assertIn("https://www.youtube.com/results?search_query=formal+email+english", html)
        self.assertIn("https://www.google.com/search?q=a%26b", html)

    def test_teacher_quiz_tool_and_who_can_use_what(self):
        self.client.force_login(self.teacher)
        with mock.patch.object(gemini, "generate", return_value=QUESTIONS):
            response = self.tool("quiz", {"material": "Past simple", "level": "beginner", "count": 5,
                                          "kind": "multiple_choice", "language": "English"})
        html = response.json()["html"]
        self.assertIn("Copy as text", html)
        self.assertIn("Answer: B", html)
        self.assertIn("is-right", html)
        self.assertEqual(self.tool("plan", {"course": 1}).status_code, 403)
        self.client.force_login(self.student)
        self.assertEqual(self.tool("quiz", {"material": "x"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("assistant:tool", args=["nope"])).status_code, 404)

    def test_invalid_form_and_login(self):
        self.client.force_login(self.student)
        response = self.tool("explain", {"topic": "", "style": "simple", "level": "beginner", "language": "English"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("required", response.json()["error"])
        self.client.logout()
        self.assertEqual(self.tool("explain", {"topic": "x"}).status_code, 302)

    def test_lesson_help_needs_access(self):
        url = reverse("assistant:lesson_help", args=[self.lesson.id])
        self.client.force_login(self.student)
        with mock.patch.object(gemini, "generate", return_value="Use the left button."):
            self.assertEqual(self.client.post(url, {"mode": "simpler"}).status_code, 403)
            register_without_fee(self.student, self.course)
            response = self.client.post(url, {"mode": "simpler"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("left button", response.json()["html"])
        with mock.patch.object(gemini, "generate", return_value=QUESTIONS) as gen:
            html = self.client.post(url, {"mode": "practice"}).json()["html"]
        self.assertIn("Pick the past of", html)
        self.assertIn("Click with the left button.", gen.call_args[0][1][0][1])
        self.assertEqual(self.client.post(url, {"mode": "other"}).status_code, 400)

    def test_lesson_page_shows_the_help_panel(self):
        register_without_fee(self.student, self.course)
        self.client.force_login(self.student)
        html = self.client.get(reverse("lesson_view", args=[self.course.slug, self.lesson.id])).content.decode()
        self.assertIn("Need help with this lesson?", html)
        with override_settings(GEMINI_API_KEY=""):
            html = self.client.get(reverse("lesson_view", args=[self.course.slug, self.lesson.id])).content.decode()
        self.assertNotIn("Need help with this lesson?", html)


@KEY
class PageTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu", password="x", user_type="student", first_name="Pat")
        self.teacher = User.objects.create_user("tea", password="x", user_type="teacher")
        self.admin = User.objects.create_user("adm", password="x", user_type="admin", is_staff=True)

    def test_student_study_helper(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("assistant:study")).content.decode()
        self.assertIn("Study helper", html)
        for title in ("Explain it another way", "Practice questions", "My study plan", "Extra videos"):
            self.assertIn(title, html)
        self.assertIn("Enroll in a course first", html)
        self.assertEqual(self.client.get(reverse("assistant:teach")).status_code, 403)
        self.assertEqual(self.client.get(reverse("assistant:usage")).status_code, 403)

    def test_teacher_tools(self):
        self.client.force_login(self.teacher)
        html = self.client.get(reverse("assistant:teach")).content.decode()
        self.assertIn("AI teaching tools", html)
        self.assertIn("Quiz questions", html)
        self.assertRedirects(self.client.get(reverse("assistant:study")), reverse("assistant:teach"))
        self.assertEqual(self.client.get(reverse("assistant:usage")).status_code, 403)

    def test_admin_usage_page(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("assistant:usage")).content.decode()
        self.assertIn("Requests today", html)
        self.assertIn("gemini-test", html)
        with override_settings(GEMINI_API_KEY=""):
            html = self.client.get(reverse("assistant:usage")).content.decode()
        self.assertIn("Not switched on", html)

    def test_website_chat_bubble_for_visitors_and_students_only(self):
        html = self.client.get(reverse("course_list")).content.decode()
        self.assertIn("data-ai-chat", html)
        self.assertIn("Training for my organization", html)
        self.client.force_login(self.teacher)
        self.assertNotIn("data-ai-chat", self.client.get(reverse("course_list")).content.decode())
        self.client.logout()
        with override_settings(GEMINI_API_KEY=""):
            self.assertNotIn("data-ai-chat", self.client.get(reverse("course_list")).content.decode())

    def test_student_portal_assistant_is_switched_on(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("student_dashboard")).content.decode()
        self.assertIn(f'data-endpoint="{reverse("assistant:chat")}"', html)
        self.assertNotIn("Coming soon", html)
        self.assertIn("Study helper", html)
        with override_settings(GEMINI_API_KEY=""):
            html = self.client.get(reverse("student_dashboard")).content.decode()
        self.assertIn('data-endpoint=""', html)


class CleanerTests(TestCase):
    def test_clean_questions_and_resources_drop_bad_items(self):
        self.assertEqual(len(clean_questions(QUESTIONS)), 1)
        self.assertEqual(clean_questions(None), [])
        self.assertEqual(clean_resources({"items": [{"kind": "video", "title": "", "search": ""}]}), [])
