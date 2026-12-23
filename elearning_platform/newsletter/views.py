import csv
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from elearning_platform.human_check import is_human

from .forms import NewsletterForm, SubscribeForm
from .models import Newsletter, Subscriber
from .sending import send_newsletter, send_test

logger = logging.getLogger(__name__)


def is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin")


admin_required = user_passes_test(is_admin)


def _back(request, fallback="newsletter:subscribe"):
    target = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return redirect(target.split('#')[0])
    return redirect(fallback)


# --- Visitors -----------------------------------------------------------------

def subscribe(request):
    """Sign-up form: its own page, and the target of the footer box."""
    if request.method != "POST":
        initial = {"email": request.user.email} if request.user.is_authenticated else {}
        return render(request, "newsletter/subscribe.html", {"form": SubscribeForm(initial=initial)})

    form = SubscribeForm(request.POST)
    from_page = request.POST.get("source") == "page"
    if not form.is_valid():
        if from_page:
            return render(request, "newsletter/subscribe.html", {"form": form})
        messages.error(request, "Please enter a valid email address to subscribe.")
        return _back(request)

    if form.cleaned_data["website"]:  # honeypot filled: a bot. Pretend it worked.
        if from_page:
            return render(request, "newsletter/subscribe.html", {"form": SubscribeForm(), "subscribed": True})
        messages.success(request, "Thank you for subscribing!")
        return _back(request)

    if not is_human(request.POST):
        error = "Please tick “I'm not a robot” and try again."
        if from_page:
            form.add_error(None, error)
            return render(request, "newsletter/subscribe.html", {"form": form})
        messages.error(request, error)
        return _back(request)

    email, name = form.cleaned_data["email"], form.cleaned_data["name"].strip()
    sub, created = Subscriber.objects.get_or_create(
        email=email, defaults={"name": name, "source": "page" if from_page else "footer"})
    if not created:
        changed = []
        if not sub.is_active:
            sub.is_active, sub.unsubscribed_at = True, None
            changed += ["is_active", "unsubscribed_at"]
        if name and not sub.name:
            sub.name = name
            changed.append("name")
        if changed:
            sub.save(update_fields=changed)

    if from_page:
        return render(request, "newsletter/subscribe.html", {"form": SubscribeForm(), "subscribed": True, "email": email})
    messages.success(request, f"Thank you! LearningSpot news will be sent to {email}.")
    return _back(request)


def unsubscribe(request, token):
    """Link at the bottom of every newsletter. Asks for a click so mail scanners don't unsubscribe people."""
    sub = Subscriber.objects.filter(token=token).first()
    if sub and request.method == "POST" and sub.is_active:
        sub.is_active, sub.unsubscribed_at = False, timezone.now()
        sub.save(update_fields=["is_active", "unsubscribed_at"])
    return render(request, "newsletter/unsubscribe.html", {"subscriber": sub, "done": request.method == "POST"})


# --- Admin --------------------------------------------------------------------

@login_required
@admin_required
def manage(request):
    search = request.GET.get("search", "").strip()
    show = request.GET.get("show", "active")
    subscribers = Subscriber.objects.all()
    if show == "active":
        subscribers = subscribers.filter(is_active=True)
    elif show == "unsubscribed":
        subscribers = subscribers.filter(is_active=False)
    if search:
        subscribers = subscribers.filter(Q(email__icontains=search) | Q(name__icontains=search))
    return render(request, "newsletter/manage.html", {
        "subscribers": Paginator(subscribers, 50).get_page(request.GET.get("page")),
        "newsletters": Newsletter.objects.select_related("created_by")[:50],
        "active_count": Subscriber.objects.filter(is_active=True).count(),
        "unsubscribed_count": Subscriber.objects.filter(is_active=False).count(),
        "search": search,
        "show": show,
    })


@login_required
@admin_required
def compose(request, newsletter_id=None):
    newsletter = get_object_or_404(Newsletter, id=newsletter_id) if newsletter_id else None
    if newsletter and newsletter.status != "draft":
        messages.info(request, "This newsletter was already sent and can't be edited.")
        return redirect("newsletter:detail", newsletter_id=newsletter.id)
    form = NewsletterForm(request.POST or None, instance=newsletter)
    if request.method == "POST" and form.is_valid():
        newsletter = form.save(commit=False)
        if not newsletter.created_by_id:
            newsletter.created_by = request.user
        newsletter.save()
        messages.success(request, "Draft saved. Check the preview, send yourself a test, then send it.")
        return redirect("newsletter:detail", newsletter_id=newsletter.id)
    return render(request, "newsletter/compose.html", {"form": form, "newsletter": newsletter})


@login_required
@admin_required
def detail(request, newsletter_id):
    newsletter = get_object_or_404(Newsletter, id=newsletter_id)
    return render(request, "newsletter/detail.html", {
        "newsletter": newsletter,
        "active_count": Subscriber.objects.filter(is_active=True).count(),
    })


@xframe_options_sameorigin
@login_required
@admin_required
def preview(request, newsletter_id):
    """The email exactly as subscribers get it (shown in an iframe on the detail page)."""
    newsletter = get_object_or_404(Newsletter, id=newsletter_id)
    return render(request, "newsletter/email.html", {"newsletter": newsletter, "unsubscribe_url": "#", "preview": True})


@login_required
@admin_required
@require_POST
def send_test_view(request, newsletter_id):
    newsletter = get_object_or_404(Newsletter, id=newsletter_id)
    email = (request.POST.get("email") or request.user.email or "").strip()
    if not email:
        messages.error(request, "Enter an email address for the test.")
    else:
        try:
            send_test(newsletter, email)
            messages.success(request, f"Test email sent to {email}.")
        except Exception as exc:
            logger.exception("Newsletter %s: test email failed", newsletter.id)
            messages.error(request, f"The test email could not be sent ({type(exc).__name__}: {str(exc)[:200]}).")
    return redirect("newsletter:detail", newsletter_id=newsletter.id)


@login_required
@admin_required
@require_POST
def send_view(request, newsletter_id):
    newsletter = get_object_or_404(Newsletter, id=newsletter_id)
    if not Subscriber.objects.filter(is_active=True).exists():
        messages.error(request, "There are no subscribers yet.")
        return redirect("newsletter:detail", newsletter_id=newsletter.id)
    result = send_newsletter(newsletter.id)
    if result is None:
        messages.info(request, "This newsletter was already sent.")
    else:
        sent, failed = result
        if failed:
            messages.warning(request, f"Sent to {sent} subscriber(s). {failed} could not be sent.")
        else:
            messages.success(request, f"Sent to {sent} subscriber(s).")
    return redirect("newsletter:detail", newsletter_id=newsletter.id)


@login_required
@admin_required
@require_POST
def delete_draft(request, newsletter_id):
    newsletter = get_object_or_404(Newsletter, id=newsletter_id, status="draft")
    newsletter.delete()
    messages.success(request, "Draft deleted.")
    return redirect("newsletter:manage")


@login_required
@admin_required
@require_POST
def subscriber_toggle(request, subscriber_id):
    sub = get_object_or_404(Subscriber, id=subscriber_id)
    if request.POST.get("action") == "delete":
        sub.delete()
        messages.success(request, f"{sub.email} was deleted.")
    else:
        sub.is_active = not sub.is_active
        sub.unsubscribed_at = None if sub.is_active else timezone.now()
        sub.save(update_fields=["is_active", "unsubscribed_at"])
        messages.success(request, f"{sub.email} {'resubscribed' if sub.is_active else 'unsubscribed'}.")
    return redirect(request.POST.get("next") or "newsletter:manage")


@login_required
@admin_required
def export_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="newsletter_subscribers.csv"'
    writer = csv.writer(response)
    writer.writerow(["email", "name", "subscribed_at", "source"])
    for s in Subscriber.objects.filter(is_active=True).order_by("subscribed_at"):
        writer.writerow([s.email, s.name, s.subscribed_at.strftime("%Y-%m-%d"), s.source])
    return response
