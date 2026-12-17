from django.core.management.base import BaseCommand

from desk import services


class Command(BaseCommand):
    help = "Create the next shifts from the roster (run by the scheduler; the app also does it on page load)."

    def handle(self, **kw):
        made = services.ensure_shifts()
        services.demo_progress()
        self.stdout.write(f"{len(made)} new shifts")
