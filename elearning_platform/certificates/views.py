import hashlib
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from courses.models import Course

from . import services
from .forms import CertificateCreateForm, CertificateEditForm, ProgramForm, SignatureForm
from .models import Certificate, CertificateProgram, Signature
from .render import CertificateArt, render_jpeg, render_pdf
from .signatures import MAX_UPLOAD_BYTES, SignatureError, clean, from_data_url

PRIVATE_IMAGE_HEADERS = {
    "Cache-Control": "private, no-store, max-age=0",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Disposition": "inline",
}


def admin_required(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not services.is_admin(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    wrapper.__name__ = view.__name__
    wrapper.__doc__ = view.__doc__
    return wrapper


def _can_see(user, cert):
    if services.is_admin(user):
        return True
    return cert.student_id == user.id and cert.status != Certificate.DISMISSED


def _image_response(data, content_type):
    response = HttpResponse(data, content_type=content_type)
    for key, value in PRIVATE_IMAGE_HEADERS.items():
        response[key] = value
    return response


def _preview_bytes(cert, request):
    """JPEG preview, cached until the certificate or a signature changes."""
    stamps = [cert.updated_at.timestamp(), cert.status]
    if not cert.issued_at:
        for user in (cert.teacher, cert.signer):
            sig = services.signature_of(user)
            stamps.append(sig.updated_at.timestamp() if sig else 0)
            stamps.append(services.display_name(user) if user else "")
    key = "cert-preview:%s:%s" % (cert.pk, hashlib.sha1(repr(stamps).encode()).hexdigest())
    data = cache.get(key)
    if data is None:
        data = render_jpeg(services.art_for(cert, request), width=1600)
        cache.set(key, data, 60 * 60)
    return data


# --- Admin --------------------------------------------------------------------------

@admin_required
def manage(request):
    created = services.scan()
    if created:
        messages.info(request, f"{created} new certificate{'s' if created > 1 else ''} ready to issue.")
        return redirect("certificates:manage")

    tab = request.GET.get("tab", "pending")
    statuses = {"pending": [Certificate.PENDING], "issued": [Certificate.ISSUED],
                "closed": [Certificate.REVOKED, Certificate.DISMISSED]}
    if tab not in statuses:
        tab = "pending"
    certificates = (Certificate.objects.filter(status__in=statuses[tab])
                    .select_related("student", "course", "teacher", "signer"))
    query = request.GET.get("q", "").strip()
    if query:
        certificates = certificates.filter(Q(student_name__icontains=query) | Q(course_title__icontains=query)
                                           | Q(code__icontains=query) | Q(student__email__icontains=query))
    counts = dict(Certificate.objects.values_list("status").annotate(n=Count("id")))
    signed_ids = set(Signature.objects.values_list("user_id", flat=True))
    rows = []
    for cert in certificates[:300]:
        missing = []
        if cert.is_pending:
            if cert.teacher_id and cert.teacher_id not in signed_ids:
                missing.append("teacher signature")
        rows.append({"cert": cert, "missing": missing})
    return render(request, "certificates/manage.html", {
        "tab": tab, "rows": rows, "query": query,
        "count_pending": counts.get(Certificate.PENDING, 0),
        "count_issued": counts.get(Certificate.ISSUED, 0),
        "count_closed": counts.get(Certificate.REVOKED, 0) + counts.get(Certificate.DISMISSED, 0),
        "my_signature": services.signature_of(request.user),
        "programs_on": CertificateProgram.objects.filter(enabled=True).count(),
    })


@admin_required
def programs(request):
    if request.method == "POST":
        course = get_object_or_404(Course, pk=request.POST.get("course"))
        program = CertificateProgram.objects.filter(course=course).first() or CertificateProgram(course=course, enabled=False)
        form = ProgramForm(request.POST, instance=program)
        if form.is_valid():
            form.save()
            state = "on" if form.instance.enabled else "off"
            messages.success(request, f"Certificates for {course.title} are now {state}.")
        else:
            messages.error(request, "Please choose a valid option.")
        return redirect("certificates:programs")

    existing = {p.course_id: p for p in CertificateProgram.objects.all()}
    issued = dict(Certificate.objects.filter(status=Certificate.ISSUED).values_list("course").annotate(n=Count("id")))
    rows = []
    for course in Course.objects.order_by("-is_active", "title"):
        program = existing.get(course.id) or CertificateProgram(course=course, enabled=False)
        rows.append({"course": course, "program": program, "form": ProgramForm(instance=program),
                     "issued": issued.get(course.id, 0)})
    return render(request, "certificates/programs.html", {"rows": rows})


@admin_required
def create(request):
    initial = {"completed_on": timezone.localdate()}
    if request.GET.get("student"):
        initial["student"] = request.GET["student"]
    if request.GET.get("course"):
        initial["course"] = request.GET["course"]
    form = CertificateCreateForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cert, _created = services.create(form.cleaned_data["student"], form.cleaned_data["course"],
                                         form.cleaned_data["completed_on"], source="manual", created_by=request.user)
        if services.signature_of(request.user) and not cert.signer_id:
            cert.signer = request.user
            cert.save(update_fields=["signer", "updated_at"])
        messages.success(request, "Certificate prepared. Check the preview, then issue it.")
        return redirect("certificates:detail", pk=cert.pk)
    return render(request, "certificates/create.html", {"form": form})


@admin_required
def detail(request, pk):
    cert = get_object_or_404(Certificate.objects.select_related("student", "course", "teacher", "signer",
                                                                "issued_by", "revoked_by"), pk=pk)
    if cert.is_pending and not cert.signer_id and services.signature_of(request.user):
        cert.signer = request.user  # the admin looking at it signs by default
        cert.save(update_fields=["signer", "updated_at"])
    form = None
    if cert.is_pending:
        form = CertificateEditForm(request.POST or None, instance=cert)
        if request.method == "POST" and form.is_valid():
            form.save()
            messages.success(request, "Changes saved. The preview is up to date.")
            return redirect("certificates:detail", pk=cert.pk)
    return render(request, "certificates/detail.html", {
        "cert": cert, "form": form, "problems": services.problems(cert) if cert.is_pending else [],
        "my_signature": services.signature_of(request.user),
        "verify_url": services.verify_url(cert, request) if cert.is_issued else "",
    })


@admin_required
@require_POST
def issue(request, pk):
    cert = get_object_or_404(Certificate, pk=pk)
    try:
        services.issue(cert, request.user, request)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("certificates:detail", pk=cert.pk)
    who = cert.student.email or "the student"
    messages.success(request, f"Certificate {cert.code} issued. {cert.student_name} can download it now"
                              f"{' and we emailed ' + who if cert.student.email else ''}.")
    return redirect("certificates:detail", pk=cert.pk)


@admin_required
@require_POST
def revoke(request, pk):
    cert = get_object_or_404(Certificate, pk=pk, status=Certificate.ISSUED)
    reason = request.POST.get("reason", "").strip()
    if not reason:
        messages.error(request, "Please give a reason for revoking the certificate.")
        return redirect("certificates:detail", pk=cert.pk)
    services.revoke(cert, request.user, reason)
    messages.success(request, f"Certificate {cert.code} revoked. The verification page now shows it is no longer valid.")
    return redirect("certificates:detail", pk=cert.pk)


@admin_required
@require_POST
def dismiss(request, pk):
    cert = get_object_or_404(Certificate, pk=pk, status=Certificate.PENDING)
    services.dismiss(cert, request.user)
    messages.success(request, f"Certificate for {cert.student_name} dismissed. It won't be prepared again automatically.")
    return redirect("certificates:manage")


@admin_required
def sample_image(request):
    """What certificates look like, for admins setting things up."""
    sig = services.signature_of(request.user)
    art = CertificateArt(
        student_name="Student Name", course_title="English Program", level="Intermediate level",
        completed_on=timezone.localdate(), issued_on=timezone.localdate(),
        teacher_name="Teacher Name", teacher_title="Course teacher",
        signer_name=services.display_name(request.user), signer_title=services.default_title(request.user, "signer"),
        signer_signature=bytes(sig.image) if sig else None, watermark="SAMPLE",
    )
    return _image_response(render_jpeg(art, width=1600), "image/jpeg")


# --- Shared (admin + owner) ------------------------------------------------------------

@login_required
def preview_image(request, pk):
    cert = get_object_or_404(Certificate.objects.select_related("teacher", "signer"), pk=pk)
    if not _can_see(request.user, cert):
        raise Http404
    return _image_response(_preview_bytes(cert, request), "image/jpeg")


@login_required
def download(request, pk):
    cert = get_object_or_404(Certificate, pk=pk)
    if not _can_see(request.user, cert):
        raise Http404
    if not cert.is_issued:
        messages.error(request, "This certificate can't be downloaded: it hasn't been issued"
                                f"{' or it was revoked' if cert.is_revoked else ' yet'}.")
        if services.is_admin(request.user):
            return redirect("certificates:detail", pk=cert.pk)
        return redirect("certificates:mine")
    pdf = render_pdf(services.art_for(cert, request))
    response = HttpResponse(pdf, content_type="application/pdf")
    name = slugify(f"{cert.student_name} {cert.course_title}")[:60] or "certificate"
    response["Content-Disposition"] = f'attachment; filename="LearningSpot-certificate-{name}-{cert.code}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


# --- Student ----------------------------------------------------------------------------

@login_required
def mine(request):
    if services.is_admin(request.user):
        return redirect("certificates:manage")
    certificates = list(Certificate.objects.filter(student=request.user)
                        .exclude(status=Certificate.DISMISSED).select_related("course"))
    have = {c.course_id for c in certificates if c.status in services.OPEN}
    from accounts.teaching import student_courses
    earnable = []
    programs = {p.course_id: p for p in CertificateProgram.objects.filter(enabled=True)}
    for course in student_courses(request.user):
        program = programs.get(course.id)
        if program and course.id not in have:
            earnable.append({"course": course, "program": program})
    return render(request, "certificates/mine.html", {
        "issued": [c for c in certificates if c.is_issued],
        "pending": [c for c in certificates if c.is_pending],
        "revoked": [c for c in certificates if c.is_revoked],
        "earnable": earnable,
    })


@login_required
def view(request, pk):
    """The student's page for one certificate (preview, download, share)."""
    cert = get_object_or_404(Certificate, pk=pk)
    if services.is_admin(request.user):
        return redirect("certificates:detail", pk=pk)
    if not _can_see(request.user, cert):
        raise Http404
    return render(request, "certificates/view.html", {
        "cert": cert, "verify_url": services.verify_url(cert, request) if cert.is_issued else "",
    })


# --- Signatures ---------------------------------------------------------------------------

@login_required
def signature(request):
    if not services.can_sign(request.user):
        raise PermissionDenied
    current = services.signature_of(request.user)
    form = SignatureForm(request.POST or None, request.FILES or None, require_image=current is None,
                         initial={"title": current.title if current else ""})
    if request.method == "POST" and form.is_valid():
        upload, drawn = form.cleaned_data.get("image"), form.cleaned_data.get("drawn")
        try:
            image = None
            if upload:
                if upload.size > MAX_UPLOAD_BYTES:
                    raise SignatureError("The image is too large (5 MB maximum).")
                upload.seek(0)
                image = clean(upload.read())
            elif drawn:
                image = from_data_url(drawn)
        except SignatureError as exc:
            form.add_error(None, str(exc))
        else:
            sig = current or Signature(user=request.user)
            if image is not None:
                sig.image = image
            sig.title = form.cleaned_data.get("title", "").strip()
            sig.save()
            messages.success(request, "Your signature is saved. It will appear on the certificates you sign.")
            return redirect("certificates:signature")
    return render(request, "certificates/signature.html", {
        "form": form, "current": current,
        "role_default": services.DEFAULT_TITLES["signer" if services.is_admin(request.user) else "teacher"],
    })


@login_required
def signature_image(request):
    sig = services.signature_of(request.user)
    if not sig:
        raise Http404
    return _image_response(bytes(sig.image), "image/png")


@login_required
@require_POST
def signature_delete(request):
    if not services.can_sign(request.user):
        raise PermissionDenied
    Signature.objects.filter(user=request.user).delete()
    messages.success(request, "Your signature was removed. Certificates already issued keep it.")
    return redirect("certificates:signature")


# --- Public verification --------------------------------------------------------------------

CODE_RE = re.compile(r"^LS-?([A-Z0-9]{4})-?([A-Z0-9]{4})$")


def normalise(code):
    code = re.sub(r"\s+", "", (code or "").upper())
    match = CODE_RE.match(code)
    return f"LS-{match.group(1)}-{match.group(2)}" if match else ""


def verify(request, code=None):
    raw = code if code is not None else request.GET.get("code", "")
    cert, searched = None, bool(raw)
    normalised = normalise(raw)
    if normalised:
        cert = (Certificate.objects.filter(code=normalised, status__in=[Certificate.ISSUED, Certificate.REVOKED])
                .exclude(issued_at__isnull=True).first())
    response = render(request, "certificates/verify.html", {
        "cert": cert, "searched": searched, "code": normalised or raw,
    })
    response["X-Robots-Tag"] = "noindex"
    return response
