import os
import secrets
from datetime import datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from desk import sample, services
from desk.models import Cause, Event, Incident, Person, Profile, Shift, Sop

USERS = [("ops_lead", "ops", "Dev K."), ("tech", "tech", "Mei L."), ("project_lead", "lead", None),
         ("head_robotics", "leadership", None)]


class Command(BaseCommand):
    help = "Build the made-up sample lab: people, bays, 30 days of incident history, SOPs and the next shifts."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="delete everything first")

    @transaction.atomic
    def handle(self, reset=False, **kw):
        if reset:
            for m in (Event, Incident, Sop, Shift, Cause, Person):
                m.objects.all().delete()
            User.objects.filter(username__in=[u[0] for u in USERS]).delete()
        services.ensure_people_and_lab()
        password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(9)
        for username, role, person in USERS:
            u, made = User.objects.get_or_create(username=username)
            if made or reset:
                u.set_password(password)
                u.save()
            Profile.objects.update_or_create(user=u, defaults={
                "role": role, "person": Person.objects.filter(name=person).first() if person else None})
        tz = timezone.get_current_timezone()
        today = timezone.localdate()
        causes = {c.code: c for c in Cause.objects.all()}
        for code, (ago, steps) in sample.SOPS.items():
            live = timezone.make_aware(datetime.combine(today - timedelta(days=ago), time(9)), tz)
            Sop.objects.get_or_create(cause=causes[code], version=1, defaults={
                "first_sign": causes[code].sign, "steps": steps, "live_from": live})
        for ago, code, minutes, lost, safety, note in sample.HISTORY:
            start = timezone.make_aware(datetime.combine(today - timedelta(days=ago), time(19)), tz)
            shift, _ = Shift.objects.get_or_create(starts_at=start, defaults={"kind": "night"})
            esc = services.engine.escalate(safety, lost, 3)
            Incident.objects.get_or_create(shift=shift, notes=note, defaults={
                "at_min": 300 + ago * 7 % 300, "cause": causes[code], "read_by": "person", "safety": safety,
                "hands_on_min": minutes, "days_lost": lost, "level": esc["level"], "why": esc["why"],
                "status": "closed", "closed_at": start + timedelta(hours=11),
                "created_at": start + timedelta(minutes=300 + ago * 7 % 300),
                "bay_down": causes[code].where if causes[code].where.startswith("B") else ""})
        made = services.ensure_shifts()
        services.demo_progress()
        self.stdout.write(f"Sample lab ready. {len(made)} new shifts. Users: "
                          + ", ".join(u[0] for u in USERS))
        if not os.environ.get("DEMO_PASSWORD"):
            self.stdout.write(f"Password for all sample users: {password}")
