from django import template
import math

register = template.Library()

@register.filter
def get_item(dictionary, key):
    """Gets an item from a dictionary safely."""
    return dictionary.get(key)

@register.filter
def divide_by(value, arg):
    """Divides the value by the argument."""
    try:
        return int(value) // int(arg)
    except (ValueError, ZeroDivisionError):
        return 0

@register.filter
def divide_by_ceil(value, arg):
    """Divides the value by the argument and returns the ceiling."""
    try:
        return math.ceil(int(value) / int(arg))
    except (ValueError, ZeroDivisionError):
        return 0
    
@register.filter
def filter_by(queryset, field):
    """Returns a dictionary of objects from a queryset mapped by a field."""
    return {getattr(obj, field): obj for obj in queryset}