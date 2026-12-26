"""Daily limits, so one person (or a bot) can't use up the free Gemini quota."""
import hashlib
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .gemini import AssistantError
from .models import Usage

DEFAULTS = {"visitor": 15, "student": 40, "staff": 100, "visitors_total": 300, "total": 900, "per_minute": 12}


class LimitReached(AssistantError):
    status = 429


def limit(name):
    return getattr(settings, "AI_LIMITS", {}).get(name, DEFAULTS[name])


def client_ip(request):
    # Render's proxy appends the address it saw last, so the rightmost entry can't be faked.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "")


def role_of(user):
    if not user.is_authenticated:
        return "visitor"
    if user.is_staff or user.is_superuser or getattr(user, "user_type", "") in ("admin", "teacher"):
        return "staff"
    return "student"


def person_key(request):
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    # Store a hash, never the visitor's IP address.
    digest = hashlib.sha256(f"{settings.SECRET_KEY}:{client_ip(request)}".encode()).hexdigest()[:32]
    return f"ip:{digest}"


def _take(key, day, cap):
    """Count one request against `key` if it is under `cap`. True when allowed."""
    if cap <= 0:
        return False
    try:
        with transaction.atomic():
            Usage.objects.get_or_create(key=key, day=day)
    except IntegrityError:
        pass  # created at the same moment by another request
    return Usage.objects.filter(key=key, day=day, count__lt=cap).update(count=F("count") + 1) == 1


def _give_back(key, day):
    Usage.objects.filter(key=key, day=day, count__gt=0).update(count=F("count") - 1)


def check(request):
    """Take one request from every limit that applies, or raise LimitReached."""
    now = timezone.localtime()
    today = now.date()
    role = role_of(request.user)
    checks = [
        (person_key(request), limit(role),
         "You've reached today's limit for the assistant. It resets at midnight." if role != "visitor" else
         "You've reached today's limit for the assistant. Create a free account for more, or contact us at "
         "+250 796 954 367."),
        (f"minute:{now:%H%M}", limit("per_minute"),
         "The assistant is very busy right now. Please wait a minute and try again."),
        ("pool:all", limit("total"),
         "The assistant has answered all it can for today. Please try again tomorrow."),
    ]
    if role == "visitor":
        checks.append(("pool:visitors", limit("visitors_total"),
                       "The assistant has answered all it can for today. Please try again tomorrow, "
                       "or contact us at +250 796 954 367."))
    taken = []
    for key, cap, message in checks:
        if not _take(key, today, cap):
            for done in taken:
                _give_back(done, today)
            raise LimitReached(message)
        taken.append(key)
    # Tidy up: per-minute counters only matter today; keep daily counts for a month.
    Usage.objects.filter(key__startswith="minute:", day__lt=today).delete()
    Usage.objects.filter(day__lt=today - timedelta(days=30)).delete()


def used_today(request):
    row = Usage.objects.filter(key=person_key(request), day=timezone.localdate()).first()
    return row.count if row else 0


def today_summary():
    today = timezone.localdate()
    rows = {u.key: u.count for u in Usage.objects.filter(day=today, key__startswith="pool:")}
    people = Usage.objects.filter(day=today).exclude(key__startswith="pool:").exclude(key__startswith="minute:")
    return {
        "total": rows.get("pool:all", 0),
        "total_limit": limit("total"),
        "visitors": rows.get("pool:visitors", 0),
        "visitors_limit": limit("visitors_total"),
        "people": people.count(),
    }
