from django import template

register = template.Library()


@register.filter
def get(d, k):
    return d.get(k) if hasattr(d, "get") else None


@register.filter
def days(v):
    v = float(v or 0)
    return f"{v:g} day" + ("" if v == 1 else "s")


@register.filter
def hours(v):
    return f"{float(v or 0):.1f} h"


@register.filter
def first_name(v):
    return str(v).split()[0] if v else ""
