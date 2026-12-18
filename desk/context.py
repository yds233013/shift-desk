from .models import Incident, Site


def nav(request):
    if not request.user.is_authenticated:
        return {"site": Site.get()}
    prof = getattr(request.user, "profile", None)
    role = prof.role if prof else "ops"
    return {"role": role, "role_name": prof.get_role_display() if prof else "Admin", "site": Site.get(),
            "manage": request.user.is_superuser or role in ("ops", "leadership"),
            "is_ops": request.user.is_superuser or role == "ops",
            "waiting": Incident.objects.filter(status="waiting").count()}
