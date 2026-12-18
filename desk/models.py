from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

ROLES = {
    "ops": "Operations",
    "tech": "Technician",
    "lead": "Project lead",
    "leadership": "Leadership",
}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
PALETTE = ["#2563eb", "#059669", "#7c3aed", "#d97706", "#dc2626", "#0891b2", "#db2777", "#4d7c0f", "#9333ea",
           "#ea580c", "#0d9488", "#4f46e5"]


def days_label(days):
    days = sorted(days or [])
    if days == list(range(7)):
        return "Every day"
    if days == list(range(5)):
        return "Mon–Fri"
    if days == [5, 6]:
        return "Sat–Sun"
    return ", ".join(WEEKDAYS[d] for d in days) or "No days"


def unique_code(model, text, field="code", exclude_pk=None, max_len=20):
    base = (slugify(text)[:max_len - 3] or "x").lower()
    code, n = base, 2
    qs = model.objects.exclude(pk=exclude_pk) if exclude_pk else model.objects.all()
    while qs.filter(**{field: code}).exists():
        code, n = f"{base}-{n}", n + 1
    return code


class Site(models.Model):
    """One row: the lab's own settings."""
    name = models.CharField("Lab name", max_length=80, default="Foundry")
    timezone = models.CharField(max_length=60, default="America/Los_Angeles")
    escalation_days = models.PositiveIntegerField(
        "Escalate to leadership at", default=3,
        help_text="Customer project days lost by one incident before leadership has to decide.")
    break_minutes = models.PositiveIntegerField("Break length (minutes)", default=30,
                                                help_text="0 turns planned breaks off.")
    breaks_at_once = models.PositiveIntegerField("People on break at once", default=2)

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def __str__(self):
        return self.name


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=ROLES.items())
    person = models.OneToOneField("Person", null=True, blank=True, on_delete=models.SET_NULL)
    must_change_password = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.user.username} ({self.role})"


class Skill(models.Model):
    code = models.SlugField(max_length=30, unique=True)
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *a, **kw):
        if not self.code:
            self.code = unique_code(Skill, self.name, exclude_pk=self.pk, max_len=30)
        super().save(*a, **kw)


def skill_names(codes):
    names = dict(Skill.objects.values_list("code", "name"))
    return [names.get(c, c) for c in codes or []]


class Project(models.Model):
    PRIORITY = {"low": "Low", "normal": "Normal", "high": "High"}
    WEIGHT = {"low": 1, "normal": 2, "high": 3}
    code = models.CharField("Short name", max_length=30, unique=True,
                            help_text="What people call it on the floor, e.g. a customer or program name.")
    what = models.CharField("Description", max_length=120, blank=True)
    customer = models.CharField(max_length=60, blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY.items(), default="normal",
                                help_text="When not everything fits, lower priority work gives way first.")
    lead = models.CharField("Project lead", max_length=60, blank=True)
    color = models.CharField(max_length=7, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code

    @property
    def weight(self):
        return self.WEIGHT[self.priority]

    def save(self, *a, **kw):
        super().save(*a, **kw)
        if not self.color:
            self.color = PALETTE[(self.pk - 1) % len(PALETTE)]
            super().save(update_fields=["color"])


class Person(models.Model):
    name = models.CharField(max_length=60, unique=True)
    skills = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def skill_names(self):
        return skill_names(self.skills)


class Bay(models.Model):
    code = models.CharField(max_length=10, unique=True, help_text="Short label used on the floor, e.g. B3.")
    name = models.CharField(max_length=60)
    skills = models.JSONField("Work it can do", default=list, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    def skill_names(self):
        return skill_names(self.skills)


class ShiftType(models.Model):
    name = models.CharField(max_length=40, unique=True, help_text="e.g. Day, Night, Weekend day.")
    start = models.TimeField("Starts at")
    length_min = models.PositiveIntegerField("Length (minutes)", default=720)
    days = models.JSONField("Runs on", default=list)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["start", "name"]

    def __str__(self):
        return self.name

    @property
    def days_label(self):
        return days_label(self.days)

    @property
    def hours_label(self):
        end = (self.start.hour * 60 + self.start.minute + self.length_min) % 1440
        return f"{self.start:%H:%M}–{end // 60:02d}:{end % 60:02d}"

    def to_minute(self, t):
        """Clock time -> minutes after this shift starts (wraps past midnight)."""
        return ((t.hour * 60 + t.minute) - (self.start.hour * 60 + self.start.minute)) % 1440

    def clock(self, minute):
        m = (self.start.hour * 60 + self.start.minute + minute) % 1440
        return f"{m // 60:02d}:{m % 60:02d}"


class CrewPattern(models.Model):
    """Who normally works a shift type, on which days, and for which part of it."""
    shift_type = models.ForeignKey(ShiftType, on_delete=models.CASCADE, related_name="crew_patterns")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="patterns")
    days = models.JSONField(default=list)
    from_min = models.PositiveIntegerField(default=0)
    to_min = models.PositiveIntegerField(null=True, blank=True)  # None = to the end of the shift
    is_lead = models.BooleanField("Shift lead", default=False)

    class Meta:
        unique_together = [("shift_type", "person")]
        ordering = ["shift_type", "-is_lead", "person__name"]

    @property
    def days_label(self):
        return days_label(self.days)

    @property
    def hours_label(self):
        if self.from_min == 0 and self.to_min is None:
            return "Whole shift"
        st = self.shift_type
        return f"{st.clock(self.from_min)}–{st.clock(self.to_min if self.to_min is not None else st.length_min)}"


class JobTemplate(models.Model):
    """Recurring work: put on every matching shift automatically."""
    shift_type = models.ForeignKey(ShiftType, on_delete=models.CASCADE, related_name="job_templates")
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    skill = models.CharField(max_length=30)
    bays = models.JSONField(default=list)
    earliest = models.PositiveIntegerField()
    latest = models.PositiveIntegerField()
    minutes = models.PositiveIntegerField()
    days_lost = models.FloatField(default=1)
    days = models.JSONField(default=list)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["shift_type", "earliest", "name"]

    def __str__(self):
        return self.name

    @property
    def days_label(self):
        return days_label(self.days)


class RunType(models.Model):
    """A multi-step run whose later steps land on later shifts (for the start-time finder)."""
    name = models.CharField(max_length=80, unique=True)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL)
    days_lost = models.FloatField("Days lost if a step is missed", default=2)
    steps = models.JSONField(default=list)  # [{name, skill, after (min), late (min), dur (min)}]

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def total_hours(self):
        return max((s["after"] + s["dur"] for s in self.steps), default=0) / 60


class Shift(models.Model):
    STATUS = {"upcoming": "Upcoming", "live": "Live", "closed": "Closed"}
    shift_type = models.ForeignKey(ShiftType, null=True, blank=True, on_delete=models.SET_NULL, related_name="shifts")
    name = models.CharField(max_length=40)
    starts_at = models.DateTimeField()
    length_min = models.PositiveIntegerField(default=720)
    lead = models.ForeignKey(Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    edited = models.BooleanField(default=False)  # changed by hand: the weekly pattern no longer rebuilds it

    class Meta:
        ordering = ["starts_at"]
        unique_together = [("shift_type", "starts_at")]

    def __str__(self):
        return self.label

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.length_min)

    @property
    def label(self):
        local = timezone.localtime(self.starts_at)
        return f"{local:%a %b} {local.day} · {self.name}"

    @property
    def hours_label(self):
        return f"{timezone.localtime(self.starts_at):%H:%M}–{timezone.localtime(self.ends_at):%H:%M}"

    @property
    def status(self):
        now = timezone.now()
        if now < self.starts_at:
            return "upcoming"
        return "live" if now < self.ends_at else "closed"

    def get_status_display(self):
        return self.STATUS[self.status]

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
    skill = models.CharField(max_length=30, blank=True)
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
    """A kind of problem that can happen again. Incidents are tagged with one so repeats can be counted."""
    code = models.SlugField(max_length=30, unique=True)
    name = models.CharField(max_length=100, unique=True)
    where = models.CharField("Usually at", max_length=40, blank=True, help_text="A bay code, or e.g. 'Whole lab'.")
    sign = models.CharField("First sign", max_length=200, blank=True)
    fix_idea = models.CharField("Lasting fix idea", max_length=300, blank=True)
    keywords = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *a, **kw):
        if not self.code:
            self.code = unique_code(Cause, self.name, exclude_pk=self.pk, max_len=30)
        super().save(*a, **kw)

    def live_sop(self):
        return self.sops.filter(retired_at__isnull=True).order_by("-version").first()


class Incident(models.Model):
    LEVEL = {"my call": "Shift call", "project lead": "Project lead", "leadership": "Leadership"}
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
