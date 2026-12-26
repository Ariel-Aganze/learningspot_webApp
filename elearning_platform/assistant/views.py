import json
import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import gemini, knowledge, limits, prompts
from .formatting import to_html
from .tools import (LESSON_MODES, QUESTIONS_SCHEMA, STUDENT_TOOLS, TEACHER_TOOLS, TOOLS, lesson_prompt,
                    make_form)

logger = logging.getLogger(__name__)

MAX_MESSAGE = 1000
MAX_HISTORY = 10
MAX_HISTORY_TEXT = 2000


def _error(exc):
    return JsonResponse({"error": exc.user_message}, status=exc.status)


def _private(response):
    response["Cache-Control"] = "private, no-store"
    return response


def _audience(user):
    role = limits.role_of(user)
    return "student" if role == "student" else role


def _history(raw):
    turns = []
    if not isinstance(raw, list):
        return turns
    for item in raw[-MAX_HISTORY:]:
        if not isinstance(item, dict):
            continue
        role = {"user": "user", "assistant": "model"}.get(item.get("role"))
        text = str(item.get("content") or "")[:MAX_HISTORY_TEXT].strip()
        if role and text:
            turns.append((role, text))
    # Gemini expects the conversation to start with the person.
    while turns and turns[0][0] != "user":
        turns.pop(0)
    return turns


@require_POST
def chat(request):
    """The chatbot, for website visitors and students. Body: {message, history}."""
    if not gemini.is_configured():
        return _error(gemini.NotConfigured())
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Please send a message."}, status=400)
    message = str(data.get("message") or "").strip()
    if not message:
        return JsonResponse({"error": "Please type a message."}, status=400)
    if len(message) > MAX_MESSAGE:
        return JsonResponse({"error": f"Please keep your message under {MAX_MESSAGE} characters."}, status=400)

    audience = _audience(request.user)
    facts = knowledge.public_facts()
    if audience == "student":
        facts += "\n\n" + knowledge.student_facts(request.user)
    turns = _history(data.get("history")) + [("user", message)]
    try:
        limits.check(request)
        reply = gemini.generate(prompts.chat_system(audience, facts), turns, max_tokens=1200)
    except gemini.AssistantError as exc:
        return _error(exc)
    return _private(JsonResponse({"reply": reply, "html": to_html(reply)}))


@require_POST
@login_required
def tool(request, name):
    """Run a study tool (students) or teaching tool (teachers/admins). Answers {html}."""
    item = TOOLS.get(name)
    if item is None:
        raise Http404
    if limits.role_of(request.user) not in item.roles:
        raise PermissionDenied
    if not gemini.is_configured():
        return _error(gemini.NotConfigured())
    form = make_form(item, request, request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()))[0]
        return JsonResponse({"error": first, "fields": form.errors}, status=400)
    try:
        limits.check(request)
        result = gemini.generate(item.system, [("user", item.prompt(form, request=request))],
                                 schema=item.schema, max_tokens=item.max_tokens,
                                 temperature=0.6 if item.schema else 0.5)
    except gemini.AssistantError as exc:
        return _error(exc)
    html = item.render(result, form, teacher=limits.role_of(request.user) == "staff")
    return _private(JsonResponse({"html": html}))


@require_POST
@login_required
def lesson_help(request, lesson_id):
    """'Explain this lesson another way' on self-paced lesson pages."""
    from courses.models import Lesson
    from courses.selfpaced import can_open_lesson
    lesson = get_object_or_404(Lesson.objects.select_related("module__course"), id=lesson_id)
    if not can_open_lesson(request.user, lesson):
        raise PermissionDenied
    mode = request.POST.get("mode")
    if mode not in LESSON_MODES:
        return JsonResponse({"error": "Choose what you'd like."}, status=400)
    if not gemini.is_configured():
        return _error(gemini.NotConfigured())
    schema = QUESTIONS_SCHEMA if mode == "practice" else None
    try:
        limits.check(request)
        result = gemini.generate(prompts.TUTOR, [("user", lesson_prompt(lesson, mode))],
                                 schema=schema, max_tokens=3000 if schema else 1500)
    except gemini.AssistantError as exc:
        return _error(exc)
    item = TOOLS["practice"] if schema else TOOLS["explain"]
    return _private(JsonResponse({"html": item.render(result, None)}))


def _page(request, template, names):
    tools = [(TOOLS[n], make_form(TOOLS[n], request)) for n in names]
    return render(request, template, {
        "tools": tools,
        "ai_ready": gemini.is_configured(),
        "used_today": limits.used_today(request),
        "daily_limit": limits.limit(limits.role_of(request.user)),
    })


@login_required
def study(request):
    """Students' study helper."""
    if limits.role_of(request.user) == "staff":
        return redirect("assistant:teach")
    return _page(request, "assistant/study.html", STUDENT_TOOLS)


@login_required
def teach(request):
    """AI teaching tools for teachers and admins."""
    if limits.role_of(request.user) != "staff":
        raise PermissionDenied
    return _page(request, "assistant/teach.html", TEACHER_TOOLS)


def is_admin(user):
    return user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin"


@login_required
def usage(request):
    """Admins: how much of the daily AI quota is used, and the settings in force."""
    if not is_admin(request.user):
        raise PermissionDenied
    from django.conf import settings
    return render(request, "assistant/usage.html", {
        "summary": limits.today_summary(),
        "limits": {name: limits.limit(name) for name in limits.DEFAULTS},
        "ai_ready": gemini.is_configured(),
        "model": settings.GEMINI_MODEL,
    })
