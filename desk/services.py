"""Everything that changes data goes through here, so every change is checked and logged the same way."""
from __future__ import annotations

from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from . import engine
from .models import (
    Bay,
    Cause,
    Crew,
    CrewPattern,
    EngineeringAsk,
    Event,
    Handoff,
    Incident,
    Job,
    JobTemplate,
    Person,
    Plan,
    Project,
    RunType,
    Shift,
    ShiftType,
    Site,
    Skill,
    Sop,
)


def break_bays():
    # Breaks use virtual "bays": their number caps how many people are on break at once.
    return [f"BREAK{i + 1}" for i in range(max(1, Site.get().breaks_at_once))]


def skill_bays(skill):
    return [b.code for b in Bay.objects.filter(active=True) if skill in b.skills]


def log(user, what, shift=None, link=""):
    Event.objects.create(user=user if user and user.is_authenticated else None, shift=shift, what=what, link=link)


# ---- Turning database rows into engine input ----------------------------------------------------------------
def task_of(j: Job) -> dict:
    t = {"id": j.code, "project": j.project.code if j.project else None, "name": j.name, "skill": j.skill or None,
         "bays": j.bays, "est": j.earliest, "lst": j.latest, "dur": j.minutes, "loss": j.days_lost}
    if j.person_only_id:
        t["who"] = str(j.person_only_id)
    return t


def people_of(shift: Shift) -> list[dict]:
    out = []
    for c in shift.crew.select_related("person"):
        to = c.to_min if c.left_at is None else min(c.to_min, c.left_at)
        out.append({"id": str(c.person_id), "name": c.person.name, "skills": c.person.skills, "from": c.from_min,
                    "to": to})
    return out


def weights():
    return {p.code: p.weight for p in Project.objects.all()}


def inputs(shift: Shift):
    jobs = list(shift.jobs.select_related("project"))
    return [task_of(j) for j in jobs], people_of(shift), jobs


def locks_for(jobs, plan_dict):
    """Done jobs stay exactly where they were done."""
    return {j.code: plan_dict["assign"][j.code]["person"] for j in jobs
            if j.status == "done" and j.code in plan_dict["assign"]}


def lost_days(plan_dict, tasks):
    return engine.lost(plan_dict, tasks)


# ---- Plans -----------------------------------------------------------------------------------------------------
def _next_number(shift):
    last = shift.plans.order_by("-number").first()
    return (last.number + 1) if last else 1


def build_first_plan(shift, user=None, reason="Start-of-shift plan"):
    tasks, people, _ = inputs(shift)
    now = shift.minute_now() if shift.status == "live" else 0  # nothing is planned in the past
    p = engine.plan(tasks, people, weights(), now=now)
    return Plan.objects.create(shift=shift, number=_next_number(shift), assign=p["assign"], missed=p["missed"],
                               reason=reason, published=True, made_by=user)


def what_if(shift, now, down=(), out=(), tries=400):
    """Re-plan from minute `now` against the published plan. Returns the engine result plus losses before/after."""
    tasks, people, jobs = inputs(shift)
    cur = shift.current_plan()
    prev = cur.as_dict() if cur else None
    res = engine.plan(tasks, people, weights(), now=now, prev=prev, down=down, out=out,
                      locks=locks_for(jobs, prev) if prev else None, tries=tries)
    # Interrupted work that cannot be redone in time counts as missed.
    before = engine.lost(prev, tasks) if prev else {}
    after = engine.lost(res, tasks)
    new_loss = {k: v - before.get(k, 0) for k, v in after.items() if v > before.get(k, 0)}
    return {"plan": res, "prev": prev, "tasks": tasks, "people": people, "before": before, "after": after,
            "new_loss": new_loss, "changes": engine.diff(prev, res) if prev else []}


@transaction.atomic
def publish(shift, plan_dict, reason, user, incident=None):
    p = Plan.objects.create(shift=shift, number=_next_number(shift), assign=plan_dict["assign"],
                            missed=plan_dict["missed"], reason=reason, published=True, made_by=user,
                            incident=incident)
    log(user, f"Published plan v{p.number} for {shift.label}: {reason}", shift, f"/shifts/{shift.id}/")
    return p


def key_people(shift):
    """For each person: what the shift loses if they are not there at all. Empty dict = can do without them."""
    tasks, people, _ = inputs(shift)
    base = engine.lost(engine.plan(tasks, people, weights(), tries=150), tasks)
    out = []
    for p in people:
        rest = [x for x in people if x["id"] != p["id"]]
        mine = [t for t in tasks if t.get("who") != p["id"]]
        lost = engine.lost(engine.plan(mine, rest, weights(), tries=150), mine)
        extra = {k: v for k, v in lost.items() if v > base.get(k, 0)}
        out.append({"person": p, "lost": extra, "worst": max(extra.values(), default=0)})
    return sorted(out, key=lambda x: -x["worst"])


# ---- Incidents ------------------------------------------------------------------------------------------------
@transaction.atomic
def open_incident(shift, user, notes, at_min, cause=None, read_by="keywords", safety=False, bay_down="",
                  bay_down_until=None, person_out=None, hands_on_min=0):
    if safety and bay_down:
        # Nobody restarts a bay after a safety stop until someone qualified clears it: plan it as down all shift.
        bay_down_until = None
    down = [{"bay": bay_down, "from": at_min, "to": bay_down_until or shift.length_min}] if bay_down else []
    out = [{"person": str(person_out.id), "from": at_min}] if person_out else []
    w = what_if(shift, at_min, down=down, out=out)
    esc = engine.escalate(safety, w["new_loss"], Site.get().escalation_days)
    inc = Incident.objects.create(
        shift=shift, at_min=at_min, opened_by=user, notes=notes, cause=cause, read_by=read_by, safety=safety,
        bay_down=bay_down, bay_down_until=bay_down_until, person_out=person_out, hands_on_min=hands_on_min,
        days_lost=w["new_loss"], level=esc["level"], why=esc["why"],
        status="waiting" if esc["level"] == "leadership" else "open")
    if person_out:
        Crew.objects.filter(shift=shift, person=person_out).update(left_at=at_min)
    draft = Plan.objects.create(shift=shift, number=_next_number(shift), assign=w["plan"]["assign"],
                                missed=w["plan"]["missed"], reason=f"After incident #{inc.id}", published=False,
                                made_by=user, incident=inc)
    log(user, f"Logged incident #{inc.id} ({esc['level']}): {inc.title}", shift, f"/incidents/{inc.id}/")
    return inc, draft, w


def apply_incident_plan(inc, user):
    draft = inc.plans.filter(published=False).order_by("-number").first()
    if not draft:
        return None
    draft.published = True
    draft.number = _next_number(inc.shift)
    draft.save()
    log(user, f"Applied the new plan after incident #{inc.id}", inc.shift, f"/shifts/{inc.shift_id}/")
    return draft


def decide(inc, user, decision):
    inc.decision, inc.decided_by, inc.decided_at = decision, user, timezone.now()
    inc.status = "open"
    inc.save()
    log(user, f"Decision on incident #{inc.id}: {decision[:120]}", inc.shift, f"/incidents/{inc.id}/")


def close_incident(inc, user, cause=None, hands_on_min=None):
    if cause is not None:
        inc.cause = cause
    if hands_on_min is not None:
        inc.hands_on_min = hands_on_min
    inc.status, inc.closed_at = "closed", timezone.now()
    inc.save()
    log(user, f"Closed incident #{inc.id}", inc.shift, f"/incidents/{inc.id}/")


# ---- Repeat problems -> SOPs -> engineering asks ---------------------------------------------------------------
def repeats(days=30):
    since = timezone.now() - timedelta(days=days)
    rows = []
    for c in Cause.objects.prefetch_related("sops", "asks"):
        inc = [i for i in c.incidents.select_related("shift").all() if i.shift.starts_at >= since]
        sop = c.live_sop()
        after = [i for i in inc if sop and i.shift.starts_at + timedelta(minutes=i.at_min) > sop.live_from]
        hours = sum(i.hands_on_min for i in inc) / 60
        lost = sum(i.total_days_lost for i in inc)
        ask = c.asks.exclude(status="declined").first()
        step = engine.next_step(len(inc), sop is not None, len(after))
        rows.append({"cause": c, "n": len(inc), "hours": hours, "days": lost, "sop": sop, "after": len(after),
                     "next": "asked engineering" if step == "engineering fix" and ask else step, "ask": ask,
                     "incidents": sorted(inc, key=lambda i: i.created_at, reverse=True)})
    return sorted(rows, key=lambda r: -(r["days"] * 24 + r["hours"]))


def write_sop(cause, user, first_sign, steps):
    old = cause.live_sop()
    if old:
        old.retired_at = timezone.now()
        old.save()
    s = Sop.objects.create(cause=cause, version=(old.version + 1) if old else 1, first_sign=first_sign, steps=steps,
                           written_by=user)
    log(user, f"SOP v{s.version} live: {cause.name}", link=f"/sops/{s.id}/")
    return s


def ask_engineering(cause, user, title, body):
    a = EngineeringAsk.objects.create(cause=cause, title=title, body=body, sent_by=user)
    log(user, f"Sent to engineering: {title}", link="/repeats/")
    return a


def ask_draft(row):
    c, sop = row["cause"], row["sop"]
    return (f"Problem: {c.name} ({c.where}).\n"
            f"Last 30 days: {row['n']} times, {row['hours']:.1f} hours of hands-on time, "
            f"{row['days']:g} customer project days lost.\n"
            f"The SOP (v{sop.version if sop else '-'}) went live {timezone.localtime(sop.live_from):%b %d} "
            f"and it still happened {row['after']} times after that, so a procedure alone is not enough.\n"
            f"What would fix it: {c.fix_idea}.\n"
            f"How we will know it worked: zero repeats in the 30 days after the change ships.")


# ---- Handoff ---------------------------------------------------------------------------------------------------
def handoff_draft(shift):
    tasks, people, jobs = inputs(shift)
    cur = shift.current_plan()
    pp = {p["id"]: p["name"] for p in people}
    lines = [(f"Handoff for {shift.label} ({timezone.localtime(shift.starts_at):%H:%M} to "
             f"{timezone.localtime(shift.ends_at):%H:%M}).")]
    done = [j for j in jobs if j.status == "done" and not j.is_break]
    lines.append(f"Done: {len(done)} of {len([j for j in jobs if not j.is_break])} jobs.")
    if cur and cur.missed:
        lost = engine.lost(cur.as_dict(), tasks)
        lines.append("Missed: " + ", ".join(f"{j.code} {j.name}" for j in jobs if j.code in cur.missed) + ".")
        for proj, d in sorted(lost.items(), key=lambda x: -x[1]):
            lines.append(f"  {proj} slips {d:g} day{'s' if d != 1 else ''}.")
    for i in shift.incidents.all().order_by("at_min"):
        lines.append(f"Incident #{i.id} at {i.when:%H:%M}: {i.title} ({i.get_level_display()}, "
                     f"{i.get_status_display().lower()}).")
        if i.decision:
            lines.append(f"  Decision: {i.decision}")
    if not shift.incidents.exists():
        lines.append("No incidents.")
    open_jobs = []
    for j in jobs:
        if j.status == "open" and not j.is_break and cur and j.code in cur.assign:
            open_jobs.append({"code": j.code, "name": j.name, "owner": pp.get(cur.assign[j.code]["person"], "?")})
    if open_jobs:
        lines.append("Still open (each needs one named owner on the next shift):")
        lines += [f"  {o['code']} {o['name']} (was {o['owner']})" for o in open_jobs]
    return "\n".join(lines), open_jobs


def write_handoff(shift, user, text):
    _, open_jobs = handoff_draft(shift)
    h, _ = Handoff.objects.update_or_create(shift=shift, defaults={"text": text, "open_jobs": open_jobs,
                                                                   "written_by": user, "written_at": timezone.now(),
                                                                   "accepted_by": None, "accepted_at": None})
    log(user, f"Handoff written for {shift.label}", shift, f"/shifts/{shift.id}/handoff/")
    return h


def accept_handoff(h, user, owners):
    """owners: {code: name}. Refused unless every open job has a name."""
    missing = [o["code"] for o in h.open_jobs if not (owners.get(o["code"]) or "").strip()]
    if missing:
        return missing
    for o in h.open_jobs:
        o["owner_next"] = owners[o["code"]].strip()
    h.accepted_by, h.accepted_at = user, timezone.now()
    h.save()
    log(user, f"Handoff for {h.shift.label} accepted", h.shift, f"/shifts/{h.shift_id}/handoff/")
    return []


# ---- Start finder ---------------------------------------------------------------------------------------------
def run_steps(run: RunType):
    return [{"name": x["name"], "skill": x["skill"], "bays": skill_bays(x["skill"]), "after": x["after"],
             "late": x["late"], "dur": x["dur"]} for x in run.steps]


def horizon(first: Shift, hours=48):
    """Back-to-back shifts from `first` covering the next `hours`."""
    shifts = list(Shift.objects.filter(starts_at__gte=first.starts_at,
                                       starts_at__lt=first.starts_at + timedelta(hours=hours)).order_by("starts_at"))
    out = []
    for s in shifts:
        tasks, people, _ = inputs(s)
        cur = s.current_plan()
        out.append({"shift": s, "off": int((s.starts_at - first.starts_at).total_seconds() // 60), "len": s.length_min,
                    "now": s.minute_now() if s.status == "live" else (s.length_min if s.status == "closed" else 0),
                    "tasks": tasks, "people": people, "plan": cur.as_dict() if cur else {"assign": {}, "missed": []}})
    return out


def scan_starts(run: RunType, first: Shift, step=30, hours=24):
    span = run.total_hours + hours + 13
    hz, steps = horizon(first, span), run_steps(run)
    out = []
    begin = -(-hz[0]["now"] // step) * step  # next half hour from now; nothing starts in the past
    proj = run.project.code if run.project else None
    for t in range(begin, begin + hours * 60, step):
        res = engine.try_start(steps, hz, t, weights(), proj, run.days_lost, tries=40)
        out.append({"t": t, "when": timezone.localtime(first.starts_at + timedelta(minutes=t)), **res})
    return hz, steps, out


@transaction.atomic
def book_run(run: RunType, first: Shift, t, user):
    hz, steps = horizon(first, run.total_hours + 37), run_steps(run)
    proj = run.project.code if run.project else None
    res = engine.try_start(steps, hz, t, weights(), proj, run.days_lost, tries=80)
    if res["kind"] == "blocked":
        return res, []
    made = []
    for pl in res["place"]:
        h, s = hz[pl["shift"]], steps[pl["step"]]
        shift = h["shift"]
        n = Job.objects.filter(shift=shift, code__startswith="RUN").count() + 1
        j = Job.objects.create(shift=shift, code=f"RUN{n}", project=run.project, name=f"{run.name}: {s['name']}",
                               skill=s["skill"], bays=s["bays"], earliest=pl["start"],
                               latest=pl["start"] if pl["step"] == 0 else min(pl["start"] + s["late"],
                                                                                shift.length_min - s["dur"]),
                               minutes=s["dur"], days_lost=run.days_lost)
        tasks, people, _jobs = inputs(shift)
        cur = shift.current_plan()
        prev = cur.as_dict() if cur else None
        now = shift.minute_now() if shift.status == "live" else 0
        p = engine.plan(tasks, people, weights(), now=now, prev=prev, locks={j.code: pl["person"]}, tries=120)
        if j.code not in p["assign"]:  # fall back to the exact place the finder found
            p["assign"][j.code] = {"person": pl["person"], "bay": pl["bay"], "start": pl["start"],
                                   "end": pl["start"] + s["dur"]}
            p["missed"] = [m for m in p["missed"] if m != j.code]
        publish(shift, p, f"Booked {run.name}, step {pl['step'] + 1}: {s['name']}", user)
        Shift.objects.filter(pk=shift.pk).update(edited=True)
        made.append(j)
    log(user, f"Booked {run.name} starting {timezone.localtime(first.starts_at + timedelta(minutes=t)):%a %H:%M}")
    return res, made


# ---- Shifts from the weekly pattern ------------------------------------------------------------------------------
def _code_prefix(project):
    if not project:
        return "JOB"
    letters = "".join(ch for ch in project.code.upper() if ch.isalnum())
    return letters[:3] or "JOB"


def next_job_code(shift, project):
    prefix = _code_prefix(project)
    n = 1
    while Job.objects.filter(shift=shift, code=f"{prefix}{n}").exists():
        n += 1
    return f"{prefix}{n}"


def add_break(shift, crew):
    site = Site.get()
    if not site.break_minutes:
        return
    f, t = crew.from_min, crew.to_min
    if t - f < 6 * 60:  # no planned break on short stints
        return
    Job.objects.update_or_create(
        shift=shift, code=f"BRK-{crew.person_id}",
        defaults={"name": "Break", "bays": break_bays(), "earliest": f + int((t - f) * .33),
                  "latest": f + int((t - f) * .62), "minutes": site.break_minutes, "days_lost": .4,
                  "person_only": crew.person})


def make_shift(st: ShiftType, start, with_plan=True):
    wd = timezone.localtime(start).weekday()
    s = Shift.objects.create(shift_type=st, name=st.name, starts_at=start, length_min=st.length_min)
    for cp in st.crew_patterns.filter(person__active=True).select_related("person"):
        if wd not in cp.days:
            continue
        to = min(cp.to_min if cp.to_min is not None else st.length_min, st.length_min)
        c = Crew.objects.create(shift=s, person=cp.person, from_min=min(cp.from_min, to), to_min=to)
        if cp.is_lead and not s.lead_id:
            s.lead = cp.person
        add_break(s, c)
    if not s.lead_id:
        first = s.crew.select_related("person").first()
        s.lead = first.person if first else None
    s.save()
    for jt in st.job_templates.filter(active=True).select_related("project"):
        if wd not in jt.days or (jt.project and not jt.project.active):
            continue
        Job.objects.create(shift=s, code=next_job_code(s, jt.project), project=jt.project, name=jt.name,
                           skill=jt.skill, bays=jt.bays or skill_bays(jt.skill), earliest=jt.earliest,
                           latest=jt.latest, minutes=jt.minutes, days_lost=jt.days_lost)
    if with_plan:
        build_first_plan(s, reason="Start-of-shift plan")
    return s


def shift_starts(st: ShiftType, day):
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime.combine(day, st.start), tz)


def ensure_shifts(days_ahead=2):
    """Create any missing shifts from the weekly pattern, from the one running now until `days_ahead` days out."""
    today = timezone.localdate()
    made = []
    for st in ShiftType.objects.filter(active=True):
        for d in range(-1, days_ahead + 1):
            day = today + timedelta(days=d)
            if day.weekday() not in st.days:
                continue
            start = shift_starts(st, day)
            if start + timedelta(minutes=st.length_min) <= timezone.now():
                continue
            if not Shift.objects.filter(shift_type=st, starts_at=start).exists():
                made.append(make_shift(st, start))
    return made


def rebuild_upcoming():
    """After the weekly pattern changes: rebuild shifts that have not started and were not changed by hand."""
    now = timezone.now()
    gone = list(Shift.objects.filter(starts_at__gt=now, edited=False, incidents__isnull=True))
    # A running shift is rebuilt only while nobody has touched it: no hand edits, incidents or finished work.
    gone += [x for x in Shift.objects.filter(starts_at__lte=now, starts_at__gt=now - timedelta(days=1), edited=False,
                                             incidents__isnull=True).exclude(jobs__status="done").distinct()
             if x.status == "live"]
    n = len(gone)
    Shift.objects.filter(pk__in=[x.pk for x in gone]).delete()
    ensure_shifts()
    return n


def close_out():
    """When a shift ends, work the plan could not fit and nobody did is recorded as missed."""
    now = timezone.now()
    for s in Shift.objects.filter(starts_at__lte=now - timedelta(minutes=1), starts_at__gte=now - timedelta(days=3)):
        if s.status != "closed":
            continue
        cur = s.current_plan()
        if cur:
            Job.objects.filter(shift=s, code__in=cur.missed, status="open").update(status="missed")


def current_shift():
    now = timezone.now()
    live = [s for s in Shift.objects.filter(starts_at__lte=now, starts_at__gte=now - timedelta(days=2))
            if s.status == "live"]
    if live:
        return max(live, key=lambda s: s.crew.count())
    return (Shift.objects.filter(starts_at__gt=now).order_by("starts_at").first()
            or Shift.objects.order_by("-starts_at").first())


# ---- Changing one shift by hand ----------------------------------------------------------------------------------
def replan(shift, user, reason):
    """Re-plan after a hand change. A live shift keeps the work already started."""
    tasks, people, jobs = inputs(shift)
    cur = shift.current_plan()
    if shift.status == "live" and cur:
        prev = cur.as_dict()
        p = engine.plan(tasks, people, weights(), now=shift.minute_now(), prev=prev, locks=locks_for(jobs, prev))
    else:
        p = engine.plan(tasks, people, weights())
    Shift.objects.filter(pk=shift.pk).update(edited=True)
    return publish(shift, p, reason, user)


def setup_status():
    steps = [
        ("Skills", Skill.objects.exists(), "/setup/skills/", "The kinds of work that need a trained person."),
        ("Bays", Bay.objects.exists(), "/setup/bays/", "Workcells, instruments and benches, with the work each can do."),
        ("People", Person.objects.exists(), "/setup/people/", "Everyone who works shifts, with their skills."),
        ("Projects", Project.objects.exists(), "/setup/projects/", "Customer and internal programs, with priority."),
        ("Shift pattern", CrewPattern.objects.exists(), "/setup/shifts/",
         "Shift times and who normally works each one."),
        ("Recurring work", JobTemplate.objects.exists(), "/setup/jobs/",
         "Jobs that repeat on a shift, e.g. feeds, reads, calibrations."),
        ("Team accounts", User.objects.count() > 1, "/setup/team/", "Logins for your leads, techs and leadership."),
    ]
    return [{"name": n, "done": d, "url": u, "help": h} for n, d, u, h in steps]
