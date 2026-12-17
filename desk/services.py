"""Everything that changes data goes through here, so every change is checked and logged the same way."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import engine, sample
from .models import Bay, Cause, Crew, EngineeringAsk, Event, Handoff, Incident, Job, Person, Plan, Project, Shift, Sop

BREAK_BAYS = ["K1", "K2"]  # two break slots: at most two people on break at once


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
    p = engine.plan(tasks, people, weights())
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
    esc = engine.escalate(safety, w["new_loss"], settings.ESCALATION_DAY_LIMIT)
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
RUNS = {
    "edit": {"project": "Juniper", "name": "Gene-editing run, 24 hours", "loss": 4, "steps": [
        ("Plate the cells", "culture", 0, 0, 60), ("Transfect", "culture", 4, 30, 60),
        ("Change media", "culture", 10, 45, 45), ("Image and count", "assay", 24, 60, 40)]},
    "expr": {"project": "Cobalt", "name": "Protein expression, 18 hours", "loss": 3, "steps": [
        ("Start the culture", "liquid", 0, 0, 30), ("Add inducer", "liquid", 3, 20, 30),
        ("Harvest and spin", "liquid", 15, 45, 50), ("Yield readout", "assay", 18, 90, 40)]},
    "bind": {"project": "Heron", "name": "Antibody binding, 6 hours", "loss": 2, "steps": [
        ("Load plates", "liquid", 0, 0, 45), ("Wash and add detector", "liquid", 2, 15, 30),
        ("Read plates", "assay", 3, 15, 30), ("Repeat read", "assay", 6, 30, 30)]},
}


def run_steps(key):
    r = RUNS[key]
    return [{"name": n, "skill": s, "bays": sample.SKILL_BAYS[s], "after": a * 60, "late": late, "dur": d}
            for n, s, a, late, d in r["steps"]]


def horizon(first: Shift, n=5):
    shifts = list(Shift.objects.filter(starts_at__gte=first.starts_at).order_by("starts_at")[:n])
    out = []
    for s in shifts:
        tasks, people, _ = inputs(s)
        cur = s.current_plan()
        out.append({"shift": s, "off": int((s.starts_at - first.starts_at).total_seconds() // 60), "len": s.length_min,
                    "now": s.minute_now() if s.status == "live" else (s.length_min if s.status == "closed" else 0),
                    "tasks": tasks, "people": people, "plan": cur.as_dict() if cur else {"assign": {}, "missed": []}})
    return out


def scan_starts(key, first: Shift, step=30, hours=24):
    hz, steps, r = horizon(first), run_steps(key), RUNS[key]
    out = []
    begin = -(-hz[0]["now"] // step) * step  # next half hour from now; nothing starts in the past
    for t in range(begin, begin + hours * 60, step):
        res = engine.try_start(steps, hz, t, weights(), r["project"], r["loss"], tries=40)
        out.append({"t": t, "when": timezone.localtime(first.starts_at + timedelta(minutes=t)), **res})
    return hz, steps, out


@transaction.atomic
def book_run(key, first: Shift, t, user):
    hz, steps, r = horizon(first), run_steps(key), RUNS[key]
    res = engine.try_start(steps, hz, t, weights(), r["project"], r["loss"], tries=80)
    if res["kind"] == "blocked":
        return res, []
    proj = Project.objects.get(code=r["project"])
    made = []
    for pl in res["place"]:
        h, s = hz[pl["shift"]], steps[pl["step"]]
        shift = h["shift"]
        n = Job.objects.filter(shift=shift, code__startswith="RUN").count() + 1
        j = Job.objects.create(shift=shift, code=f"RUN{n}", project=proj, name=f"{r['name']}: {s['name']}",
                               skill=s["skill"], bays=s["bays"], earliest=pl["start"],
                               latest=pl["start"] if pl["step"] == 0 else min(pl["start"] + s["late"],
                                                                                shift.length_min - s["dur"]),
                               minutes=s["dur"], days_lost=r["loss"])
        tasks, people, _jobs = inputs(shift)
        cur = shift.current_plan()
        prev = cur.as_dict() if cur else None
        now = shift.minute_now() if shift.status == "live" else 0
        p = engine.plan(tasks, people, weights(), now=now, prev=prev, locks={j.code: pl["person"]}, tries=120)
        if j.code not in p["assign"]:  # fall back to the exact place the finder found
            p["assign"][j.code] = {"person": pl["person"], "bay": pl["bay"], "start": pl["start"],
                                   "end": pl["start"] + s["dur"]}
            p["missed"] = [m for m in p["missed"] if m != j.code]
        publish(shift, p, f"Booked {r['name']}, step {pl['step'] + 1}: {s['name']}", user)
        made.append(j)
    log(user, f"Booked {r['name']} starting {timezone.localtime(first.starts_at + timedelta(minutes=t)):%a %H:%M}")
    return res, made


# ---- Keeping the roster filled and the demo moving ---------------------------------------------------------------
def shift_starts(day):
    tz = timezone.get_current_timezone()
    return [timezone.make_aware(datetime.combine(day, time(7)), tz),
            timezone.make_aware(datetime.combine(day, time(19)), tz)]


def make_shift(start, with_plan=True):
    local = timezone.localtime(start)
    crew, jobs = sample.roster(local)
    s = Shift.objects.create(starts_at=start, kind="night" if local.hour >= 12 else "day")
    people = {p.name: p for p in Person.objects.all()}
    projects = {p.code: p for p in Project.objects.all()}
    members = []
    for key, f, t in crew:
        person = people[sample.PEOPLE[key][0]]
        Crew.objects.create(shift=s, person=person, from_min=f, to_min=t)
        members.append((person, f, t))
    s.lead = members[0][0]
    s.save()
    counts: dict = {}
    for proj, name, skill, bays, est, lst, dur, loss in jobs:
        letter = proj[0]
        counts[letter] = counts.get(letter, 0) + 1
        Job.objects.create(shift=s, code=f"{letter}{counts[letter]}", project=projects[proj], name=name, skill=skill,
                           bays=bays, earliest=est, latest=lst, minutes=dur, days_lost=loss)
    for person, f, t in members:
        Job.objects.create(shift=s, code=f"BRK-{person.id}", name="Break", bays=BREAK_BAYS,
                           earliest=f + int((t - f) * .33), latest=f + int((t - f) * .62), minutes=30, days_lost=.4,
                           person_only=person)
    if with_plan:
        build_first_plan(s)
    return s


def ensure_shifts(days_ahead=2):
    """Create any missing shifts from the roster, from the one running now until `days_ahead` days out."""
    today = timezone.localdate()
    made = []
    for d in range(-1, days_ahead + 1):
        for st in shift_starts(today + timedelta(days=d)):
            if st + timedelta(hours=12) <= timezone.now():
                continue
            if not Shift.objects.filter(starts_at=st).exists():
                made.append(make_shift(st))
    return made


def demo_progress():
    """Demo only: the run system reports a job done once its planned end has passed."""
    now = timezone.now()
    for s in Shift.objects.filter(starts_at__lte=now, starts_at__gte=now - timedelta(days=3)):
        cur = s.current_plan()
        if not cur:
            continue
        m = s.minute_now()
        ids = [code for code, a in cur.assign.items() if a["end"] <= m]
        Job.objects.filter(shift=s, code__in=ids, status="open").update(status="done", done_at=now)
        if s.status == "closed":
            Job.objects.filter(shift=s, code__in=cur.missed, status="open").update(status="missed")


def current_shift():
    now = timezone.now()
    return (Shift.objects.filter(starts_at__lte=now).order_by("-starts_at").first()
            or Shift.objects.order_by("starts_at").first())


def ensure_people_and_lab():
    for code, what, kind, prio, lead in sample.PROJECTS:
        Project.objects.get_or_create(code=code, defaults={"what": what, "customer_kind": kind, "priority": prio,
                                                           "lead": lead})
    for code, name, skills in sample.BAYS:
        Bay.objects.get_or_create(code=code, defaults={"name": name, "skills": skills})
    for name, skills, home in sample.PEOPLE.values():
        Person.objects.get_or_create(name=name, defaults={"skills": skills, "home_projects": home})
    for code, name, where, sign, fix, kw in sample.CAUSES:
        Cause.objects.get_or_create(code=code, defaults={"name": name, "where": where, "sign": sign, "fix_idea": fix,
                                                         "keywords": kw})
