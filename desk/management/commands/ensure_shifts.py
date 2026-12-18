import zoneinfo

from django.core.management.base import BaseCommand
from django.utils import timezone

from desk import services
from desk.models import Site


class Command(BaseCommand):
    help = "Build any missing shifts for the next two days from the weekly pattern."

    def handle(self, *args, **opts):
        timezone.activate(zoneinfo.ZoneInfo(Site.get().timezone))
        made = services.ensure_shifts()
        services.close_out()
        self.stdout.write(f"{len(made)} new shifts")
