"""Lab setup: everything the planner needs to know about this lab, kept by the lab itself."""
import os
import secrets

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import forms as F
from . import services
from .models import (
    ROLES,
    Bay,
    Cause,
    CrewPattern,
    Job,
    JobTemplate,
    Person,
    Profile,
    Project,
    RunType,
    ShiftType,
    Site,
    Skill,
    skill_names,
)


def can_manage(request):
    u = request.user
    p = getattr(u, "profile", None)
    return u.is_superuser or (p and p.role in ("ops", "leadership"))


def need_manage(request):
    if not can_manage(request):
        raise PermissionDenied("Only operations and leadership can change the lab setup.")


# ---- First run ------------------------------------------------------------------------------------------------
def welcome(request):
    if User.objects.exists():
        return redirect("today")
    form = F.WelcomeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        need = os.environ.get("SETUP_TOKEN", "")
        if need and not secrets.compare_digest(d["token"] or "", need):
            form.add_error("token", "That setup code is not right.")
        else:
            with transaction.atomic():
                site = Site.get()
                site.name, site.timezone = d["lab"], d["timezone"]
                site.save()
                first, _, last = d["full_name"].partition(" ")
                u = User.objects.create_superuser(d["username"], "", d["password"], first_name=first, last_name=last)
                Profile.objects.create(user=u, role="ops")
                services.log(u, f"Created the lab '{site.name}'")
            login(request, u)
            return redirect("setup")
    return render(request, "desk/welcome.html", {"form": form, "needs_token": bool(os.environ.get("SETUP_TOKEN"))})


def account(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    for f in form.fields.values():
        f.help_text = ""
    if request.method == "POST" and form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        prof = getattr(request.user, "profile", None)
        if prof and prof.must_change_password:
            prof.must_change_password = False
            prof.save()
        messages.success(request, "Password changed.")
        return redirect("today")
    forced = getattr(getattr(request.user, "profile", None), "must_change_password", False)
    return render(request, "desk/account.html", {"form": form, "forced": forced})


# ---- Overview -------------------------------------------------------------------------------------------------
def setup(request):
    steps = services.setup_status()
    return render(request, "desk/setup.html", {
        "steps": steps, "done": sum(s["done"] for s in steps), "site": Site.get(), "manage": can_manage(request),
        "counts": {"skills": Skill.objects.count(), "bays": Bay.objects.count(), "people": Person.objects.count(),
                   "projects": Project.objects.count(), "shifts": ShiftType.objects.count(),
                   "jobs": JobTemplate.objects.count(), "runs": RunType.objects.count(),
                   "causes": Cause.objects.count(), "team": User.objects.count()}})


# ---- Generic list + form for the simple tables ---------------------------------------------------------------
def _in_use_skill(o):
    used = [p.name for p in Person.objects.all() if o.code in p.skills][:3]
    used += [b.code for b in Bay.objects.all() if o.code in b.skills][:3]
    if used or JobTemplate.objects.filter(skill=o.code).exists():
        return "It is still used by " + (", ".join(used) or "recurring jobs") + ". Remove it there first."
    return None


def _in_use_person(o):
    if o.crew_set.exists():
        return "They have worked shifts, so their history is kept. Untick Active instead."
    return None


def _in_use_project(o):
    if Job.objects.filter(project=o).exists():
        return "It has jobs on shifts, so its history is kept. Untick Active instead."
    return None


def _in_use_bay(o):
    return None


def _in_use_cause(o):
    return "Incidents are tagged with it." if o.incidents.exists() else None


TABLES = {
    "skills": {"model": Skill, "form": F.SkillForm, "title": "Skills", "one": "skill",
               "help": "The kinds of work that need a trained person. People, bays and jobs are matched on these.",
               "cols": ["Skill", "People", "Bays"],
               "row": lambda o: [o.name, sum(1 for p in Person.objects.filter(active=True) if o.code in p.skills),
                                 ", ".join(b.code for b in Bay.objects.all() if o.code in b.skills) or "—"],
               "in_use": _in_use_skill},
    "bays": {"model": Bay, "form": F.BayForm, "title": "Bays", "one": "bay",
             "help": "Workcells, instruments and benches. A job only goes to a bay that can do its skill, "
                     "and a bay runs one job at a time.",
             "cols": ["Code", "Name", "Work it can do", ""],
             "row": lambda o: [o.code, o.name, ", ".join(o.skill_names()) or "—", "" if o.active else "inactive"],
             "in_use": _in_use_bay},
    "people": {"model": Person, "form": F.PersonForm, "title": "People", "one": "person",
               "help": "Everyone who works shifts. The planner only gives someone work they have the skill for.",
               "cols": ["Name", "Skills", "Usual shifts", ""],
               "row": lambda o: [o.name, ", ".join(o.skill_names()) or "—",
                                 ", ".join(f"{c.shift_type.name} ({c.days_label})" for c in o.patterns.all()) or "—",
                                 "" if o.active else "inactive"],
               "in_use": _in_use_person},
    "projects": {"model": Project, "form": F.ProjectForm, "title": "Projects", "one": "project",
                 "help": "Customer and internal programs. Priority decides what gives way first when not everything "
                         "fits on a shift.",
                 "cols": ["Project", "Customer", "Priority", "Lead", ""],
                 "row": lambda o: [o.code, o.customer or "—", o.get_priority_display(), o.lead or "—",
                                   "" if o.active else "inactive"],
                 "in_use": _in_use_project},
    "problems": {"model": Cause, "form": F.CauseForm, "title": "Problem types", "one": "problem type",
                 "help": "Kinds of problem that can happen again. Incidents are tagged with one, so repeats are "
                         "counted and turned into SOPs and engineering requests. New ones can also be added while "
                         "logging an incident.",
                 "cols": ["Problem", "Usually at", "Incidents"],
                 "row": lambda o: [o.name, o.where or "—", o.incidents.count()],
                 "in_use": _in_use_cause},
}


def table(request, kind):
    cfg = TABLES.get(kind) or _404()
    if request.method == "POST":
        need_manage(request)
        if kind == "people" and request.POST.get("bulk"):
            names = [n.strip() for n in request.POST["bulk"].splitlines() if n.strip()]
            made = [Person.objects.get_or_create(name=n)[1] for n in names]
            services.log(request.user, f"Added {sum(made)} people")
            messages.success(request, f"Added {sum(made)} people. Open each one to tick their skills.")
            return redirect("setup_table", kind=kind)
    rows = [{"o": o, "cells": cfg["row"](o)} for o in cfg["model"].objects.all()]
    return render(request, "desk/setup_table.html", {"cfg": cfg, "kind": kind, "rows": rows,
                                                     "manage": can_manage(request)})


def _404():
    from django.http import Http404
    raise Http404


def table_edit(request, kind, pk=None):
    cfg = TABLES.get(kind) or _404()
    need_manage(request)
    obj = get_object_or_404(cfg["model"], pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and obj:
        why = cfg["in_use"](obj)
        if why:
            messages.error(request, f"Can't delete: {why}")
            return redirect("setup_edit", kind=kind, pk=pk)
        obj.delete()
        services.log(request.user, f"Deleted {cfg['one']} {obj}")
        services.rebuild_upcoming()
        messages.success(request, f"Deleted {obj}.")
        return redirect("setup_table", kind=kind)
    form = cfg["form"](request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        services.log(request.user, f"{'Updated' if obj else 'Added'} {cfg['one']} {o}")
        n = services.rebuild_upcoming()
        messages.success(request, f"Saved {o}." + (f" {n} upcoming shift{'s' if n != 1 else ''} rebuilt." if n else ""))
        if request.POST.get("another"):
            return redirect("setup_new", kind=kind)
        return redirect("setup_table", kind=kind)
    return render(request, "desk/setup_form.html", {"cfg": cfg, "kind": kind, "form": form, "obj": obj,
                                                    "back": f"/setup/{kind}/"})


# ---- Shift pattern --------------------------------------------------------------------------------------------
def shift_types(request):
    types = ShiftType.objects.prefetch_related("crew_patterns__person")
    return render(request, "desk/setup_shifts.html", {"types": types, "manage": can_manage(request)})


def shift_type_edit(request, pk=None):
    need_manage(request)
    obj = get_object_or_404(ShiftType, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and obj:
        if obj.shifts.filter(incidents__isnull=False).exists():
            messages.error(request, "Can't delete: shifts of this type have incidents. Untick Active instead.")
            return redirect("shift_type_edit", pk=pk)
        obj.shifts.filter(incidents__isnull=True, starts_at__gt=timezone.now()).delete()
        obj.delete()
        services.log(request.user, f"Deleted shift {obj.name}")
        return redirect("setup_shifts")
    form = F.ShiftTypeForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        services.log(request.user, f"{'Updated' if obj else 'Added'} shift {o.name} ({o.hours_label}, {o.days_label})")
        services.rebuild_upcoming()
        messages.success(request, f"Saved {o.name}." + ("" if obj else " Now add who works it."))
        return redirect("setup_shifts")
    return render(request, "desk/setup_form.html", {"cfg": {"title": "Shift", "one": "shift"}, "kind": "shifts",
                                                    "form": form, "obj": obj, "back": "/setup/shifts/"})


def crew_pattern_edit(request, st, pk=None):
    need_manage(request)
    stype = get_object_or_404(ShiftType, pk=st)
    obj = get_object_or_404(CrewPattern, pk=pk, shift_type=stype) if pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and obj:
        obj.delete()
        services.log(request.user, f"Removed {obj.person} from the {stype.name} crew")
        services.rebuild_upcoming()
        return redirect("setup_shifts")
    form = F.CrewPatternForm(request.POST or None, instance=obj, shift_type=stype)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        if o.is_lead:
            CrewPattern.objects.filter(shift_type=stype).exclude(pk=o.pk).update(is_lead=False)
        services.log(request.user, f"{o.person} on {stype.name}: {o.days_label}")
        services.rebuild_upcoming()
        messages.success(request, f"{o.person} is on {stype.name}, {o.days_label}.")
        if request.POST.get("another"):
            return redirect("crew_pattern_new", st=stype.pk)
        return redirect("setup_shifts")
    return render(request, "desk/setup_form.html", {
        "cfg": {"title": f"{stype.name} crew", "one": "crew member",
                "help": f"{stype.name} runs {stype.hours_label}, {stype.days_label}."},
        "kind": "shifts", "form": form, "obj": obj, "back": "/setup/shifts/"})


# ---- Recurring work -------------------------------------------------------------------------------------------
def job_templates(request):
    rows = JobTemplate.objects.select_related("shift_type", "project")
    for r in rows:
        r.window = f"{r.shift_type.clock(r.earliest)}–{r.shift_type.clock(r.latest)}"
        r.skill_name = (skill_names([r.skill]) or [""])[0]
    by_type = {}
    for r in rows:
        by_type.setdefault(r.shift_type, []).append(r)
    return render(request, "desk/setup_jobs.html", {"by_type": by_type, "manage": can_manage(request),
                                                    "has_types": ShiftType.objects.exists()})


def job_template_edit(request, pk=None):
    need_manage(request)
    obj = get_object_or_404(JobTemplate, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and obj:
        obj.delete()
        services.log(request.user, f"Deleted recurring job {obj.name}")
        services.rebuild_upcoming()
        return redirect("setup_jobs")
    init = {}
    if not obj and request.GET.get("shift"):
        st = ShiftType.objects.filter(pk=request.GET["shift"]).first()
        if st:
            init = {"shift_type": st, "days": st.days}
    form = F.JobTemplateForm(request.POST or None, instance=obj, initial=init)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        services.log(request.user, f"{'Updated' if obj else 'Added'} recurring job {o.name} on {o.shift_type}")
        services.rebuild_upcoming()
        messages.success(request, f"Saved {o.name}. It goes on every {o.shift_type.name} shift, {o.days_label}.")
        if request.POST.get("another"):
            return redirect(f"/setup/jobs/new/?shift={o.shift_type_id}")
        return redirect("setup_jobs")
    return render(request, "desk/setup_form.html", {
        "cfg": {"title": "Recurring job", "one": "recurring job",
                "help": "Times are clock times. The planner picks the exact start inside the window."},
        "kind": "jobs", "form": form, "obj": obj, "back": "/setup/jobs/"})


# ---- Run types ------------------------------------------------------------------------------------------------
def run_types(request):
    rows = RunType.objects.select_related("project")
    return render(request, "desk/setup_runs.html", {"rows": rows, "manage": can_manage(request)})


def run_type_edit(request, pk=None):
    need_manage(request)
    obj = get_object_or_404(RunType, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("action") == "delete" and obj:
        obj.delete()
        services.log(request.user, f"Deleted run type {obj.name}")
        return redirect("setup_runs")
    form = F.RunTypeForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        services.log(request.user, f"{'Updated' if obj else 'Added'} run type {o.name}")
        messages.success(request, f"Saved {o.name}.")
        return redirect("setup_runs")
    return render(request, "desk/setup_run_form.html", {"form": form, "obj": obj})


# ---- Team -----------------------------------------------------------------------------------------------------
def team(request):
    users = User.objects.select_related("profile", "profile__person").order_by("username")
    return render(request, "desk/setup_team.html", {"users": users, "manage": can_manage(request), "roles": ROLES,
                                                    "new": request.session.pop("new_password", None)})


def team_edit(request, pk=None):
    need_manage(request)
    u = get_object_or_404(User, pk=pk) if pk else None
    prof = getattr(u, "profile", None) if u else None
    if request.method == "POST" and u and request.POST.get("action") in ("reset", "disable", "enable"):
        act = request.POST["action"]
        if u == request.user:
            messages.error(request, "You can't do that to your own account.")
        elif act == "reset":
            pw = secrets.token_urlsafe(9)
            u.set_password(pw)
            u.save()
            Profile.objects.update_or_create(user=u, defaults={"must_change_password": True})
            services.log(request.user, f"Reset the password for {u.username}")
            request.session["new_password"] = {"username": u.username, "password": pw}
            return redirect("team")
        else:
            u.is_active = act == "enable"
            u.save()
            services.log(request.user, f"{'Enabled' if u.is_active else 'Disabled'} {u.username}")
            messages.success(request, f"{u.username} {'can sign in again' if u.is_active else 'can no longer sign in'}.")
        return redirect("team")
    init = {}
    if u:
        init = {"username": u.username, "full_name": u.get_full_name(), "email": u.email,
                "role": prof.role if prof else "ops", "person": prof.person if prof else None}
    form = F.TeamForm(request.POST or None, user=u, initial=init)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        first, _, last = (d["full_name"] or "").partition(" ")
        if d["person"] and Profile.objects.filter(person=d["person"]).exclude(user=u).exists():
            form.add_error("person", "Another login is already linked to this person.")
        else:
            pw = None
            if not u:
                pw = secrets.token_urlsafe(9)
                u = User.objects.create_user(d["username"], d["email"], pw)
            u.first_name, u.last_name, u.email = first, last, d["email"]
            u.save()
            Profile.objects.update_or_create(user=u, defaults={"role": d["role"], "person": d["person"],
                                                               **({"must_change_password": True} if pw else {})})
            services.log(request.user, f"{'Added' if pw else 'Updated'} login {u.username} ({ROLES[d['role']]})")
            if pw:
                request.session["new_password"] = {"username": u.username, "password": pw}
            else:
                messages.success(request, f"Saved {u.username}.")
            return redirect("team")
    return render(request, "desk/setup_form.html", {
        "cfg": {"title": "Team member", "one": "team member",
                "help": "They get a one-time password to sign in with, and pick their own on first sign-in."},
        "kind": "team", "form": form, "obj": u, "back": "/setup/team/", "no_delete": True})


def site_settings(request):
    need_manage(request)
    form = F.SiteForm(request.POST or None, instance=Site.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        services.log(request.user, "Changed lab settings")
        services.rebuild_upcoming()
        messages.success(request, "Settings saved.")
        return redirect("setup")
    return render(request, "desk/setup_form.html", {
        "cfg": {"title": "Lab settings", "one": "settings"}, "kind": "settings", "form": form, "obj": Site.get(),
        "back": "/setup/", "no_delete": True})


@require_POST
def rebuild(request):
    need_manage(request)
    n = services.rebuild_upcoming()
    messages.success(request, f"Rebuilt {n} upcoming shift{'s' if n != 1 else ''} from the weekly pattern.")
    return redirect(request.POST.get("next") or "setup")
