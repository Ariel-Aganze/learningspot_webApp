import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import PaymentProof, User

from .models import Course, CourseModule, Lesson, LessonProgress
from .selfpaced import embed_url


class EmbedTests(TestCase):
    def test_embeds(self):
        cases = {
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            "https://youtu.be/dQw4w9WgXcQ?t=5": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            "https://youtube.com/shorts/dQw4w9WgXcQ": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            "https://vimeo.com/123456": "https://player.vimeo.com/video/123456",
            "https://drive.google.com/file/d/abc123/view?usp=sharing": "https://drive.google.com/file/d/abc123/preview",
            "https://docs.google.com/presentation/d/xyz/edit#slide=1":
                "https://docs.google.com/presentation/d/xyz/embed?start=false&loop=false",
            "https://www.loom.com/share/0f1e2d": "https://www.loom.com/embed/0f1e2d",
        }
        for url, expected in cases.items():
            self.assertEqual(embed_url(url), expected, url)
        self.assertIsNone(embed_url("https://example.com/page"))
        self.assertIsNone(embed_url("javascript:alert(1)"))


class SelfPacedFlowTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)

        self.admin = User.objects.create_user("boss", password="pw", user_type="admin",
                                              is_staff=True, is_superuser=True)
        self.student = User.objects.create_user("stu", password="pw", user_type="student")
        self.course = Course.objects.create(
            title="English Basics", slug="english-basics", description="Learn English at your pace",
            is_self_paced=True, charge_registration_fee=False, charge_monthly_fee=False)
        self.m1 = CourseModule.objects.create(course=self.course, title="Greetings", order=1)
        self.m2 = CourseModule.objects.create(course=self.course, title="Numbers", order=2)
        self.l1 = Lesson.objects.create(module=self.m1, title="Hello video", lesson_type="video",
                                        url="https://youtu.be/dQw4w9WgXcQ", is_preview=True, order=1, duration_minutes=5)
        self.l2 = Lesson.objects.create(module=self.m1, title="Reading", lesson_type="reading",
                                        body="## Hi\n\nSay **hello**.", order=2)
        self.l3 = Lesson.objects.create(module=self.m2, title="Counting audio", lesson_type="audio",
                                        file=SimpleUploadedFile("count.mp3", b"ID3fake"), order=1)

    def test_self_paced_turns_off_placement_test_and_levels(self):
        self.assertFalse(self.course.has_placement_test)
        self.assertFalse(self.course.has_levels)

    def test_course_page_shows_outline_and_preview(self):
        html = self.client.get(reverse("course_detail", args=[self.course.slug])).content.decode()
        self.assertIn("Self-paced course", html)
        self.assertIn("Greetings", html)
        self.assertIn("Counting audio", html)
        self.assertIn(reverse("lesson_view", args=[self.course.slug, self.l1.id]), html)  # preview link
        self.assertNotIn(reverse("lesson_view", args=[self.course.slug, self.l2.id]), html)  # locked

    def test_visitor_can_open_preview_but_not_locked_lesson(self):
        r = self.client.get(reverse("lesson_view", args=[self.course.slug, self.l1.id]))
        self.assertContains(r, "youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertContains(r, "free preview")
        r = self.client.get(reverse("lesson_view", args=[self.course.slug, self.l2.id]))
        self.assertEqual(r.status_code, 302)

    def test_not_enrolled_student_is_sent_to_course_page(self):
        self.client.force_login(self.student)
        r = self.client.get(reverse("lesson_view", args=[self.course.slug, self.l2.id]))
        self.assertRedirects(r, reverse("course_detail", args=[self.course.slug]), fetch_redirect_response=False)

    def test_free_course_enroll_then_learn_and_track_progress(self):
        self.client.force_login(self.student)
        r = self.client.post(reverse("course_enroll", args=[self.course.id]))
        # After enrolling, the student lands on the lessons.
        target = r["Location"]
        r = self.client.get(target)
        self.assertRedirects(r, reverse("course_learn", args=[self.course.slug]), fetch_redirect_response=False)
        r = self.client.get(reverse("course_learn", args=[self.course.slug]))
        self.assertRedirects(r, reverse("lesson_view", args=[self.course.slug, self.l1.id]), fetch_redirect_response=False)

        r = self.client.get(reverse("lesson_view", args=[self.course.slug, self.l2.id]))
        self.assertContains(r, "<strong>hello</strong>", html=False)
        self.assertContains(r, "Mark as complete")

        r = self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l1.id]))
        self.assertRedirects(r, reverse("lesson_view", args=[self.course.slug, self.l2.id]), fetch_redirect_response=False)
        # Continue learning resumes at the first unfinished lesson.
        r = self.client.get(reverse("course_learn", args=[self.course.slug]))
        self.assertRedirects(r, reverse("lesson_view", args=[self.course.slug, self.l2.id]), fetch_redirect_response=False)

        self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l2.id]))
        r = self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l3.id]))
        self.assertRedirects(r, reverse("course_detail", args=[self.course.slug]), fetch_redirect_response=False)
        self.assertEqual(LessonProgress.objects.filter(student=self.student).count(), 3)
        html = self.client.get(reverse("course_detail", args=[self.course.slug])).content.decode()
        self.assertIn("You completed this course", html)

        self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l3.id]), {"undo": "1"})
        self.assertEqual(LessonProgress.objects.filter(student=self.student).count(), 2)

    def test_paid_course_needs_approved_payment(self):
        self.course.charge_registration_fee = True
        self.course.placement_test_price = Decimal("15000")
        self.course.save()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("lesson_view", args=[self.course.slug, self.l2.id])).status_code, 302)
        html = self.client.get(reverse("course_detail", args=[self.course.slug])).content.decode()
        self.assertIn("Price (pay once)", html)
        # Admin approves the payment proof -> lessons open.
        proof = PaymentProof.objects.create(user=self.student, course=self.course, status="pending",
                                            proof_image=SimpleUploadedFile("p.jpg", b"x"))
        self.client.force_login(self.admin)
        self.client.post(reverse("payment_approval", args=[proof.id]), {"action": "approve"})
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("lesson_view", args=[self.course.slug, self.l2.id])).status_code, 200)

    def test_lesson_files_protected(self):
        url = self.l3.file.url
        self.assertEqual(self.client.get(url).status_code, 302)  # visitor -> login
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 404)  # not enrolled
        self.client.post(reverse("course_enroll", args=[self.course.id]))
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["X-Frame-Options"], "SAMEORIGIN")

    def test_admin_builds_curriculum(self):
        self.client.force_login(self.admin)
        url = reverse("course_curriculum", args=[self.course.id])
        self.assertContains(self.client.get(url), "Hello video")
        self.client.post(url, {"action": "add_module", "title": "Week 3", "description": ""})
        m3 = CourseModule.objects.get(title="Week 3")
        self.assertEqual(m3.order, 3)
        r = self.client.post(reverse("lesson_add", args=[self.course.id]), {
            "module": m3.id, "title": "Slides", "lesson_type": "presentation",
            "url": "https://docs.google.com/presentation/d/xyz/edit", "body": "", "duration_minutes": "10"})
        self.assertEqual(r.status_code, 302)
        lesson = Lesson.objects.get(title="Slides")
        self.assertIn("presentation/d/xyz/embed", lesson.embed_url)
        # Reorder modules and lessons
        self.client.post(url, {"action": "module_up", "module_id": m3.id})
        self.assertEqual(list(self.course.modules.values_list("title", flat=True)), ["Greetings", "Week 3", "Numbers"])
        self.client.post(url, {"action": "lesson_down", "lesson_id": self.l1.id})
        self.assertEqual(list(self.m1.lessons.values_list("title", flat=True)), ["Reading", "Hello video"])
        self.client.post(url, {"action": "delete_module", "module_id": m3.id})
        self.assertFalse(Lesson.objects.filter(title="Slides").exists())

    def test_lesson_needs_content(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("lesson_add", args=[self.course.id]), {
            "module": self.m1.id, "title": "Empty video", "lesson_type": "video", "url": "", "body": ""})
        self.assertFalse(Lesson.objects.filter(title="Empty video").exists())

    def test_students_cannot_edit_curriculum(self):
        self.client.force_login(self.student)
        self.assertNotEqual(self.client.get(reverse("course_curriculum", args=[self.course.id])).status_code, 200)
        self.client.post(reverse("course_curriculum", args=[self.course.id]),
                         {"action": "delete_module", "module_id": self.m1.id})
        self.assertTrue(CourseModule.objects.filter(id=self.m1.id).exists())

    def test_course_form_self_paced_option(self):
        from .forms import CourseForm
        form = CourseForm(data={"title": "Recorded French", "description": "A recorded French course",
                                "is_self_paced": "on", "has_placement_test": "on", "has_levels": "on",
                                "charge_registration_fee": "on", "placement_test_price": "20000",
                                "is_active": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        course = form.save()
        self.assertTrue(course.is_self_paced)
        self.assertFalse(course.has_placement_test)
        self.assertFalse(course.has_levels)


class DeadlineTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.admin = User.objects.create_user("boss", password="pw", user_type="admin", is_staff=True, is_superuser=True)
        self.student = User.objects.create_user("stu", password="pw", user_type="student")
        self.course = Course.objects.create(
            title="Business English", slug="business-english", description="Recorded course",
            is_self_paced=True, charge_registration_fee=True, placement_test_price=Decimal("20000"),
            charge_monthly_fee=False, access_days=30)
        m = CourseModule.objects.create(course=self.course, title="M1")
        self.l1 = Lesson.objects.create(module=m, title="One", lesson_type="reading", body="a", order=1)
        self.l2 = Lesson.objects.create(module=m, title="Two", lesson_type="reading", body="b", order=2)

    def buy(self):
        proof = PaymentProof.objects.create(user=self.student, course=self.course, status="pending",
                                            proof_image=SimpleUploadedFile("p.jpg", b"x"))
        self.client.force_login(self.admin)
        self.client.post(reverse("payment_approval", args=[proof.id]), {"action": "approve"})
        self.client.force_login(self.student)

    def expire(self):
        from django.utils import timezone

        from .models import CourseAccess
        CourseAccess.objects.filter(student=self.student).update(expires_at=timezone.now() - timedelta(minutes=1))

    def lesson_url(self, lesson):
        return reverse("lesson_view", args=[self.course.slug, lesson.id])

    def test_purchase_starts_countdown(self):
        from .models import CourseAccess
        self.buy()
        access = CourseAccess.objects.get(student=self.student)
        self.assertEqual(access.days_left, 30)
        r = self.client.get(self.lesson_url(self.l1))
        self.assertContains(r, "30 days left")
        self.assertContains(self.client.get(reverse("course_detail", args=[self.course.slug])), "30 days left to finish")

    def test_finishing_in_time_gives_permanent_access(self):
        self.buy()
        self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l1.id]))
        r = self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l2.id]), follow=True)
        self.assertContains(r, "keep access to it forever")
        self.expire()  # deadline passes after finishing: still allowed
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 200)

    def test_not_finished_in_time_blocks_and_pay_again_renews_with_progress_kept(self):
        from .models import CourseAccess
        self.buy()
        self.client.post(reverse("lesson_complete", args=[self.course.slug, self.l1.id]))
        self.expire()
        r = self.client.get(self.lesson_url(self.l2))
        self.assertRedirects(r, reverse("course_detail", args=[self.course.slug]), fetch_redirect_response=False)
        html = self.client.get(reverse("course_detail", args=[self.course.slug])).content.decode()
        self.assertIn("Your time to finish ended", html)
        self.assertIn("Renew access (RWF 20000)", html)
        # The renewal payment page is available although an approved payment exists.
        r = self.client.get(reverse("course_enroll", args=[self.course.id]))
        self.assertEqual(r.status_code, 200)
        self.buy()
        self.assertEqual(CourseAccess.objects.filter(student=self.student).count(), 2)
        self.assertEqual(self.client.get(self.lesson_url(self.l2)).status_code, 200)
        self.assertEqual(LessonProgress.objects.filter(student=self.student).count(), 1)  # progress kept

    def test_free_course_restart(self):
        self.course.charge_registration_fee = False
        self.course.save()
        self.client.force_login(self.student)
        self.client.post(reverse("course_enroll", args=[self.course.id]))
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 200)
        self.expire()
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 302)
        self.assertContains(self.client.get(reverse("course_detail", args=[self.course.slug])), "Start again (30 more days)")
        self.client.post(reverse("course_enroll", args=[self.course.id]))
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 200)

    def test_monthly_fee_courses_have_no_deadline(self):
        self.course.charge_monthly_fee = True
        self.course.flat_monthly_price = Decimal("5000")
        self.course.full_clean()
        self.assertIsNone(self.course.access_days)

    def test_admin_sees_students_and_extends(self):
        self.buy()
        self.expire()
        self.client.force_login(self.admin)
        url = reverse("course_students", args=[self.course.id])
        self.assertContains(self.client.get(url), "Time ran out")
        self.client.post(url, {"student_id": self.student.id, "action": "extend", "days": "7"})
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 200)
        self.client.force_login(self.admin)
        self.client.post(url, {"student_id": self.student.id, "action": "remove_deadline"})
        from .models import CourseAccess
        self.assertIsNone(CourseAccess.objects.get(student=self.student).expires_at)

    def test_students_enrolled_before_deadline_existed_keep_access(self):
        # Enrolled when the course had no deadline (no access record): not affected.
        self.course.access_days = None
        self.course.save()
        self.buy()
        from .models import CourseAccess
        CourseAccess.objects.all().delete()
        self.course.access_days = 30
        self.course.save()
        self.assertEqual(self.client.get(self.lesson_url(self.l1)).status_code, 200)
