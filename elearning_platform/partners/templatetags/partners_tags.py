from django import template

from ..models import Partner

register = template.Library()


@register.inclusion_tag("partners/_section.html")
def partners_section(limit=12):
    """Partner logos for the home page. Renders nothing when there are none."""
    partners = list(Partner.objects.filter(is_visible=True).order_by("status", "display_order", "name")[:limit])
    return {"partners": partners, "has_more": Partner.objects.filter(is_visible=True).count() > len(partners)}
