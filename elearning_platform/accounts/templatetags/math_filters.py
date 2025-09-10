from django import template
from django.template.defaultfilters import floatformat

register = template.Library()

@register.filter
def divide_by(value, arg):
    """
    Divides the value by the argument.
    Usage: {{ value|divide_by:divisor }}
    """
    try:
        value = float(value)
        arg = float(arg)
        if arg == 0:
            return 0
        return value / arg
    except (ValueError, TypeError):
        return 0

@register.filter
def multiply_by(value, arg):
    """
    Multiplies the value by the argument.
    Usage: {{ value|multiply_by:multiplier }}
    """
    try:
        value = float(value)
        arg = float(arg)
        return value * arg
    except (ValueError, TypeError):
        return 0

@register.filter
def percentage(value, total):
    """
    Calculates percentage of value from total.
    Usage: {{ value|percentage:total }}
    """
    try:
        value = float(value)
        total = float(total)
        if total == 0:
            return 0
        result = (value / total) * 100
        return floatformat(result, 1)
    except (ValueError, TypeError):
        return 0

@register.filter
def subtract(value, arg):
    """
    Subtracts the argument from the value.
    Usage: {{ value|subtract:number }}
    """
    try:
        return float(value) - float(arg)
    except (ValueError, TypeError):
        return 0

@register.filter
def add_class(field, css_class):
    """
    Adds a CSS class to a form field.
    Usage: {{ form.field|add_class:"form-control" }}
    """
    return field.as_widget(attrs={"class": css_class})

@register.filter
def get_item(dictionary, key):
    """
    Gets an item from a dictionary using a variable key.
    Usage: {{ dict|get_item:key_variable }}
    """
    try:
        return dictionary.get(key)
    except (AttributeError, TypeError):
        return None