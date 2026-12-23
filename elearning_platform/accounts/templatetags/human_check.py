from django import template
from django.utils.crypto import get_random_string

from elearning_platform.human_check import CHECKBOX, TOKEN, make_token

register = template.Library()


@register.inclusion_tag("includes/human_check.html")
def human_check(compact=False):
    """Renders the 'I'm not a robot' checkbox (see elearning_platform/human_check.py)."""
    return {
        "uid": get_random_string(6, "abcdefghijklmnopqrstuvwxyz"),
        "token": make_token(),
        "checkbox_name": CHECKBOX,
        "token_name": TOKEN,
        "compact": compact,
    }
