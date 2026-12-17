from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

SKILLS = {"culture": "Cell culture", "liquid": "Liquid handling", "robot": "Robot recovery", "assay": "Assay and readout"}
ROLES = {
    "ops": "Foundry operations",
    "tech": "Lab technician",
    "lead": "Project lead",
    "leadership": "Head of Robotics",
}


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=ROLES.items())
    person = models.OneToOneField("Person", null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class Project(models.Model):
    PRIORITY = {"low": "Low", "normal": "Normal", "high": "High"}
    WEIGHT = {"low": 1, "normal": 2, "high": 3}
    code = models.CharField(max_length=30, unique=True)
    what = models.CharField(max_length=120)
    customer_kind = models.CharField(max_length=40)
    priority = models.CharField(max_length=10, choices=PRIORITY.items(), default="normal")
    lead = models.CharField(max_length=60, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code

    @property
    def weight(self):
        return self.WEIGHT[self.priority]


class Person(models.Model):
    name = models.CharField(max_length=60)
    skills = models.JSONField(default=list)
    home_projects = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def skill_names(self):
        return [SKILLS.get(s, s) for s in self.skills]


class Bay(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=60)
    skills = models.JSONField(default=list)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"


class Shift(models.Model):
    KIND = {"day": "Day", "night": "Night"}
    STATUS = {"upcoming": "Upcoming", "live": "Live", "closed": "Closed"}
    starts_at = models.DateTimeField(unique=True)
    length_min = models.PositiveIntegerField(default=720)
    kind = models.CharField(max_length=10, choices=KIND.items())
    lead = models.ForeignKey(Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return self.label

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.length_min)

    @property
    def label(self):
        local = timezone.localtime(self.starts_at)
        weekend = local.weekday() >= 5 or (local.weekday() == 4 and self.kind == "night")
        return f"{local:%a %b} {local.day} {self.KIND[self.kind].lower()}" + (" (weekend)" if weekend else "")

    @property
    def status(self):
        now = timezone.now()
        if now < self.starts_at:
            return "upcoming"
        return "live" if now < self.ends_at else "closed"

    def minute_now(self):
        m = int((timezone.now() - self.starts_at).total_seconds() // 60)
        return max(0, min(self.length_min, m))

    def at(self, minute):
        return timezone.localtime(self.starts_at + timedelta(minutes=minute))

    def current_plan(self):
        return self.plans.filter(published=True).order_by("-number").first()


class Crew(models.Model):
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="crew")
    person = models.ForeignKey(Person, on_delete=models.CASCADE)
    from_min = models.PositiveIntegerField(default=0)
    to_min = models.PositiveIntegerField(default=720)
    left_at = models.PositiveIntegerField(null=True, blank=True)  # minute they had to leave, if they did

    class Meta:
        unique_together = [("shift", "person")]
        ordering = ["person__name"]


class Job(models.Model):
    STATUS = {"open": "Open", "done": "Done", "missed": "Missed"}
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="jobs")
    code = models.CharField(max_length=20)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    skill = models.CharField(max_length=20, choices=SKILLS.items(), blank=True)
    bays = models.JSONField(default=list)
    earliest = models.PositiveIntegerField()  # minutes after shift start
    latest = models.PositiveIntegerField()  # latest START
    minutes = models.PositiveIntegerField()
    days_lost = models.FloatField(default=1)  # project days lost if this job does not happen
    person_only = models.ForeignKey(Person, null=True, blank=True, on_delete=models.CASCADE)  # breaks
    status = models.CharField(max_length=10, choices=STATUS.items(), default="open")
    done_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("shift", "code")]
        ordering = ["earliest", "code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def is_break(self):
        return self.person_only_id is not None


class Plan(models.Model):
    """A saved version of a shift plan. Only published versions are the plan; drafts are what-ifs."""
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="plans")
    number = models.PositiveIntegerField()
    assign = models.JSONField(default=dict)
    missed = models.JSONField(default=list)
    reason = models.CharField(max_length=200)
    published = models.BooleanField(default=False)
    made_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    made_at = models.DateTimeField(default=timezone.now)
    incident = models.ForeignKey("Incident", null=True, blank=True, on_delete=models.SET_NULL, related_name="plans")

    class Meta:
        unique_together = [("shift", "number")]
        ordering = ["shift", "number"]

    def as_dict(self):
        return {"assign": self.assign, "missed": self.missed}


class Cause(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    where = models.CharField(max_length=40)
    sign = models.CharField(max_length=200)
    fix_idea = models.CharField(max_length=300)
    keywords = models.JSONField(default=list)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def live_sop(self):
        return self.sops.filter(retired_at__isnull=True).order_by("-version").first()


class Incident(models.Model):
    LEVEL = {"my call": "My call", "project lead": "Project lead", "leadership": "Leadership"}
    STATUS = {"open": "Open", "waiting": "Waiting for leadership", "closed": "Closed"}
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="incidents")
    at_min = models.PositiveIntegerField()
    opened_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField()
    cause = models.ForeignKey(Cause, null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents")
    read_by = models.CharField(max_length=20, default="keywords")  # keywords | claude | person
    safety = models.BooleanField(default=False)
    bay_down = models.CharField(max_length=10, blank=True)
    bay_down_until = models.PositiveIntegerField(null=True, blank=True)
    person_out = models.ForeignKey(Person, null=True, blank=True, on_delete=models.SET_NULL)
    hands_on_min = models.PositiveIntegerField(default=0)
    days_lost = models.JSONField(default=dict)  # project code -> days
    level = models.CharField(max_length=20, choices=LEVEL.items())
    why = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=STATUS.items(), default="open")
    decision = models.TextField(blank=True)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    @property
    def when(self):
        return self.shift.at(self.at_min)

    @property
    def total_days_lost(self):
        return sum(self.days_lost.values())

    @property
    def title(self):
        return self.cause.name if self.cause else (self.notes[:70] + ("…" if len(self.notes) > 70 else ""))


class Sop(models.Model):
    cause = models.ForeignKey(Cause, on_delete=models.CASCADE, related_name="sops")
    version = models.PositiveIntegerField(default=1)
    first_sign = models.CharField(max_length=200)
    steps = models.JSONField(default=list)
    written_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    live_from = models.DateTimeField(default=timezone.now)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("cause", "version")]
        ordering = ["cause__name", "-version"]


class EngineeringAsk(models.Model):
    STATUS = {"sent": "Sent", "planned": "Planned", "shipped": "Shipped", "declined": "Declined"}
    cause = models.ForeignKey(Cause, on_delete=models.CASCADE, related_name="asks")
    title = models.CharField(max_length=160)
    body = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS.items(), default="sent")
    sent_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    sent_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-sent_at"]


class Handoff(models.Model):
    shift = models.OneToOneField(Shift, on_delete=models.CASCADE, related_name="handoff")
    text = models.TextField()
    open_jobs = models.JSONField(default=list)  # [{code, name, owner}] each must be accepted by name
    written_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    written_at = models.DateTimeField(default=timezone.now)
    accepted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    accepted_at = models.DateTimeField(null=True, blank=True)


class Event(models.Model):
    """Everything that changed, who did it and when."""
    at = models.DateTimeField(default=timezone.now)
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL)
    what = models.CharField(max_length=300)
    link = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-at"]
