"""Self-paced courses: curriculum builder (admins) and lesson player (students)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from ..forms import CourseModuleForm, LessonForm
from ..models import Course, CourseModule, Lesson, LessonProgress
from ..selfpaced import (
    can_access_content,
    can_open_lesson,
    course_lessons,
    current_access,
    deadline_expired,
    mark_completed,
    progress_for,
    total_minutes,
)


def _is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin")


admin_required = user_passes_test(_is_admin)


def _swap(items, obj, direction):
    """Move obj one place up (-1) or down (+1) among items, renumbering orders."""
    items = list(items)
    i = items.index(obj)
    j = i + direction
    if 0 <= j < len(items):
        items[i], items[j] = items[j], items[i]
    for position, item in enumerate(items):
        if item.order != position:
            item.order = position
            item.save(update_fields=["order"])


# --- Admin: curriculum ----------------------------------------------------------

@login_required
@admin_required
def course_curriculum(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.method == "POST":
        action = request.POST.get("action")
        with transaction.atomic():
            if action == "add_module":
                form = CourseModuleForm(request.POST)
                if form.is_valid():
                    module = form.save(commit=False)
                    module.course = course
                    module.order = (course.modules.aggregate(m=Max("order"))["m"] or 0) + 1
                    module.save()
                    messages.success(request, f"Module “{module.title}” added. Now add its lessons.")
                    return redirect(f"{reverse('course_curriculum', args=[course.id])}#module-{module.id}")
                messages.error(request, "Give the module a title.")
            elif action in ("rename_module", "delete_module", "module_up", "module_down"):
                module = get_object_or_404(CourseModule, id=request.POST.get("module_id"), course=course)
                if action == "rename_module":
                    form = CourseModuleForm(request.POST, instance=module)
                    if form.is_valid():
                        form.save()
                        messages.success(request, "Module updated.")
                elif action == "delete_module":
                    name, count = module.title, module.lessons.count()
                    module.delete()
                    messages.success(request, f"Module “{name}” and its {count} lesson(s) deleted.")
                else:
                    _swap(course.modules.all(), module, -1 if action == "module_up" else 1)
            elif action in ("lesson_up", "lesson_down", "delete_lesson"):
                lesson = get_object_or_404(Lesson, id=request.POST.get("lesson_id"), module__course=course)
                if action == "delete_lesson":
                    if lesson.file:
                        lesson.file.delete(save=False)
                    lesson.delete()
                    messages.success(request, f"Lesson “{lesson.title}” deleted.")
                else:
                    _swap(lesson.module.lessons.all(), lesson, -1 if action == "lesson_up" else 1)
        return redirect("course_curriculum", course_id=course.id)

    modules = course.modules.prefetch_related("lessons")
    lessons = course_lessons(course)
    return render(request, "courses/selfpaced/curriculum.html", {
        "course": course,
        "modules": modules,
        "lesson_count": len(lessons),
        "total_minutes": total_minutes(lessons),
        "module_form": CourseModuleForm(),
    })


@login_required
@admin_required
def lesson_edit(request, course_id, lesson_id=None):
    course = get_object_or_404(Course, id=course_id)
    lesson = get_object_or_404(Lesson, id=lesson_id, module__course=course) if lesson_id else None
    if not course.modules.exists():
        messages.info(request, "Add a module first, then add lessons to it.")
        return redirect("course_curriculum", course_id=course.id)

    initial = {}
    if not lesson and request.GET.get("module"):
        initial["module"] = request.GET["module"]
    form = LessonForm(request.POST or None, request.FILES or None, instance=lesson, course=course, initial=initial)
    if request.method == "POST" and form.is_valid():
        is_new = lesson is None
        lesson = form.save(commit=False)
        if is_new or "module" in form.changed_data:
            lesson.order = (lesson.module.lessons.exclude(pk=lesson.pk).aggregate(m=Max("order"))["m"] or 0) + 1
        lesson.save()
        messages.success(request, f"Lesson “{lesson.title}” saved.")
        if request.POST.get("then") == "another":
            return redirect(f"{reverse('lesson_add', args=[course.id])}?module={lesson.module_id}")
        if request.POST.get("then") == "view":
            return redirect("lesson_view", slug=course.slug, lesson_id=lesson.id)
        return redirect(f"{reverse('course_curriculum', args=[course.id])}#module-{lesson.module_id}")
    return render(request, "courses/selfpaced/lesson_form.html", {"course": course, "lesson": lesson, "form": form})


# --- Students: learning -----------------------------------------------------------

def course_learn(request, slug):
    """'Start / Continue learning': open the next unfinished lesson."""
    course = get_object_or_404(Course, slug=slug, is_self_paced=True)
    lessons = course_lessons(course)
    if not lessons:
        messages.info(request, "Lessons for this course are coming soon.")
        return redirect("course_detail", slug=course.slug)
    if not can_access_content(request.user, course):
        if deadline_expired(request.user, course):
            messages.warning(request, "Your time to finish this course has ended. Renew your access to continue.")
        else:
            messages.info(request, "Enroll in the course to open its lessons.")
        return redirect("course_detail", slug=course.slug)
    progress = progress_for(request.user, course, lessons)
    return redirect("lesson_view", slug=course.slug, lesson_id=progress["next_lesson"].id)


def lesson_view(request, slug, lesson_id):
    course = get_object_or_404(Course, slug=slug, is_self_paced=True)
    lesson = get_object_or_404(Lesson.objects.select_related("module"), id=lesson_id, module__course=course)
    if not course.is_active and not _is_admin(request.user):
        raise Http404
    if not can_open_lesson(request.user, lesson):
        if not request.user.is_authenticated:
            messages.info(request, "Log in and enroll to open this lesson.")
            return redirect(f"{reverse('login')}?next={request.path}")
        if deadline_expired(request.user, course):
            messages.warning(request, "Your time to finish this course has ended. Renew your access to continue.")
        else:
            messages.info(request, "Enroll in the course to open this lesson.")
        return redirect("course_detail", slug=course.slug)

    lessons = course_lessons(course)
    index = next(i for i, item in enumerate(lessons) if item.id == lesson.id)
    has_access = can_access_content(request.user, course)
    progress = progress_for(request.user, course, lessons)
    modules = []
    for item in lessons:
        if not modules or modules[-1]["module"].id != item.module_id:
            modules.append({"module": item.module, "lessons": []})
        modules[-1]["lessons"].append(item)
    return render(request, "courses/selfpaced/lesson.html", {
        "course": course,
        "lesson": lesson,
        "modules": modules,
        "previous": lessons[index - 1] if index > 0 else None,
        "next": lessons[index + 1] if index + 1 < len(lessons) else None,
        "progress": progress,
        "is_completed": lesson.id in progress["completed_ids"],
        "has_access": has_access,
        "position": index + 1,
        "lesson_total": len(lessons),
        "access": current_access(request.user, course) if has_access else None,
    })


@login_required
@require_POST
def lesson_complete(request, slug, lesson_id):
    course = get_object_or_404(Course, slug=slug, is_self_paced=True)
    lesson = get_object_or_404(Lesson, id=lesson_id, module__course=course)
    if not can_access_content(request.user, course):
        messages.info(request, "Enroll in the course to track your progress.")
        return redirect("course_detail", slug=course.slug)

    if request.POST.get("undo"):
        LessonProgress.objects.filter(student=request.user, lesson=lesson).delete()
        return redirect("lesson_view", slug=course.slug, lesson_id=lesson.id)

    LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)
    lessons = course_lessons(course)
    progress = progress_for(request.user, course, lessons)
    if progress["finished"]:
        access = mark_completed(request.user, course)
        extra = " You keep access to it forever." if access and access.expires_at else ""
        messages.success(request, f"Congratulations! You completed all {progress['total']} lessons of {course.title}.{extra}")
        return redirect("course_detail", slug=course.slug)
    index = next(i for i, item in enumerate(lessons) if item.id == lesson.id)
    following = lessons[index + 1] if index + 1 < len(lessons) else progress["next_lesson"]
    return redirect("lesson_view", slug=course.slug, lesson_id=following.id)


@login_required
@admin_required
def course_students(request, course_id):
    """Who is taking the self-paced course: progress, deadline, status."""
    from datetime import timedelta

    from django.db.models import Count
    from django.utils import timezone

    from accounts.models import PaymentProof, User

    from ..models import CourseAccess
    from ..selfpaced import grant_access, has_deadline

    course = get_object_or_404(Course, id=course_id)

    if request.method == "POST":
        student = get_object_or_404(User, id=request.POST.get("student_id"))
        access = current_access(student, course)
        name = student.get_full_name() or student.username
        if request.POST.get("action") == "extend":
            try:
                days = max(1, min(3650, int(request.POST.get("days", "0"))))
            except ValueError:
                days = 0
            if not days:
                messages.error(request, "Enter a number of days.")
            elif access is None or access.completed_at:
                messages.info(request, f"{name} has no deadline to extend.")
            else:
                base = access.expires_at if access.expires_at and access.expires_at > timezone.now() else timezone.now()
                access.expires_at = base + timedelta(days=days)
                access.save(update_fields=["expires_at"])
                messages.success(request, f"{name} now has until {access.expires_at:%b %d, %Y} to finish.")
        elif request.POST.get("action") == "remove_deadline" and access:
            access.expires_at = None
            access.save(update_fields=["expires_at"])
            messages.success(request, f"{name} now has unlimited access.")
        elif request.POST.get("action") == "grant":
            grant_access(student, course, granted_by=request.user)
            messages.success(request, f"New access period started for {name}.")
        return redirect("course_students", course_id=course.id)

    lessons = course_lessons(course)
    total = len(lessons)
    done_by_student = dict(
        LessonProgress.objects.filter(lesson__in=lessons).values_list("student").annotate(c=Count("id"))
    )
    latest = {}
    for access in CourseAccess.objects.filter(course=course).select_related("student").order_by("student_id", "-started_at", "-id"):
        latest.setdefault(access.student_id, access)
    enrolled_ids = set(PaymentProof.objects.filter(course=course, status="approved").values_list("user_id", flat=True))
    students = User.objects.filter(id__in=enrolled_ids | set(latest)).order_by("first_name", "last_name", "username")

    rows = []
    for student in students:
        access = latest.get(student.id)
        done = done_by_student.get(student.id, 0)
        rows.append({
            "student": student,
            "access": access,
            "done": done,
            "percent": round(100 * done / total) if total else 0,
            "status": access.status if access else "active",
        })
    status_filter = request.GET.get("status", "")
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("active", "completed", "expired")}
    if status_filter in counts:
        rows = [r for r in rows if r["status"] == status_filter]
    return render(request, "courses/selfpaced/students.html", {
        "course": course,
        "rows": rows,
        "total": total,
        "counts": counts,
        "status_filter": status_filter,
        "has_deadline": has_deadline(course),
    })
