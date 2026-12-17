from .models import Incident


def nav(request):
    if not request.user.is_authenticated:
        return {}
    prof = getattr(request.user, "profile", None)
    return {"role": prof.role if prof else "ops", "role_name": prof.get_role_display() if prof else "Admin",
            "waiting": Incident.objects.filter(status="waiting").count()}
