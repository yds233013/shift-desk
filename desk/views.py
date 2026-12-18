from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import engine, notes, services
from .forms import CrewAddForm, OneOffJobForm
from .models import (
    ROLES,
    Bay,
    Cause,
    Crew,
    EngineeringAsk,
    Event,
    Handoff,
    Incident,
    Job,
    Person,
    Plan,
    Project,
    RunType,
    Shift,
    Site,
    Sop,
    skill_names,
)


def colors():
    return dict(Project.objects.values_list("code", "color"))


def role(request):
    p = getattr(request.user, "profile", None)
    return p.role if p else "ops"


def need(request, *roles):
    if request.user.is_superuser:
        return
    if role(request) not in roles:
        raise PermissionDenied(f"This needs one of: {', '.join(ROLES[r] for r in roles)}")


def health(request):
    return HttpResponse("ok")


def fresh():
    services.ensure_shifts()
    services.close_out()


def hhmm(shift, minute):
    return f"{shift.at(minute):%H:%M}"


def board(shift, plan_dict, tasks, people, jobs=None, now=None, changed=(), down=()):
    """Everything the timeline template needs, for any plan (published or a what-if)."""
    jobs = {j.code: j for j in (jobs or shift.jobs.select_related("project"))}
    by = {t["id"]: t for t in tasks}
    pal = colors()
    rows = []
    for p in people:
        blocks = []
        for tid, a in plan_dict["assign"].items():
            if a["person"] != p["id"]:
                continue
            t, j = by.get(tid), jobs.get(tid)
            if not t:
                continue
            blocks.append({
                "code": tid, "name": t["name"], "project": t["project"], "bay": a.get("bay"),
                "left": a["start"] / shift.length_min * 100, "width": (a["end"] - a["start"]) / shift.length_min * 100,
                "start": hhmm(shift, a["start"]), "end": hhmm(shift, a["end"]), "brk": bool(t.get("who")),
                "color": pal.get(t["project"]) or "#64748b", "status": j.status if j else "open",
                "changed": tid in changed, "job_id": j.id if j else None})
        rows.append({"person": p, "blocks": sorted(blocks, key=lambda b: b["left"]),
                     "off_from": p["to"] / shift.length_min * 100 if p["to"] < shift.length_min else None,
                     "on_from": p["from"] / shift.length_min * 100 if p["from"] > 0 else None})
    hours = [{"left": m / shift.length_min * 100, "label": hhmm(shift, m)} for m in range(0, shift.length_min + 1, 120)]
    missed = [{"code": tid, **by[tid], "window": f"{hhmm(shift, by[tid]['est'])}-{hhmm(shift, by[tid]['lst'])}"}
              for tid in plan_dict["missed"] if tid in by and not by[tid].get("who")]
    lost = engine.lost(plan_dict, tasks)
    used = sorted({t["project"] for t in tasks if t.get("project")})
    return {"legend": [{"code": c, "color": pal.get(c) or "#64748b"} for c in used], "rows": rows, "hours": hours, "missed": missed, "lost": lost,
            "now_left": now / shift.length_min * 100 if now is not None else None,
            "down": [{"bay": d["bay"], "from": hhmm(shift, d["from"]), "to": hhmm(shift, d["to"])} for d in down]}


def describe(change, shift, names):
    k, f, t = change["kind"], change.get("from"), change.get("to")
    if k == "dropped":
        return f"{change['id']} dropped (was {names.get(f['person'], '?')} at {hhmm(shift, f['start'])})"
    if k == "added":
        return f"{change['id']} added: {names.get(t['person'], '?')} at {hhmm(shift, t['start'])}"
    if k == "person":
        return f"{change['id']} moves from {names.get(f['person'])} to {names.get(t['person'])} at {hhmm(shift, t['start'])}"
    if k == "bay":
        return f"{change['id']} moves from {f['bay']} to {t['bay']}"
    return f"{change['id']} moves from {hhmm(shift, f['start'])} to {hhmm(shift, t['start'])}"


# ---- Today --------------------------------------------------------------------------------------------------
def today(request):
    fresh()
    shift = services.current_shift()
    steps = services.setup_status()
    if not shift:
        return render(request, "desk/empty.html", {"steps": steps, "done": sum(x["done"] for x in steps)})
    tasks, people, jobs = services.inputs(shift)
    cur = shift.current_plan()
    m = shift.minute_now() if shift.status == "live" else None
    b = board(shift, cur.as_dict(), tasks, people, jobs, now=m) if cur else None
    names = {p["id"]: p["name"] for p in people}
    soon = []
    if cur and m is not None:
        for tid, a in sorted(cur.assign.items(), key=lambda x: x[1]["start"]):
            j = next((x for x in jobs if x.code == tid), None)
            if j and not j.is_break and j.status == "open" and a["start"] <= m + 120:
                soon.append({"job": j, "who": names.get(a["person"]), "at": hhmm(shift, a["start"]), "bay": a["bay"],
                             "late": a["start"] < m})
    nxt = Shift.objects.filter(starts_at__gt=shift.starts_at).order_by("starts_at").first()
    return render(request, "desk/today.html", {
        "shift": shift, "plan": cur, "b": b, "soon": soon[:8], "next": nxt,
        "open_inc": Incident.objects.exclude(status="closed").select_related("shift", "cause"),
        "done": sum(1 for j in jobs if j.status == "done" and not j.is_break),
        "total": sum(1 for j in jobs if not j.is_break),
        "repeats": [r for r in services.repeats() if r["next"] in ("write SOP", "engineering fix")][:3],
        "setup_left": [x for x in steps if not x["done"]],
    })


# ---- Shifts -------------------------------------------------------------------------------------------------
def shifts(request):
    fresh()
    now = timezone.now()
    rows = (Shift.objects.annotate(n=Count("crew")).filter(starts_at__gte=now - timedelta(days=3))
            .prefetch_related("crew__person", "incidents"))
    out = []
    for s in rows:
        cur = s.current_plan()
        tasks, _, _ = services.inputs(s)
        out.append({"s": s, "plan": cur, "crew": [c.person.name for c in s.crew.all()],
                    "lost": engine.lost(cur.as_dict(), tasks) if cur else {},
                    "jobs": sum(1 for t in tasks if not t.get("who"))})
    return render(request, "desk/shifts.html", {"rows": out})


def shift_detail(request, pk):
    shift = get_object_or_404(Shift, pk=pk)
    tasks, people, jobs = services.inputs(shift)
    cur = shift.current_plan()
    for j in jobs:
        j.window = f"{hhmm(shift, j.earliest)}-{hhmm(shift, j.latest)}"
    m = shift.minute_now() if shift.status == "live" else (0 if shift.status == "upcoming" else None)
    ctx = {"shift": shift, "plan": cur, "people": people, "bays": Bay.objects.all(),
           "crew": shift.crew.select_related("person"), "history": shift.plans.order_by("-number"),
           "jobs": [j for j in jobs if not j.is_break], "minute_now": m or 0,
           "times": [{"m": x, "label": hhmm(shift, x)} for x in range(0, shift.length_min, 30)],
           "crew_form": CrewAddForm(shift=shift), "job_form": OneOffJobForm(shift=shift),
           "can_edit": shift.status != "closed" and (request.user.is_superuser or role(request) == "ops")}
    for c in ctx["crew"]:
        c.hours = f"{hhmm(shift, c.from_min)}–{hhmm(shift, c.to_min)}"
    for j in ctx["jobs"]:
        j.skill_name = (skill_names([j.skill]) or [""])[0]
    preview = None
    if request.method == "POST":
        need(request, "ops", "leadership")
        at = int(request.POST.get("at", m or 0))
        down, out = [], []
        if request.POST.get("bay"):
            down.append({"bay": request.POST["bay"], "from": at,
                         "to": int(request.POST.get("bay_until") or shift.length_min)})
        if request.POST.get("person"):
            out.append({"person": request.POST["person"], "from": at})
        w = services.what_if(shift, at, down=down, out=out)
        names = {p["id"]: p["name"] for p in people}
        preview = {"w": w, "at": at, "down": down, "out": out,
                   "b": board(shift, w["plan"], tasks, people, jobs, now=at,
                              changed={c["id"] for c in w["changes"]}, down=down),
                   "changes": [describe(c, shift, names) for c in w["changes"] if not c["id"].startswith("BRK")],
                   "esc": engine.escalate(False, w["new_loss"], Site.get().escalation_days),
                   "who_out": names.get(out[0]["person"]) if out else None}
        request.session[f"preview-{shift.id}"] = {"plan": w["plan"], "reason": request.POST.get("reason") or
                                                  "What-if applied"}
    ctx["preview"] = preview
    if cur:
        ctx["b"] = board(shift, cur.as_dict(), tasks, people, jobs, now=m if shift.status == "live" else None)
    return render(request, "desk/shift.html", ctx)


@require_POST
def shift_publish(request, pk):
    need(request, "ops", "leadership")
    shift = get_object_or_404(Shift, pk=pk)
    data = request.session.pop(f"preview-{shift.id}", None)
    if not data:
        messages.error(request, "Nothing to publish: run a what-if first.")
        return redirect("shift", pk=pk)
    reason = request.POST.get("reason") or data["reason"]
    tasks, people, _ = services.inputs(shift)
    bad = engine.check(data["plan"], tasks, people)
    if bad:
        messages.error(request, "Refused, the plan breaks a rule: " + "; ".join(bad[:3]))
        return redirect("shift", pk=pk)
    p = services.publish(shift, data["plan"], reason, request.user)
    messages.success(request, f"Plan v{p.number} is now the plan for {shift.label}.")
    return redirect("shift", pk=pk)


@require_POST
def shift_edit(request, pk):
    need(request, "ops")
    shift = get_object_or_404(Shift, pk=pk)
    if shift.status == "closed":
        messages.error(request, "This shift is over and can't be changed.")
        return redirect("shift", pk=pk)
    act = request.POST.get("action")
    if act == "add_crew":
        f = CrewAddForm(request.POST, shift=shift)
        if not f.is_valid():
            messages.error(request, "Couldn't add: " + " ".join(e for es in f.errors.values() for e in es))
            return redirect("shift", pk=pk)
        c = Crew.objects.create(shift=shift, person=f.cleaned_data["person"], from_min=f.cleaned_data["from_min"],
                                to_min=f.cleaned_data["to_min"])
        services.add_break(shift, c)
        what = f"Added {c.person} to the crew"
    elif act == "remove_crew":
        c = get_object_or_404(Crew, pk=request.POST.get("crew"), shift=shift)
        if shift.status == "live":
            messages.error(request, "The shift is running: log it as an incident (someone leaves) instead.")
            return redirect("shift", pk=pk)
        shift.jobs.filter(person_only=c.person).delete()
        c.delete()
        what = f"Took {c.person} off the crew"
    elif act == "add_job":
        f = OneOffJobForm(request.POST, shift=shift)
        if not f.is_valid():
            messages.error(request, "Couldn't add: " + " ".join(e for es in f.errors.values() for e in es))
            return redirect("shift", pk=pk)
        d = f.cleaned_data
        j = Job.objects.create(shift=shift, code=services.next_job_code(shift, d["project"]), project=d["project"],
                               name=d["name"], skill=d["skill"], bays=d["bays"] or services.skill_bays(d["skill"]),
                               earliest=d["earliest"], latest=d["latest"], minutes=d["minutes"],
                               days_lost=d["days_lost"])
        what = f"Added job {j.code} {j.name}"
    elif act == "remove_job":
        j = get_object_or_404(Job, pk=request.POST.get("job"), shift=shift)
        if j.status == "done":
            messages.error(request, "That job is done and stays in the record.")
            return redirect("shift", pk=pk)
        j.delete()
        what = f"Removed job {j.code} {j.name}"
    elif act == "lead":
        shift.lead = shift.crew.filter(person_id=request.POST.get("person")).first().person
        shift.save()
        services.log(request.user, f"{shift.lead} leads {shift.label}", shift)
        return redirect("shift", pk=pk)
    else:
        return redirect("shift", pk=pk)
    p = services.replan(shift, request.user, what)
    services.log(request.user, f"{what} on {shift.label}", shift, f"/shifts/{shift.id}/")
    messages.success(request, f"{what}. Plan v{p.number} is live" +
                     (f"; {len(p.missed)} job{'s' if len(p.missed) != 1 else ''} can't fit." if p.missed else "."))
    return redirect("shift", pk=pk)


def key_people(request, pk):
    shift = get_object_or_404(Shift, pk=pk)
    rows = services.key_people(shift)
    for r in rows:
        r["person"]["skill_names"] = skill_names(r["person"]["skills"])
    return render(request, "desk/key_people.html", {"shift": shift, "rows": rows})


@require_POST
def job_done(request, pk):
    need(request, "ops", "tech")
    j = get_object_or_404(Job, pk=pk)
    j.status = "open" if j.status == "done" else "done"
    j.done_by, j.done_at = (request.user, timezone.now()) if j.status == "done" else (None, None)
    j.save()
    services.log(request.user, f"{j.code} {j.name} marked {j.status}", j.shift)
    return redirect(request.POST.get("next") or "today")


def brief(request, pk):
    shift = get_object_or_404(Shift, pk=pk)
    tasks, people, _jobs = services.inputs(shift)
    cur = shift.current_plan()
    names = {p["id"]: p["name"] for p in people}
    per = {p["id"]: [] for p in people}
    if cur:
        for tid, a in sorted(cur.assign.items(), key=lambda x: x[1]["start"]):
            t = next(x for x in tasks if x["id"] == tid)
            per[a["person"]].append({"t": t, "a": a, "at": hhmm(shift, a["start"])})
    prev = Shift.objects.filter(starts_at__lt=shift.starts_at, crew__isnull=False).order_by("-starts_at").first()
    hand = getattr(prev, "handoff", None) if prev else None
    watch = [r for r in services.repeats() if r["n"] >= 2][:4]
    return render(request, "desk/brief.html", {
        "shift": shift, "plan": cur, "per": [{"name": names[k], "items": v} for k, v in per.items()],
        "lost": engine.lost(cur.as_dict(), tasks) if cur else {}, "hand": hand, "prev": prev, "watch": watch,
        "missed": [t for t in tasks if cur and t["id"] in cur.missed and not t.get("who")]})


def handoff(request, pk):
    shift = get_object_or_404(Shift, pk=pk)
    h = Handoff.objects.filter(shift=shift).first()
    draft, open_jobs = services.handoff_draft(shift)
    if request.method == "POST":
        if request.POST.get("action") == "write":
            need(request, "ops", "tech")
            services.write_handoff(shift, request.user, request.POST.get("text") or draft)
            messages.success(request, "Handoff saved. The next shift lead has to accept it, naming an owner for "
                                      "each open job.")
        elif request.POST.get("action") == "accept" and h:
            need(request, "ops", "tech")
            owners = {o["code"]: request.POST.get(f"owner-{o['code']}", "") for o in h.open_jobs}
            missing = services.accept_handoff(h, request.user, owners)
            if missing:
                messages.error(request, "Not accepted: every open job needs one name. Missing: " + ", ".join(missing))
            else:
                messages.success(request, "Handoff accepted. Every open job has a named owner.")
        return redirect("handoff", pk=pk)
    nxt = Shift.objects.filter(starts_at__gt=shift.starts_at, crew__isnull=False).order_by("starts_at").first()
    return render(request, "desk/handoff.html", {"shift": shift, "h": h, "draft": draft, "open_jobs": open_jobs,
                                                 "next_crew": [c.person.name for c in nxt.crew.all()] if nxt else []})


# ---- Incidents ----------------------------------------------------------------------------------------------
def incidents(request):
    qs = Incident.objects.select_related("shift", "cause").order_by("-created_at")
    st = request.GET.get("status")
    if st:
        qs = qs.filter(status=st)
    return render(request, "desk/incidents.html", {"rows": qs[:100], "st": st})


def incident_new(request):
    need(request, "ops", "tech")
    fresh()
    shift = services.current_shift()
    if not shift or shift.status != "live":
        messages.error(request, "No shift is running right now, so there is nothing to re-plan.")
        return redirect("incidents")
    ctx = {"shift": shift, "causes": Cause.objects.all(), "bays": Bay.objects.all(),
           "crew": list(shift.crew.select_related("person")), "minute_now": shift.minute_now(),
           "times": [{"m": x, "label": hhmm(shift, x)} for x in range(0, shift.length_min + 1, 15)]}
    if request.method == "POST" and request.POST.get("step") == "read":
        note = request.POST.get("notes", "").strip()
        if not note:
            messages.error(request, "Write what happened first.")
            return render(request, "desk/incident_new.html", ctx)
        guess = notes.read(note, ctx["causes"], ctx["bays"],
                           [(c.person_id, c.person.name) for c in ctx["crew"]])
        ctx.update({"note": note, "guess": guess, "step": "confirm"})
        return render(request, "desk/incident_new.html", ctx)
    if request.method == "POST" and request.POST.get("step") == "save":
        p = request.POST
        at = int(p.get("at") or shift.minute_now())
        until = p.get("bay_until")
        cause = Cause.objects.filter(code=p.get("cause")).first() if p.get("cause") else None
        if not cause and p.get("new_cause", "").strip():
            cause, made = Cause.objects.get_or_create(name=p["new_cause"].strip()[:100],
                                                      defaults={"where": p.get("bay", "")})
            if made:
                services.log(request.user, f"New problem type: {cause.name}", link="/setup/problems/")
        inc, _draft, _w = services.open_incident(
            shift, request.user, p["notes"], at, cause=cause,
            read_by=p.get("read_by", "person"), safety=p.get("safety") == "on", bay_down=p.get("bay", ""),
            bay_down_until=int(until) if until else None,
            person_out=Person.objects.filter(pk=p.get("person") or None).first(),
            hands_on_min=int(p.get("hands_on") or 0))
        return redirect("incident", pk=inc.id)
    return render(request, "desk/incident_new.html", ctx)


def incident_detail(request, pk):
    inc = get_object_or_404(Incident.objects.select_related("shift", "cause"), pk=pk)
    shift = inc.shift
    draft = inc.plans.filter(published=False).order_by("-number").first()
    applied = inc.plans.filter(published=True).exists()
    ctx = {"inc": inc, "draft": draft, "applied": applied, "causes": Cause.objects.all()}
    if draft:
        tasks, people, jobs = services.inputs(shift)
        prev = shift.plans.filter(published=True, number__lt=draft.number).order_by("-number").first()
        names = {p["id"]: p["name"] for p in people}
        names.update({str(c.person_id): c.person.name for c in shift.crew.select_related("person")})
        changes = engine.diff(prev.as_dict(), draft.as_dict()) if prev else []
        down = ([{"bay": inc.bay_down, "from": inc.at_min, "to": inc.bay_down_until or shift.length_min}]
                if inc.bay_down else [])
        ctx.update({"b": board(shift, draft.as_dict(), tasks, people, jobs, now=inc.at_min,
                               changed={c["id"] for c in changes}, down=down),
                    "changes": [describe(c, shift, names) for c in changes if not c["id"].startswith("BRK")]})
    ctx["sop"] = inc.cause.live_sop() if inc.cause else None
    ctx["until"] = hhmm(shift, inc.bay_down_until) if inc.bay_down_until else None
    return render(request, "desk/incident.html", ctx)


@require_POST
def incident_action(request, pk):
    inc = get_object_or_404(Incident, pk=pk)
    act = request.POST.get("action")
    if act == "apply":
        need(request, "ops", "leadership")
        if inc.status == "waiting":
            messages.error(request, "Leadership has to decide first: this one is over the limit.")
        else:
            services.apply_incident_plan(inc, request.user)
            messages.success(request, "The new plan is live. Everyone on shift sees it on Today.")
    elif act == "decide":
        need(request, "leadership")
        if not request.POST.get("decision", "").strip():
            messages.error(request, "Write the decision.")
        else:
            services.decide(inc, request.user, request.POST["decision"].strip())
            messages.success(request, "Decision saved. Operations can apply the plan now.")
    elif act == "close":
        need(request, "ops", "leadership", "tech")
        services.close_incident(inc, request.user, Cause.objects.filter(code=request.POST.get("cause")).first(),
                                int(request.POST.get("hands_on") or inc.hands_on_min))
        messages.success(request, "Closed. It now counts toward the repeat-problem numbers.")
    return redirect("incident", pk=pk)


def leadership(request):
    waiting = Incident.objects.filter(status="waiting").select_related("shift", "cause")
    decided = Incident.objects.exclude(decided_at=None).select_related("shift", "decided_by").order_by("-decided_at")[:10]
    return render(request, "desk/leadership.html", {"waiting": waiting, "decided": decided})


# ---- Repeat problems, SOPs, engineering -----------------------------------------------------------------------
def repeats(request):
    rows = services.repeats()
    for r in rows:
        if r["next"] == "engineering fix":
            r["draft"] = services.ask_draft(r)
    return render(request, "desk/repeats.html", {"rows": rows, "asks": EngineeringAsk.objects.select_related("cause")})


def sop_write(request, code):
    need(request, "ops")
    c = get_object_or_404(Cause, code=code)
    old = c.live_sop()
    if request.method == "POST":
        steps = [s.strip() for s in request.POST.get("steps", "").splitlines() if s.strip()]
        if len(steps) < 2:
            messages.error(request, "An SOP needs at least two steps.")
        else:
            s = services.write_sop(c, request.user, request.POST.get("first_sign") or c.sign, steps)
            messages.success(request, f"SOP v{s.version} is live. Repeats from now on count against it.")
            return redirect("sop", pk=s.id)
    recent = c.incidents.order_by("-created_at")[:6]
    return render(request, "desk/sop_write.html", {"c": c, "old": old, "recent": recent})


@require_POST
def ask_send(request, code):
    need(request, "ops")
    c = get_object_or_404(Cause, code=code)
    services.ask_engineering(c, request.user, request.POST.get("title") or f"Fix: {c.name}", request.POST["body"])
    messages.success(request, "Sent to engineering. It stays on the list until it ships.")
    return redirect("repeats")


@require_POST
def ask_status(request, pk):
    need(request, "ops", "leadership")
    a = get_object_or_404(EngineeringAsk, pk=pk)
    a.status = request.POST["status"]
    a.save()
    services.log(request.user, f"Engineering ask '{a.title}' marked {a.status}")
    return redirect("repeats")


def sops(request):
    return render(request, "desk/sops.html", {"rows": Sop.objects.select_related("cause", "written_by")})


def sop_detail(request, pk):
    s = get_object_or_404(Sop.objects.select_related("cause"), pk=pk)
    after = [i for i in s.cause.incidents.select_related("shift")
             if i.shift.starts_at + timedelta(minutes=i.at_min) > s.live_from]
    return render(request, "desk/sop.html", {"s": s, "after": after,
                                             "versions": s.cause.sops.order_by("-version")})


# ---- Projects (for the project team meetings) --------------------------------------------------------------------
def projects(request):
    if request.method == "POST":
        need(request, "ops", "leadership")
        p = get_object_or_404(Project, code=request.POST["code"])
        p.priority = request.POST["priority"]
        p.save()
        services.log(request.user, f"{p.code} priority set to {p.get_priority_display()}")
        messages.success(request, f"{p.code} is now {p.get_priority_display()}. New plans and re-plans use it.")
        return redirect("projects")
    fresh()
    since = timezone.now() - timedelta(days=7)
    rows = []
    for p in Project.objects.filter(active=True):
        jobs = Job.objects.filter(project=p, shift__starts_at__gte=since)
        inc = [i for i in Incident.objects.filter(created_at__gte=timezone.now() - timedelta(days=30)).select_related(
            "cause") if p.code in i.days_lost]
        upcoming = jobs.filter(shift__starts_at__gt=timezone.now())
        risky = []
        for s in Shift.objects.filter(starts_at__gte=timezone.now() - timedelta(hours=12)).order_by("starts_at")[:4]:
            cur = s.current_plan()
            if cur:
                for j in s.jobs.filter(project=p, code__in=cur.missed):
                    risky.append({"shift": s, "job": j})
        rows.append({"p": p, "done": jobs.filter(status="done").count(), "missed": jobs.filter(status="missed").count(),
                     "upcoming": upcoming.count(), "incidents": inc, "days": sum(i.days_lost[p.code] for i in inc),
                     "risky": risky, "color": p.color})
    return render(request, "desk/projects.html", {"rows": rows})


# ---- Start finder ------------------------------------------------------------------------------------------------
def runs(request):
    fresh()
    first = services.current_shift()
    types = list(RunType.objects.select_related("project"))
    if not types or not first:
        return render(request, "desk/runs.html", {"types": types, "first": first})
    run = next((r for r in types if str(r.pk) == request.GET.get("run")), types[0])
    hz, steps, scan = services.scan_starts(run, first)
    names = {}
    for h in hz:
        names.update({p["id"]: p["name"] for p in h["people"]})
    pick = request.GET.get("t")
    chosen = next((x for x in scan if str(x["t"]) == pick), None)
    if chosen:
        chosen["rows"] = [{"step": steps[pl["step"]]["name"], "shift": hz[pl["shift"]]["shift"].label,
                           "who": names.get(pl["person"]), "bay": pl["bay"],
                           "at": f"{hz[pl['shift']]['shift'].at(pl['start']):%a %H:%M}"} for pl in chosen["place"]]
        if chosen["kind"] == "blocked":
            chosen["stuck"] = steps[chosen["at"]]["name"]
    counts = {k: sum(1 for x in scan if x["kind"] == k) for k in ("fits", "moves", "blocked")}
    for st in steps:
        st["skill_name"] = (skill_names([st["skill"]]) or [""])[0]
    return render(request, "desk/runs.html", {"types": types, "run": run, "steps": steps, "scan": scan,
                                              "chosen": chosen, "counts": counts, "first": first})


@require_POST
def run_book(request):
    need(request, "ops")
    first = services.current_shift()
    run = get_object_or_404(RunType, pk=request.POST["run"])
    t = int(request.POST["t"])
    res, made = services.book_run(run, first, t, request.user)
    if res["kind"] == "blocked":
        messages.error(request, "That start time no longer works. Pick another one.")
    else:
        messages.success(request, f"Booked. {len(made)} steps are now in the shift plans.")
    return redirect(f"/runs/?run={run.pk}&t={t}")


# ---- Activity, plans ----------------------------------------------------------------------------------------------
def activity(request):
    return render(request, "desk/activity.html", {"rows": Event.objects.select_related("user", "shift")[:300]})


def plan_view(request, pk):
    p = get_object_or_404(Plan, pk=pk)
    shift = p.shift
    tasks, people, jobs = services.inputs(shift)
    prev = shift.plans.filter(published=True, number__lt=p.number).order_by("-number").first()
    names = {x["id"]: x["name"] for x in people}
    changes = engine.diff(prev.as_dict(), p.as_dict()) if prev else []
    return render(request, "desk/plan.html", {
        "p": p, "shift": shift, "b": board(shift, p.as_dict(), tasks, people, jobs, changed={c["id"] for c in changes}),
        "changes": [describe(c, shift, names) for c in changes if not c["id"].startswith("BRK")]})
