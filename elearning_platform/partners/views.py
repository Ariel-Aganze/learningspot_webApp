from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import PartnerForm
from .models import Partner


def is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin")


admin_required = user_passes_test(is_admin)


def partner_list(request):
    """Public page: everyone we work or have worked with."""
    partners = Partner.objects.filter(is_visible=True)
    show = request.GET.get("show", "")
    if show in ("current", "past"):
        partners = partners.filter(status=show)
    return render(request, "partners/partner_list.html", {
        "current_partners": [p for p in partners if p.status == "current"],
        "past_partners": [p for p in partners if p.status == "past"],
        "show": show,
    })


@login_required
@admin_required
def manage(request):
    return render(request, "partners/manage.html", {"partners": Partner.objects.all()})


@login_required
@admin_required
def edit(request, partner_id=None):
    partner = get_object_or_404(Partner, id=partner_id) if partner_id else None
    form = PartnerForm(request.POST or None, request.FILES or None, instance=partner)
    if request.method == "POST" and form.is_valid():
        partner = form.save()
        messages.success(request, f"{partner.name} saved." + ("" if partner.is_visible else " It is hidden from the website."))
        return redirect("partners:manage")
    return render(request, "partners/edit.html", {"form": form, "partner": partner})


@login_required
@admin_required
@require_POST
def toggle(request, partner_id):
    partner = get_object_or_404(Partner, id=partner_id)
    partner.is_visible = not partner.is_visible
    partner.save(update_fields=["is_visible", "updated_at"])
    messages.success(request, f"{partner.name} is now {'shown on' if partner.is_visible else 'hidden from'} the website.")
    return redirect("partners:manage")


@login_required
@admin_required
@require_POST
def delete(request, partner_id):
    partner = get_object_or_404(Partner, id=partner_id)
    if partner.logo:
        partner.logo.delete(save=False)
    partner.delete()
    messages.success(request, f"{partner.name} deleted.")
    return redirect("partners:manage")
