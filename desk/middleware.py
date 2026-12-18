import zoneinfo

from django.contrib.auth.models import User
from django.shortcuts import redirect
from django.utils import timezone

from .models import Site

OPEN = ("/login/", "/static/", "/health/", "/welcome/")


class LoginRequired:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        p = request.path
        if not p.startswith(("/static/", "/health/")):
            try:
                timezone.activate(zoneinfo.ZoneInfo(Site.get().timezone))
            except Exception:
                timezone.deactivate()
        if not request.user.is_authenticated:
            if not p.startswith(("/static/", "/health/", "/welcome/")) and not User.objects.exists():
                return redirect("/welcome/")
            if not p.startswith(OPEN):
                return redirect(f"/login/?next={p}")
        else:
            prof = getattr(request.user, "profile", None)
            if prof and prof.must_change_password and not p.startswith(("/account/", "/logout/", "/static/")):
                return redirect("/account/")
        return self.get_response(request)
