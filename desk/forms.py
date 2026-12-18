from zoneinfo import available_timezones

from django import forms
from django.contrib.auth.models import User

from .models import (
    ROLES,
    WEEKDAYS,
    Bay,
    Cause,
    CrewPattern,
    JobTemplate,
    Person,
    Project,
    RunType,
    ShiftType,
    Site,
    Skill,
)


def tz_choices():
    return [("UTC", "UTC")] + [(z, z) for z in sorted(available_timezones()) if "/" in z and not z.startswith(("Etc/", "SystemV"))]


CHECKS = forms.CheckboxSelectMultiple(attrs={"class": "checks"})
TIME = forms.TimeInput(format="%H:%M", attrs={"type": "time"})


def skill_choices():
    return [(s.code, s.name) for s in Skill.objects.all()]


def bay_choices():
    return [(b.code, f"{b.code} {b.name}") for b in Bay.objects.filter(active=True)]


DAY_CHOICES = [(i, d) for i, d in enumerate(WEEKDAYS)]


class DaysField(forms.TypedMultipleChoiceField):
    def __init__(self, **kw):
        kw.setdefault("label", "Days")
        super().__init__(choices=DAY_CHOICES, coerce=int, widget=CHECKS, **kw)


class SkillForm(forms.ModelForm):
    class Meta:
        model = Skill
        fields = ["name"]
        help_texts = {"name": "e.g. Cell culture, Liquid handling, Robot recovery."}


class BayForm(forms.ModelForm):
    skills = forms.MultipleChoiceField(label="Work it can do", required=False, widget=CHECKS)

    class Meta:
        model = Bay
        fields = ["code", "name", "skills", "active"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["skills"].choices = skill_choices()


class PersonForm(forms.ModelForm):
    skills = forms.MultipleChoiceField(required=False, widget=CHECKS,
                                       help_text="The planner only gives someone work they are trained for.")

    class Meta:
        model = Person
        fields = ["name", "skills", "active"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["skills"].choices = skill_choices()


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["code", "what", "customer", "priority", "lead", "active"]


class ShiftTypeForm(forms.ModelForm):
    hours = forms.DecimalField(label="Length (hours)", min_value=1, max_value=24, decimal_places=2, initial=12)
    days = DaysField(label="Runs on")

    class Meta:
        model = ShiftType
        fields = ["name", "start", "hours", "days", "active"]
        widgets = {"start": TIME}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance.pk:
            self.fields["hours"].initial = self.instance.length_min / 60

    def save(self, commit=True):
        self.instance.length_min = int(self.cleaned_data["hours"] * 60)
        return super().save(commit)


class CrewPatternForm(forms.ModelForm):
    days = DaysField()
    arrives = forms.TimeField(label="From", required=False, widget=TIME, help_text="Leave empty for the whole shift.")
    leaves = forms.TimeField(label="Until", required=False, widget=TIME)

    class Meta:
        model = CrewPattern
        fields = ["person", "days", "arrives", "leaves", "is_lead"]

    def __init__(self, *a, shift_type=None, **kw):
        super().__init__(*a, **kw)
        self.st = shift_type or self.instance.shift_type
        self.fields["person"].queryset = Person.objects.filter(active=True)
        if not self.instance.pk:
            self.fields["days"].initial = self.st.days
        else:
            if self.instance.from_min:
                self.fields["arrives"].initial = self.st.clock(self.instance.from_min)
            if self.instance.to_min is not None:
                self.fields["leaves"].initial = self.st.clock(self.instance.to_min)

    def clean(self):
        d = super().clean()
        a, b = d.get("arrives"), d.get("leaves")
        f = self.st.to_minute(a) if a else 0
        t = self.st.to_minute(b) if b else None
        if t == 0:
            t = self.st.length_min
        if t is not None and (t <= f or t > self.st.length_min):
            raise forms.ValidationError(f"Times have to fall inside the shift ({self.st.hours_label}).")
        if f >= self.st.length_min:
            raise forms.ValidationError(f"Times have to fall inside the shift ({self.st.hours_label}).")
        bad = [x for x in d.get("days") or [] if x not in self.st.days]
        if bad:
            raise forms.ValidationError(f"{self.st.name} does not run on {', '.join(WEEKDAYS[x] for x in bad)}.")
        dupe = CrewPattern.objects.filter(shift_type=self.st, person=d.get("person")).exclude(pk=self.instance.pk)
        if dupe.exists():
            raise forms.ValidationError("This person is already on this shift's crew. Edit that row instead.")
        self.instance.shift_type, self.instance.from_min, self.instance.to_min = self.st, f, t
        return d


class _JobTimes(forms.Form):
    """Shared by recurring jobs and one-off jobs: clock times in, minutes from shift start out."""

    def _times(self, d, start_of, length, label):
        e, latest, dur = d.get("earliest_at"), d.get("latest_at"), d.get("minutes")
        if e is None or latest is None or not dur:
            return None
        est, lst = start_of(e), start_of(latest)
        if lst < est:
            raise forms.ValidationError("The latest start is before the earliest start.")
        if lst + dur > length:
            raise forms.ValidationError(f"It would run past the end of the shift ({label}).")
        return est, lst


def _skill_and_bays(form):
    form.fields["skill"].choices = skill_choices()
    form.fields["bays"].choices = bay_choices()


class JobTemplateForm(forms.ModelForm):
    skill = forms.ChoiceField(help_text="Only people with this skill get the job.")
    bays = forms.MultipleChoiceField(required=False, widget=CHECKS,
                                     help_text="Leave empty for any bay that can do this skill.")
    earliest_at = forms.TimeField(label="Earliest start", widget=TIME)
    latest_at = forms.TimeField(label="Latest start", widget=TIME)
    days = DaysField()

    class Meta:
        model = JobTemplate
        fields = ["shift_type", "project", "name", "skill", "bays", "earliest_at", "latest_at", "minutes",
                  "days_lost", "days", "active"]
        labels = {"minutes": "Takes (minutes)", "days_lost": "Project days lost if missed", "shift_type": "Shift"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        _skill_and_bays(self)
        self.fields["project"].queryset = Project.objects.filter(active=True)
        i = self.instance
        if i.pk:
            self.fields["earliest_at"].initial = i.shift_type.clock(i.earliest)
            self.fields["latest_at"].initial = i.shift_type.clock(i.latest)

    def clean(self):
        d = super().clean()
        st = d.get("shift_type")
        if not st:
            return d
        r = _JobTimes()._times(d, st.to_minute, st.length_min, st.hours_label)
        if r:
            self.instance.earliest, self.instance.latest = r
        if d.get("skill") and not d.get("bays") and not any(d["skill"] in b.skills for b in Bay.objects.all()):
            raise forms.ValidationError("No bay can do this skill yet. Add it to a bay first.")
        bad = [x for x in d.get("days") or [] if x not in st.days]
        if bad:
            raise forms.ValidationError(f"{st.name} does not run on {', '.join(WEEKDAYS[x] for x in bad)}.")
        return d


class OneOffJobForm(forms.Form):
    project = forms.ModelChoiceField(Project.objects.none(), required=False)
    name = forms.CharField(max_length=120)
    skill = forms.ChoiceField()
    bays = forms.MultipleChoiceField(required=False, widget=CHECKS,
                                     help_text="Leave empty for any bay that can do this skill.")
    earliest_at = forms.TimeField(label="Earliest start", widget=TIME)
    latest_at = forms.TimeField(label="Latest start", widget=TIME)
    minutes = forms.IntegerField(label="Takes (minutes)", min_value=5, max_value=720)
    days_lost = forms.FloatField(label="Project days lost if missed", min_value=0, initial=1)

    def __init__(self, *a, shift=None, **kw):
        super().__init__(*a, **kw)
        self.shift = shift
        _skill_and_bays(self)
        self.fields["project"].queryset = Project.objects.filter(active=True)

    def clean(self):
        d = super().clean()
        s = self.shift
        start = s.at(0)

        def rel(t):
            return ((t.hour * 60 + t.minute) - (start.hour * 60 + start.minute)) % 1440
        r = _JobTimes()._times(d, rel, s.length_min, s.hours_label)
        if r:
            d["earliest"], d["latest"] = r
        return d


class CrewAddForm(forms.Form):
    person = forms.ModelChoiceField(Person.objects.none())
    arrives = forms.TimeField(label="From", required=False, widget=TIME)
    leaves = forms.TimeField(label="Until", required=False, widget=TIME)

    def __init__(self, *a, shift=None, **kw):
        super().__init__(*a, **kw)
        self.shift = shift
        self.fields["person"].queryset = Person.objects.filter(active=True).exclude(crew__shift=shift)

    def clean(self):
        d = super().clean()
        s, start = self.shift, self.shift.at(0)

        def rel(t):
            return ((t.hour * 60 + t.minute) - (start.hour * 60 + start.minute)) % 1440
        f = rel(d["arrives"]) if d.get("arrives") else 0
        t = rel(d["leaves"]) if d.get("leaves") else s.length_min
        t = t or s.length_min
        if t <= f or t > s.length_min:
            raise forms.ValidationError(f"Times have to fall inside the shift ({s.hours_label}).")
        d["from_min"], d["to_min"] = f, t
        return d


class RunTypeForm(forms.ModelForm):
    class Meta:
        model = RunType
        fields = ["name", "project", "days_lost"]

    STEP_ROWS = 8

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["project"].queryset = Project.objects.filter(active=True)
        sk = [("", "—")] + skill_choices()
        old = self.instance.steps if self.instance.pk else []
        for i in range(self.STEP_ROWS):
            s = old[i] if i < len(old) else {}
            self.fields[f"s{i}_name"] = forms.CharField(required=False, initial=s.get("name"), label="Step")
            self.fields[f"s{i}_skill"] = forms.ChoiceField(choices=sk, required=False, initial=s.get("skill"),
                                                           label="Skill")
            self.fields[f"s{i}_after"] = forms.DecimalField(required=False, min_value=0, decimal_places=2,
                                                            initial=(s["after"] / 60) if s else None,
                                                            label="Hours after start")
            self.fields[f"s{i}_late"] = forms.IntegerField(required=False, min_value=0, initial=s.get("late"),
                                                           label="Can slip (min)")
            self.fields[f"s{i}_dur"] = forms.IntegerField(required=False, min_value=5, initial=s.get("dur"),
                                                          label="Takes (min)")

    def step_rows(self):
        return [[self[f"s{i}_{k}"] for k in ("name", "skill", "after", "late", "dur")] for i in range(self.STEP_ROWS)]

    def clean(self):
        d = super().clean()
        steps = []
        for i in range(self.STEP_ROWS):
            name = (d.get(f"s{i}_name") or "").strip()
            if not name:
                continue
            if not d.get(f"s{i}_skill") or d.get(f"s{i}_dur") is None or d.get(f"s{i}_after") is None:
                raise forms.ValidationError(f"Step '{name}' needs a skill, hours after start and minutes.")
            steps.append({"name": name, "skill": d[f"s{i}_skill"], "after": int(d[f"s{i}_after"] * 60),
                          "late": int(d.get(f"s{i}_late") or 0), "dur": int(d[f"s{i}_dur"])})
        if not steps:
            raise forms.ValidationError("Add at least one step.")
        steps.sort(key=lambda s: s["after"])
        if steps[0]["after"] != 0:
            raise forms.ValidationError("The first step has to be at 0 hours (the start itself).")
        self.instance.steps = steps
        return d


class CauseForm(forms.ModelForm):
    keywords_text = forms.CharField(label="Words people use for it", required=False,
                                    help_text="Comma separated. Used to recognise it in incident notes.")

    class Meta:
        model = Cause
        fields = ["name", "where", "sign", "fix_idea", "keywords_text"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["keywords_text"].initial = ", ".join(self.instance.keywords or [])

    def save(self, commit=True):
        self.instance.keywords = [k.strip().lower() for k in self.cleaned_data["keywords_text"].split(",") if k.strip()]
        return super().save(commit)


class SiteForm(forms.ModelForm):
    timezone = forms.ChoiceField(choices=tz_choices())

    class Meta:
        model = Site
        fields = ["name", "timezone", "escalation_days", "break_minutes", "breaks_at_once"]


class TeamForm(forms.Form):
    username = forms.CharField(max_length=40, help_text="What they type to sign in.")
    full_name = forms.CharField(max_length=80, required=False)
    email = forms.EmailField(required=False)
    role = forms.ChoiceField(choices=ROLES.items())
    person = forms.ModelChoiceField(Person.objects.none(), required=False, label="Works shifts as",
                                    help_text="Link a technician's login to their row in People.")

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        self.user = user
        self.fields["person"].queryset = Person.objects.filter(active=True)
        if user:
            self.fields["username"].disabled = True

    def clean_username(self):
        u = self.cleaned_data["username"].strip()
        if not self.user and User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError("That username is taken.")
        return u


class WelcomeForm(forms.Form):
    lab = forms.CharField(label="Lab name", max_length=80)
    timezone = forms.ChoiceField(choices=tz_choices(),
                                 initial="America/Los_Angeles")
    full_name = forms.CharField(label="Your name", max_length=80)
    username = forms.CharField(max_length=40)
    password = forms.CharField(widget=forms.PasswordInput, min_length=10, help_text="At least 10 characters.")
    token = forms.CharField(label="Setup code", required=False, widget=forms.PasswordInput,
                            help_text="Only needed if the person who deployed this gave you one.")

