from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import CoursePeriod, PaymentProof, User
from courses.models import Course


def make_course(title="English", slug="english"):
    return Course.objects.create(
        title=title, slug=slug, description="d", placement_test_price=0, charge_registration_fee=False
    )


class UserModelTests(TestCase):
    def test_user_type_helpers(self):
        t = User.objects.create_user("t", password="x", user_type="teacher")
        s = User.objects.create_user("s", password="x")
        self.assertTrue(t.is_teacher())
        self.assertTrue(s.is_student())

    def test_past_end_date_deactivates_user(self):
        u = User.objects.create_user(
            "u", password="x", end_date=timezone.now().date() - timedelta(days=1)
        )
        self.assertFalse(u.is_active)


class CourseAccessMiddlewareTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user("stu", password="pw")
        self.course = make_course()
        self.client.force_login(self.student)
        self.url = reverse("student_course_dashboard", kwargs={"slug": self.course.slug})

    def test_expired_course_period_redirects_to_dashboard(self):
        today = timezone.now().date()
        CoursePeriod.objects.create(
            student=self.student,
            course=self.course,
            start_date=today - timedelta(days=30),
            end_date=today - timedelta(days=1),
        )
        response = self.client.get(self.url)
        self.assertRedirects(
            response, reverse("student_dashboard"), fetch_redirect_response=False
        )

    def test_unknown_course_is_not_blocked_by_middleware(self):
        # Course.DoesNotExist must not be treated as an internal error; the
        # view is responsible for the 404.
        url = reverse("student_course_dashboard", kwargs={"slug": "nope"})
        response = self.client.get(url)
        self.assertNotEqual(response.get("Location"), reverse("student_dashboard"))


@override_settings(INACTIVE_SESSION_TIMEOUT=60)
class SessionSecurityMiddlewareTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("idle", password="pw")
        self.client.force_login(self.user)

    def _set_last_activity(self, seconds_ago):
        session = self.client.session
        session["last_activity"] = (
            timezone.now() - timedelta(seconds=seconds_ago)
        ).isoformat()
        session.save()

    def test_inactive_session_is_logged_out(self):
        self._set_last_activity(120)
        self.client.get(reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_active_session_stays_logged_in(self):
        self._set_last_activity(10)
        self.client.get(reverse("home"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_no_absolute_cap_by_default(self):
        session = self.client.session
        session["session_start_time"] = (timezone.now() - timedelta(days=1)).isoformat()
        session.save()
        self._set_last_activity(10)
        self.client.get(reverse("home"))
        self.assertIn("_auth_user_id", self.client.session)

    @override_settings(MAX_SESSION_DURATION=3600)
    def test_absolute_cap_when_configured(self):
        session = self.client.session
        session["session_start_time"] = (timezone.now() - timedelta(hours=2)).isoformat()
        session.save()
        self._set_last_activity(10)
        self.client.get(reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ProtectedMediaTests(TestCase):
    def setUp(self):
        import tempfile

        self.media_dir = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_dir)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.owner = User.objects.create_user("owner", password="pw")
        self.other = User.objects.create_user("other", password="pw")
        self.teacher = User.objects.create_user("teach", password="pw", user_type="teacher")
        self.admin = User.objects.create_user("adm", password="pw", is_staff=True)
        course = make_course()
        self.proof = PaymentProof.objects.create(
            user=self.owner,
            course=course,
            proof_image=SimpleUploadedFile("p.png", b"img", content_type="image/png"),
        )
        self.url = self.proof.proof_image.url

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_owner_can_view_payment_proof(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"img")

    def test_other_student_cannot_view_payment_proof(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_teacher_cannot_view_payment_proof(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_admin_can_view_payment_proof(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_path_traversal_blocked(self):
        self.client.force_login(self.admin)
        response = self.client.get("/media/../manage.py")
        self.assertNotEqual(response.status_code, 200)


class AdminDashboardDatesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            "boss", password="pw", user_type="admin", is_staff=True, is_superuser=True
        )
        self.client.force_login(self.admin)

    def test_students_and_teachers_show_joined_date_and_new_badge(self):
        old = User.objects.create_user("old", password="pw")
        old.date_joined = timezone.make_aware(timezone.datetime(2023, 3, 14, 10, 0))
        old.save()
        User.objects.create_user("fresh", password="pw")
        User.objects.create_user("teach", password="pw", user_type="teacher")
        html = self.client.get(reverse("admin_dashboard")).content.decode()
        self.assertIn("<th>Joined</th>", html)
        self.assertIn("Mar 14, 2023", html)
        self.assertIn(">New</span>", html)

    def test_navbar_shows_pending_enrollments(self):
        student = User.objects.create_user("stu", password="pw")
        PaymentProof.objects.create(
            user=student, course=make_course(),
            proof_image=SimpleUploadedFile("p.png", b"x", content_type="image/png"),
        )
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn("New enrollments to review", html)


class UserEditJoinedDateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            "boss", password="pw", user_type="admin", is_staff=True, is_superuser=True
        )
        self.student = User.objects.create_user("stu", password="pw", email="s@example.com")
        self.client.force_login(self.admin)
        self.url = reverse("edit_user", args=[self.student.id])

    def _post(self, joined_on):
        return self.client.post(self.url, {
            "username": "stu", "first_name": "S", "last_name": "T",
            "email": "s@example.com", "phone_number": "", "joined_on": joined_on,
        })

    def test_admin_can_backdate_joined_date(self):
        self._post("2022-09-01")
        self.student.refresh_from_db()
        self.assertEqual(timezone.localtime(self.student.date_joined).date().isoformat(), "2022-09-01")

    def test_future_joined_date_rejected(self):
        future = (timezone.localdate() + timedelta(days=5)).isoformat()
        response = self._post(future)
        self.assertContains(response, "cannot be in the future")
        self.student.refresh_from_db()
        self.assertNotEqual(timezone.localtime(self.student.date_joined).date().isoformat(), future)


class OrganizationPageTests(TestCase):
    """The organization list and the per-organization management page."""

    def setUp(self):
        from accounts.models import Organization
        from courses.models import Course
        self.admin = User.objects.create_user("boss", password="pw", user_type="admin",
                                              is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        today = timezone.now().date()
        self.org = Organization.objects.create(
            name="Acme Ltd", contact_person="Jane", contact_email="jane@acme.example",
            start_date=today, end_date=today + timedelta(days=30))
        Organization.objects.create(name="Beta Co", contact_person="Bob", contact_email="b@beta.example")
        self.course = Course.objects.create(title="English", slug="english", description="d",
                                            charge_registration_fee=False)
        self.course2 = Course.objects.create(title="French", slug="french", description="d",
                                             charge_registration_fee=False)
        self.teacher = User.objects.create_user("t1", password="pw", user_type="teacher",
                                                first_name="Tess", last_name="Teach")
        self.url = reverse("organization_detail", args=[self.org.id])

    def add_student(self, **over):
        data = {"action": "add_student", "first_name": "Ann", "last_name": "Lee",
                "email": "ann@acme.example", "password": "secret123", "student_id": "ACME1",
                "proficiency_level": "beginner", "assigned_teacher": self.teacher.id,
                "courses": [self.course.id]}
        data.update(over)
        return self.client.post(self.url, data)

    def test_list_shows_organizations_linking_to_their_page(self):
        html = self.client.get(reverse("organization_list")).content.decode()
        self.assertIn("Acme Ltd", html)
        self.assertIn("Beta Co", html)
        self.assertIn(self.url, html)
        self.assertIn("Not set", html)  # Beta has no training period

    def test_list_search_and_filter(self):
        html = self.client.get(reverse("organization_list"), {"search": "beta"}).content.decode()
        self.assertIn("Beta Co", html)
        self.assertNotIn("Acme Ltd", html)
        html = self.client.get(reverse("organization_list"), {"status": "no_period"}).content.decode()
        self.assertIn("Beta Co", html)
        self.assertNotIn("Acme Ltd", html)

    def test_add_student_from_organization_page(self):
        from accounts.models import StudentCourseAssignment, StudentProfile
        response = self.add_student()
        self.assertRedirects(response, self.url + "#students", fetch_redirect_response=False)
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.assertEqual(profile.organization, self.org)
        self.assertTrue(profile.has_free_access)
        from accounts.teaching import teacher_for
        self.assertEqual(teacher_for(profile.user, self.course), self.teacher)
        self.assertIsNone(teacher_for(profile.user, self.course2))
        self.assertTrue(profile.user.check_password("secret123"))
        self.assertTrue(StudentCourseAssignment.objects.filter(student=profile.user, course=self.course).exists())
        html = self.client.get(self.url).content.decode()
        self.assertIn("Ann Lee", html)
        self.assertIn("ACME1", html)

    def test_add_student_rejects_duplicate_email(self):
        User.objects.create_user("someone", email="ann@acme.example", password="pw")
        self.add_student()
        self.assertEqual(User.objects.filter(email__iexact="ann@acme.example").count(), 1)

    def test_edit_student_changes_details_and_courses(self):
        from accounts.models import StudentCourseAssignment, StudentProfile
        self.add_student()
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.client.post(self.url, {
            "action": "update_student", "profile_id": profile.id, "first_name": "Anna",
            "last_name": "Lee", "email": "anna@acme.example", "student_id": "ACME9",
            "proficiency_level": "advanced", "assigned_teacher": "", "courses": [self.course2.id],
        })
        profile.refresh_from_db()
        self.assertEqual(profile.user.first_name, "Anna")
        self.assertEqual(profile.user.email, "anna@acme.example")
        self.assertEqual(profile.user.username, "anna@acme.example")
        self.assertEqual(profile.student_id, "ACME9")
        from accounts.teaching import teacher_for
        self.assertEqual(teacher_for(profile.user, self.course), self.teacher)  # editing details keeps teachers
        self.assertFalse(profile.is_active)  # switch was off
        courses = set(StudentCourseAssignment.objects.filter(student=profile.user).values_list("course_id", flat=True))
        self.assertEqual(courses, {self.course2.id})

    def test_remove_student_keeps_account(self):
        from accounts.models import StudentCourseAssignment, StudentProfile
        self.add_student()
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.client.post(self.url, {"action": "remove_student", "profile_id": profile.id})
        profile.refresh_from_db()
        self.assertIsNone(profile.organization)
        self.assertFalse(profile.has_free_access)
        self.assertFalse(StudentCourseAssignment.objects.filter(student=profile.user).exists())
        self.assertTrue(User.objects.filter(email="ann@acme.example").exists())

    def test_delete_student_account(self):
        from accounts.models import StudentProfile
        self.add_student()
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.client.post(self.url, {"action": "delete_student", "profile_id": profile.id})
        self.assertFalse(User.objects.filter(email="ann@acme.example").exists())

    def test_cannot_touch_student_of_another_organization(self):
        from accounts.models import Organization, StudentProfile
        self.add_student()
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        other = Organization.objects.get(name="Beta Co")
        self.client.post(reverse("organization_detail", args=[other.id]),
                         {"action": "delete_student", "profile_id": profile.id})
        self.assertTrue(User.objects.filter(email="ann@acme.example").exists())

    def test_update_information_and_period(self):
        self.client.post(self.url, {
            "action": "update_info", "name": "Acme Group", "contact_person": "Jane",
            "contact_email": "jane@acme.example", "contact_phone": "0788", "contact_position": "HR",
            "number_of_students": "40", "is_active": "on",
            "start_date": "2027-01-01", "end_date": "2027-06-30",
        })
        self.org.refresh_from_db()
        self.assertEqual(self.org.name, "Acme Group")
        self.assertEqual(self.org.number_of_students, 40)
        self.assertEqual(str(self.org.end_date), "2027-06-30")

    def test_update_information_rejects_end_before_start(self):
        self.client.post(self.url, {
            "action": "update_info", "name": "Acme Ltd", "contact_person": "Jane",
            "contact_email": "jane@acme.example", "number_of_students": "0", "is_active": "on",
            "start_date": "2027-06-30", "end_date": "2027-01-01",
        })
        self.org.refresh_from_db()
        self.assertNotEqual(str(self.org.end_date), "2027-01-01")

    def test_old_manage_students_url_redirects_to_page(self):
        response = self.client.get(reverse("update_organization_with_students", args=[self.org.id]))
        self.assertRedirects(response, self.url + "#students", fetch_redirect_response=False)

    def test_non_admin_cannot_open_or_post(self):
        student = User.objects.create_user("stu", password="pw")
        self.client.force_login(student)
        self.assertNotEqual(self.client.get(self.url).status_code, 200)
        self.client.post(self.url, {"action": "toggle_status"})
        self.org.refresh_from_db()
        self.assertTrue(self.org.is_active)

    # --- per-student training period and price ---

    def test_student_own_period_overrides_organization(self):
        from accounts.models import Organization, StudentProfile
        beta = Organization.objects.get(name="Beta Co")  # no organization period
        url = reverse("organization_detail", args=[beta.id])
        today = timezone.now().date()
        self.client.post(url, {"action": "add_student", "first_name": "Kim", "last_name": "Ng",
                               "email": "kim@beta.example", "password": "secret123",
                               "training_start_date": str(today - timedelta(days=1)),
                               "training_end_date": str(today + timedelta(days=10)),
                               "courses": [self.course.id]})
        self.client.post(url, {"action": "add_student", "first_name": "Lou", "last_name": "Ng",
                               "email": "lou@beta.example", "password": "secret123"})
        kim = StudentProfile.objects.get(user__email="kim@beta.example")
        lou = StudentProfile.objects.get(user__email="lou@beta.example")
        self.assertTrue(kim.has_own_training_period)
        self.assertTrue(kim.has_active_training)
        self.assertFalse(lou.has_active_training)
        html = self.client.get(url).content.decode()
        self.assertIn("1 student has no training period", html)
        self.assertIn("Set per student", html)

    def test_student_without_own_period_uses_organization(self):
        from accounts.models import StudentProfile
        self.add_student()
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.assertFalse(profile.has_own_training_period)
        self.assertEqual(profile.training_period, (self.org.start_date, self.org.end_date))
        self.assertTrue(profile.has_active_training)

    def test_expired_own_period_blocks_even_if_organization_active(self):
        from accounts.models import StudentProfile
        today = timezone.now().date()
        self.add_student(training_start_date=str(today - timedelta(days=60)),
                         training_end_date=str(today - timedelta(days=1)))
        profile = StudentProfile.objects.get(user__email="ann@acme.example")
        self.assertFalse(profile.has_active_training)

    def test_student_period_needs_both_dates_in_order(self):
        from accounts.models import StudentProfile
        self.add_student(training_start_date="2027-01-01")
        self.assertFalse(StudentProfile.objects.filter(user__email="ann@acme.example").exists())
        self.add_student(training_start_date="2027-02-01", training_end_date="2027-01-01")
        self.assertFalse(StudentProfile.objects.filter(user__email="ann@acme.example").exists())

    def test_price_per_student_and_override(self):
        from decimal import Decimal
        from accounts.models import StudentProfile
        self.org.price_per_student = Decimal("50000")
        self.org.save()
        self.add_student()
        self.add_student(email="bo@acme.example", first_name="Bo", student_id="ACME2", training_price="30000")
        ann = StudentProfile.objects.get(user__email="ann@acme.example")
        bo = StudentProfile.objects.get(user__email="bo@acme.example")
        self.assertEqual(ann.effective_training_price, Decimal("50000"))
        self.assertEqual(bo.effective_training_price, Decimal("30000"))
        self.assertEqual(self.org.amount_due(), Decimal("80000"))
        html = self.client.get(self.url).content.decode()
        self.assertIn("RWF 80,000", html)
        self.assertIn("Own price", html)

    def test_negative_student_price_rejected(self):
        from accounts.models import StudentProfile
        self.add_student(training_price="-5")
        self.assertFalse(StudentProfile.objects.filter(user__email="ann@acme.example").exists())

    def test_organization_price_saved_from_information_tab(self):
        self.client.post(self.url, {
            "action": "update_info", "name": "Acme Ltd", "contact_person": "Jane",
            "contact_email": "jane@acme.example", "number_of_students": "0", "is_active": "on",
            "start_date": str(self.org.start_date), "end_date": str(self.org.end_date),
            "price_per_student": "45000",
        })
        self.org.refresh_from_db()
        self.assertEqual(int(self.org.price_per_student), 45000)


class TeacherPerCourseTests(TestCase):
    def setUp(self):
        from courses.models import Course
        from accounts.models import PaymentProof, StudentProfile
        self.admin = User.objects.create_user("boss", password="pw", user_type="admin", is_staff=True, is_superuser=True)
        self.student = User.objects.create_user("stu", password="pw", user_type="student", first_name="Sam")
        StudentProfile.objects.create(user=self.student)
        self.t1 = User.objects.create_user("t1", password="pw", user_type="teacher", first_name="Tina")
        self.t2 = User.objects.create_user("t2", password="pw", user_type="teacher", first_name="Theo")
        self.english = Course.objects.create(title="English", slug="english", description="d", charge_registration_fee=False)
        self.french = Course.objects.create(title="French", slug="french", description="d", charge_registration_fee=False)
        for course in (self.english, self.french):
            PaymentProof.objects.create(user=self.student, course=course, status="approved")
        self.url = reverse("assign_teacher", args=[self.student.id])

    def test_enrolling_does_not_assign_a_teacher(self):
        from accounts.models import TeacherAssignment
        from courses.models import Course
        course = Course.objects.create(title="Spanish", slug="spanish", description="d", charge_registration_fee=False)
        self.client.force_login(self.student)
        self.client.post(reverse("course_enroll", args=[course.id]))
        self.assertFalse(TeacherAssignment.objects.exists())

    def test_admin_sets_a_different_teacher_per_course(self):
        from accounts.teaching import students_of, teacher_for, teaches
        self.client.force_login(self.admin)
        html = self.client.get(self.url).content.decode()
        self.assertIn("English", html)
        self.assertIn("French", html)
        self.client.post(self.url, {f"teacher_{self.english.id}": self.t1.id, f"teacher_{self.french.id}": self.t2.id})
        self.assertEqual(teacher_for(self.student, self.english), self.t1)
        self.assertEqual(teacher_for(self.student, self.french), self.t2)
        self.assertTrue(teaches(self.t1, self.student, self.english))
        self.assertFalse(teaches(self.t1, self.student, self.french))
        self.assertIn(self.student, students_of(self.t2, self.french))
        self.assertNotIn(self.student, students_of(self.t2, self.english))
        # Change one, clear the other
        self.client.post(self.url, {f"teacher_{self.english.id}": self.t2.id, f"teacher_{self.french.id}": ""})
        self.assertEqual(teacher_for(self.student, self.english), self.t2)
        self.assertIsNone(teacher_for(self.student, self.french))

    def test_teacher_dashboard_lists_only_their_students_with_courses(self):
        from accounts.teaching import set_teacher
        set_teacher(self.student, self.french, self.t2)
        self.client.force_login(self.t2)
        html = self.client.get(reverse("teacher_dashboard")).content.decode()
        self.assertIn("Sam", html)
        self.client.force_login(self.t1)
        html = self.client.get(reverse("teacher_dashboard")).content.decode()
        self.assertNotIn("stu@", html)
        self.assertEqual(self.client.get(reverse("send_timesheet", args=[self.student.id])).status_code, 302)

    def test_student_sees_teacher_per_course(self):
        from accounts.teaching import set_teacher
        set_teacher(self.student, self.english, self.t1)
        set_teacher(self.student, self.french, self.t2)
        self.client.force_login(self.student)
        html = self.client.get(reverse("student_dashboard")).content.decode()
        self.assertIn("English:", html)
        self.assertIn("Tina", html)
        self.assertIn("Theo", html)

    def test_students_cannot_assign(self):
        self.client.force_login(self.student)
        self.client.post(self.url, {f"teacher_{self.english.id}": self.t1.id})
        from accounts.models import TeacherAssignment
        self.assertFalse(TeacherAssignment.objects.exists())


@override_settings(ADMINS=[("Office", "office@learningspot.example")])
class SignupAdminEmailTests(TestCase):
    def test_admin_is_emailed_when_a_student_signs_up(self):
        from django.core import mail
        User.objects.create_user("boss", email="boss@learningspot.example", password="pw", user_type="admin")
        response = self.client.post(reverse("signup"), {
            "username": "newkid", "email": "newkid@example.com", "first_name": "New", "last_name": "Kid",
            "password1": "S3cure-pass-123", "password2": "S3cure-pass-123",
        })
        self.assertEqual(response.status_code, 302)
        admin_mails = [m for m in mail.outbox if "New User Registration" in m.subject]
        recipients = sorted(r for m in admin_mails for r in m.to)
        self.assertEqual(recipients, ["boss@learningspot.example", "office@learningspot.example"])
        body = admin_mails[0].alternatives[0][0] if admin_mails[0].alternatives else admin_mails[0].body
        self.assertIn("newkid@example.com", body)
        self.assertNotIn("newkid@example.com", recipients)


class StudentPortalTests(TestCase):
    """Students get the sidebar portal on private pages, the website on public ones."""

    def setUp(self):
        self.student = User.objects.create_user("pat", password="pw", user_type="student", first_name="Pat")
        self.teacher = User.objects.create_user("tom", password="pw", user_type="teacher")

    def test_dashboard_uses_sidebar_without_footer(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("student_dashboard")).content.decode()
        self.assertIn('class="ls-side"', html)
        self.assertIn("Welcome back, Pat.", html)
        self.assertIn("Go to website", html)
        self.assertIn("LearningSpot AI Assistant", html)
        self.assertNotIn('<footer class="ls-footer">', html)
        self.assertNotIn('id="lsAssistant"', html)  # the assistant is inline here, not in a drawer

    def test_other_student_pages_get_the_assistant_drawer(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("update_profile")).content.decode()
        self.assertIn('class="ls-side"', html)
        self.assertIn('id="lsAssistant"', html)

    def test_public_pages_keep_the_website_layout(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("course_list")).content.decode()
        self.assertNotIn('class="ls-side"', html)
        self.assertIn('<footer class="ls-footer">', html)

    def test_teachers_get_their_own_sidebar(self):
        self.client.force_login(self.teacher)
        html = self.client.get(reverse("teacher_dashboard")).content.decode()
        self.assertIn('ls-side--teacher', html)
        self.assertIn("My students", html)
        self.assertNotIn("LearningSpot AI Assistant", html)
        self.assertNotIn('<footer class="ls-footer">', html)

    @override_settings(GEMINI_API_KEY="test-key")
    def test_free_chat_turns_on_with_a_gemini_key(self):
        self.client.force_login(self.student)
        html = self.client.get(reverse("student_dashboard")).content.decode()
        self.assertIn(f'data-endpoint="{reverse("assistant:chat")}"', html)
        self.assertNotIn("Coming soon", html)


class AdminPortalTests(TestCase):
    """Admins get the sidebar on their pages; the dashboard opens on an overview."""

    def setUp(self):
        self.admin = User.objects.create_user("boss", password="pw", is_staff=True, first_name="Ada")
        self.client.force_login(self.admin)

    def test_dashboard_has_sidebar_overview_and_no_footer(self):
        html = self.client.get(reverse("admin_dashboard")).content.decode()
        self.assertIn('ls-side--admin', html)
        self.assertIn('id="overview"', html)
        self.assertIn("Quick actions", html)
        self.assertIn("Payment queue", html)
        self.assertNotIn('<footer class="ls-footer">', html)

    def test_management_pages_use_the_portal_but_public_ones_do_not(self):
        self.assertIn('ls-side--admin', self.client.get(reverse("news:manage")).content.decode())
        self.assertIn('ls-side--admin', self.client.get(reverse("newsletter:manage")).content.decode())
        self.assertNotIn('ls-side--admin', self.client.get(reverse("news:list")).content.decode())
        self.assertNotIn('ls-side--admin', self.client.get(reverse("home")).content.decode())

    def test_subscription_tab_numbers_come_from_monthly_subscriptions(self):
        from subscriptions.models import MonthlySubscription
        response = self.client.get(reverse("admin_dashboard"))
        stats = response.context["subscription_stats"]
        self.assertEqual(stats["total_subscriptions"], MonthlySubscription.objects.count())
        self.assertIn("pending_payments", stats)
