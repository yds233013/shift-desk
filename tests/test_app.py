from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from desk import engine, notes, services
from desk.models import (
    Bay,
    Cause,
    Crew,
    CrewPattern,
    EngineeringAsk,
    Handoff,
    Incident,
    Job,
    JobTemplate,
    Person,
    Profile,
    RunType,
    Shift,
    ShiftType,
    Site,
    Skill,
    Sop,
)

from .testlab import PASSWORD

USERS = ["owner", "ops_lead", "tech", "project_lead", "leadership"]


def make_incident(c, **kw):
    data = {"step": "save", "notes": "something happened", "at": "0", "hands_on": "10", "read_by": "person"}
    data.update(kw)
    c.post("/incidents/new/", data)
    return Incident.objects.order_by("-id").first()


def pages(shift):
    lid = Cause.objects.get(code="plate-lid-sticks-to-gripper")
    first = {k: m.objects.first().pk for k, m in [("people", Person), ("skills", Skill), ("bays", Bay),
                                                  ("problems", Cause)]}
    return ["/", "/shifts/", f"/shifts/{shift.id}/", f"/shifts/{shift.id}/brief/", f"/shifts/{shift.id}/handoff/",
            f"/shifts/{shift.id}/key-people/", "/incidents/", "/leadership/", "/repeats/", "/sops/", "/projects/",
            "/runs/", f"/runs/?run={RunType.objects.first().pk}&t=60", "/activity/", f"/plans/{shift.current_plan().id}/",
            "/setup/", "/setup/people/", "/setup/skills/", "/setup/bays/", "/setup/projects/", "/setup/problems/",
            "/setup/shifts/", "/setup/jobs/", "/setup/runs/", "/setup/team/", "/account/",
            f"/sops/{Sop.objects.create(cause=lid, first_sign='x', steps=['a', 'b']).id}/"] + [
            f"/setup/{k}/{pk}/" for k, pk in first.items()]


# ---- First run --------------------------------------------------------------------------------------------------
@pytest.mark.django_db
def test_first_run_creates_the_lab_and_owner(client, monkeypatch):
    monkeypatch.delenv("SETUP_TOKEN", raising=False)
    assert client.get("/").url == "/welcome/"
    r = client.post("/welcome/", {"lab": "Foundry SF", "timezone": "America/Los_Angeles", "full_name": "Sam Lee",
                                  "username": "sam", "password": "a-long-password"})
    assert r.status_code == 302 and r.url == "/setup/"
    u = User.objects.get(username="sam")
    assert u.is_superuser and u.profile.role == "ops" and Site.get().name == "Foundry SF"
    assert client.get("/").status_code == 200  # empty lab shows the setup checklist
    assert b"Set up your lab" in client.get("/").content
    client.logout()
    assert client.get("/welcome/").url == "/"  # only once


@pytest.mark.django_db
def test_first_run_needs_the_setup_code_when_set(client, monkeypatch):
    monkeypatch.setenv("SETUP_TOKEN", "secret-code")
    data = {"lab": "L", "timezone": "UTC", "full_name": "A B", "username": "a", "password": "a-long-password"}
    client.post("/welcome/", {**data, "token": "wrong"})
    assert not User.objects.exists()
    client.post("/welcome/", {**data, "token": "secret-code"})
    assert User.objects.filter(username="a").exists()


@pytest.mark.django_db
def test_setting_up_a_lab_through_the_pages_builds_planned_shifts(client, monkeypatch):
    monkeypatch.delenv("SETUP_TOKEN", raising=False)
    client.post("/welcome/", {"lab": "L", "timezone": "America/Los_Angeles", "full_name": "Sam Lee", "username": "sam",
                              "password": "a-long-password"})
    client.post("/setup/skills/new/", {"name": "Liquid handling"})
    sk = Skill.objects.get().code
    client.post("/setup/bays/new/", {"code": "B1", "name": "Handler", "skills": [sk], "active": "on"})
    client.post("/setup/people/", {"bulk": "Ana\nBen"})
    for p in Person.objects.all():
        client.post(f"/setup/people/{p.pk}/", {"name": p.name, "skills": [sk], "active": "on"})
    client.post("/setup/projects/new/", {"code": "Acme", "priority": "high", "active": "on"})
    client.post("/setup/shifts/new/", {"name": "Day", "start": "07:00", "hours": "12", "days": list(range(7)),
                                       "active": "on"})
    client.post("/setup/shifts/new/", {"name": "Night", "start": "19:00", "hours": "12", "days": list(range(7)),
                                       "active": "on"})
    for st in ShiftType.objects.all():
        for p in Person.objects.all():
            r = client.post(f"/setup/shifts/{st.pk}/crew/new/", {"person": p.pk, "days": list(range(7))})
            assert r.status_code == 302
        r = client.post("/setup/jobs/new/", {"shift_type": st.pk, "project": "",
                                             "name": "Feed", "skill": sk, "earliest_at": st.clock(60),
                                             "latest_at": st.clock(120), "minutes": "30", "days_lost": "2",
                                             "days": list(range(7)), "active": "on"})
        assert r.status_code == 302, r.content
    assert CrewPattern.objects.count() == 4 and JobTemplate.objects.count() == 2
    shifts = Shift.objects.all()
    assert shifts.count() >= 4
    for s in shifts:
        assert s.crew.count() == 2 and s.jobs.filter(person_only__isnull=True).count() == 1
        tasks, people, _ = services.inputs(s)
        assert engine.check(s.current_plan().as_dict(), tasks, people) == []
        if s.status == "upcoming":
            assert s.current_plan().missed == []
    assert all(x["done"] for x in services.setup_status()[:6])


def test_crew_pattern_times_must_fit_the_shift(as_role):
    c = as_role("ops_lead")
    st = ShiftType.objects.get(name="Day")
    p = Person.objects.create(name="New", skills=[])
    c.post(f"/setup/shifts/{st.pk}/crew/new/", {"person": p.pk, "days": [0], "arrives": "05:00", "leaves": "06:00"})
    assert not CrewPattern.objects.filter(person=p).exists()
    c.post(f"/setup/shifts/{st.pk}/crew/new/", {"person": p.pk, "days": [0], "arrives": "09:00", "leaves": "17:00"})
    cp = CrewPattern.objects.get(person=p)
    assert (cp.from_min, cp.to_min) == (120, 600)


def test_team_member_gets_one_time_password_and_must_change_it(as_role, client):
    c = as_role("ops_lead")
    c.post("/setup/team/new/", {"username": "newtech", "full_name": "New Tech", "role": "tech"})
    r = c.get("/setup/team/")
    pw = r.context["new"]["password"]
    assert b"One-time password" in r.content
    client.logout()
    assert client.login(username="newtech", password=pw)
    assert client.get("/").url == "/account/"
    client.post("/account/", {"old_password": pw, "new_password1": "brand-new-pass-77", "new_password2": "brand-new-pass-77"})
    assert client.get("/").status_code == 200
    assert not Profile.objects.get(user__username="newtech").must_change_password


def test_only_managers_change_setup(as_role):
    for u in ("tech", "project_lead"):
        c = as_role(u)
        assert c.get("/setup/skills/new/").status_code == 403
        assert c.post("/setup/team/new/", {"username": "x", "role": "ops"}).status_code == 403
        assert c.get("/setup/").status_code == 200  # can look
    assert as_role("leadership").get("/setup/skills/new/").status_code == 200


def test_skill_in_use_cannot_be_deleted(as_role):
    c = as_role("ops_lead")
    sk = Skill.objects.first()
    c.post(f"/setup/skills/{sk.pk}/", {"action": "delete"})
    assert Skill.objects.filter(pk=sk.pk).exists()


def test_pattern_change_rebuilds_upcoming_shifts_but_not_hand_edited_ones(as_role):
    c = as_role("ops_lead")
    upcoming = [s for s in Shift.objects.all() if s.status == "upcoming"]
    edited, other = upcoming[0], upcoming[1]
    c.post(f"/shifts/{edited.id}/edit/", {"action": "add_job", "name": "Extra", "skill": "assay",
                                          "earliest_at": edited.at(60).strftime("%H:%M"),
                                          "latest_at": edited.at(120).strftime("%H:%M"), "minutes": "30",
                                          "days_lost": "1"})
    assert edited.jobs.filter(name="Extra").exists()
    st = other.shift_type
    jt = JobTemplate.objects.filter(shift_type=st).first()
    c.post(f"/setup/jobs/{jt.pk}/", {"action": "delete"})
    assert Shift.objects.filter(pk=edited.pk).exists()
    assert not Shift.objects.filter(pk=other.pk).exists()
    again = Shift.objects.get(shift_type=st, starts_at=other.starts_at)
    assert not again.jobs.filter(name=jt.name).exists()


# ---- Running shifts -----------------------------------------------------------------------------------------
def test_login_required(client, lab):
    assert client.get("/").url.startswith("/login/")
    assert client.get("/health/").status_code == 200


@pytest.mark.parametrize("user", USERS)
def test_every_page_loads_for_every_role(as_role, user):
    c = as_role(user)
    shift = services.current_shift()
    make_incident(as_role("ops_lead"), notes="B3 lid stuck")
    c = as_role(user)
    for url in pages(shift) + [f"/incidents/{Incident.objects.first().id}/"]:
        if "/setup/" in url and url.count("/") > 3 and user in ("tech", "project_lead"):
            continue
        r = c.get(url)
        assert r.status_code == 200, url
        assert b"made up" not in r.content and b"Sample" not in r.content


def test_plans_are_valid(lab):
    for s in Shift.objects.filter(crew__isnull=False).distinct():
        tasks, people, _ = services.inputs(s)
        assert engine.check(s.current_plan().as_dict(), tasks, people) == []
        if s.status == "upcoming":
            assert s.current_plan().missed == []
        for a in s.current_plan().assign.values():
            assert s.status != "live" or a["start"] >= 0


def test_nothing_is_marked_done_by_itself(lab):
    assert not Job.objects.filter(status="done").exists()


def test_incident_with_big_loss_waits_for_leadership(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    r = c.post("/incidents/new/", {"step": "read", "notes": "B4 incubator door won't seal, CO2 dropping"})
    assert b"Incubator door fails to seal" in r.content
    inc = make_incident(c, notes="B4 and B3 down", bay="B3", cause="incubator-door-fails-to-seal")
    assert inc.shift == shift
    draft = inc.plans.get(published=False)
    tasks, people, _ = services.inputs(shift)
    assert engine.check(draft.as_dict(), tasks, people, down=[{"bay": "B3", "from": 0, "to": shift.length_min}]) == []
    if inc.level == "leadership":
        c.post(f"/incidents/{inc.id}/action/", {"action": "apply"})
        assert not inc.plans.filter(published=True).exists()
        assert as_role("ops_lead").post(f"/incidents/{inc.id}/action/",
                                         {"action": "decide", "decision": "x"}).status_code == 403
        as_role("leadership").post(f"/incidents/{inc.id}/action/", {"action": "decide", "decision": "Go ahead"})
        inc.refresh_from_db()
        assert inc.status == "open" and inc.decision == "Go ahead"
        c = as_role("ops_lead")
    c.post(f"/incidents/{inc.id}/action/", {"action": "apply"})
    assert shift.current_plan().incident == inc


def test_safety_goes_to_leadership(as_role):
    inc = make_incident(as_role("tech"), notes="plate dropped, glass on the deck", at="30", bay="B3", safety="on")
    assert inc.level == "leadership" and inc.status == "waiting" and inc.bay_down_until is None


def test_new_problem_type_from_the_incident_form(as_role):
    inc = make_incident(as_role("tech"), notes="tip rack empty again", new_cause="Tip rack runs out")
    assert inc.cause.name == "Tip rack runs out" and Cause.objects.filter(name="Tip rack runs out").count() == 1


def test_person_leaving_is_planned_around(as_role):
    shift = services.current_shift()
    crew = shift.crew.first()
    inc = make_incident(as_role("ops_lead"), notes="going home sick", at="60", person=crew.person_id)
    crew.refresh_from_db()
    assert crew.left_at == 60
    draft = inc.plans.get(published=False)
    assert all(a["end"] <= 60 for a in draft.assign.values() if a["person"] == str(crew.person_id))


def test_what_if_then_publish(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    n = shift.plans.count()
    r = c.post(f"/shifts/{shift.id}/", {"at": "120", "bay": "B7", "person": ""})
    assert b"What if" in r.content and shift.plans.count() == n
    c.post(f"/shifts/{shift.id}/publish/", {"reason": "Reader down"})
    assert shift.plans.count() == n + 1 and shift.current_plan().reason == "Reader down"


def test_hand_edits_on_an_upcoming_shift(as_role):
    c = as_role("ops_lead")
    s = next(x for x in Shift.objects.all() if x.status == "upcoming")
    spare = Person.objects.exclude(crew__shift=s).first()
    c.post(f"/shifts/{s.id}/edit/", {"action": "add_crew", "person": spare.pk})
    assert s.crew.filter(person=spare).exists() and s.jobs.filter(person_only=spare).exists()
    c.post(f"/shifts/{s.id}/edit/", {"action": "add_job", "name": "Extra read", "skill": "assay",
                                     "earliest_at": s.at(120).strftime("%H:%M"), "latest_at": s.at(240).strftime("%H:%M"),
                                     "minutes": "30", "days_lost": "1"})
    j = s.jobs.get(name="Extra read")
    p = s.current_plan()
    assert j.code in p.assign and 120 <= p.assign[j.code]["start"] <= 240
    tasks, people, _ = services.inputs(s)
    assert engine.check(p.as_dict(), tasks, people) == []
    c.post(f"/shifts/{s.id}/edit/", {"action": "remove_crew", "crew": Crew.objects.get(shift=s, person=spare).pk})
    s.refresh_from_db()
    assert not s.crew.filter(person=spare).exists() and s.edited
    c.post(f"/shifts/{s.id}/edit/", {"action": "add_job", "name": "Bad", "skill": "assay", "earliest_at": "03:00",
                                     "latest_at": "01:00", "minutes": "30", "days_lost": "1"})
    assert not s.jobs.filter(name="Bad").exists()


def test_roles_are_enforced(as_role):
    shift = services.current_shift()
    c = as_role("project_lead")
    assert c.post(f"/shifts/{shift.id}/", {"at": "0"}).status_code == 403
    assert c.post(f"/shifts/{shift.id}/edit/", {"action": "add_job"}).status_code == 403
    assert c.get("/incidents/new/").status_code == 403
    assert c.post("/projects/", {"code": "Alpha", "priority": "low"}).status_code == 403
    assert as_role("tech").get("/repeats/plate-lid-sticks-to-gripper/sop/").status_code == 403


def test_handoff_needs_an_owner_for_every_open_job(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    c.post(f"/shifts/{shift.id}/handoff/", {"action": "write", "text": "All quiet."})
    h = Handoff.objects.get(shift=shift)
    assert h.open_jobs
    c.post(f"/shifts/{shift.id}/handoff/", {"action": "accept"})
    h.refresh_from_db()
    assert h.accepted_at is None
    c.post(f"/shifts/{shift.id}/handoff/", {"action": "accept", **{f"owner-{o['code']}": "Avery" for o in h.open_jobs}})
    h.refresh_from_db()
    assert h.accepted_at is not None


def test_repeat_rule_sop_and_engineering(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    code = "plate-lid-sticks-to-gripper"
    for _ in range(2):
        make_incident(c, notes="lid stuck", cause=code)
    assert {r["cause"].code: r["next"] for r in services.repeats()}[code] == "write SOP"
    c.post(f"/repeats/{code}/sop/", {"first_sign": "Plate tilts", "steps": "Pause the arm\nWipe the pads"})
    assert Sop.objects.get(cause__code=code).version == 1
    Sop.objects.filter(cause__code=code).update(live_from=timezone.now() - timedelta(days=1))
    Incident.objects.filter(cause__code=code).update(at_min=0)
    for _ in range(2):
        make_incident(c, notes="lid stuck again", cause=code, at=str(shift.minute_now()))
    assert {r["cause"].code: r["next"] for r in services.repeats()}[code] == "engineering fix"
    c.post(f"/repeats/{code}/ask/", {"title": "Fix lid", "body": "numbers"})
    assert EngineeringAsk.objects.count() == 1
    assert {r["cause"].code: r["next"] for r in services.repeats()}[code] == "asked engineering"


def test_priority_change(as_role):
    as_role("leadership").post("/projects/", {"code": "Delta", "priority": "high"})
    assert services.weights()["Delta"] == 3


def test_book_a_run(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    run = RunType.objects.get()
    _, _, scan = services.scan_starts(run, shift)
    ok = next(x for x in scan if x["kind"] != "blocked")
    c.post("/runs/book/", {"run": run.pk, "t": ok["t"]})
    runs = Job.objects.filter(code__startswith="RUN")
    assert runs.count() == 2
    for s in Shift.objects.filter(jobs__in=runs).distinct():
        tasks, people, _ = services.inputs(s)
        p = s.current_plan().as_dict()
        assert engine.check(p, tasks, people) == []
        assert all(j.code in p["assign"] for j in runs.filter(shift=s))


def test_key_people_check(lab):
    shift = services.current_shift()
    assert len(services.key_people(shift)) == shift.crew.count()


def test_note_reader_without_ai(lab):
    crew = [(1, "Avery Stone"), (2, "Blake")]
    g = notes.read("Avery feels sick and is going home", Cause.objects.all(), Bay.objects.all(), crew)
    assert g["person"] == "1" and g["read_by"] == "keywords"
    g = notes.read("B3 dropped a plate, lid stuck to the gripper, glass on the deck", Cause.objects.all(),
                   Bay.objects.all(), crew)
    assert g["cause"] == "plate-lid-sticks-to-gripper" and g["bay"] == "B3" and g["safety"] and g["person"] == ""


def test_start_finder_never_offers_the_past(lab):
    shift = services.current_shift()
    _, _, scan = services.scan_starts(RunType.objects.get(), shift)
    assert all(x["when"] >= timezone.localtime() - timedelta(minutes=1) for x in scan)
    assert len(scan) == 48


def test_closed_shift_records_missed_work_only_from_the_plan(lab):
    s = Shift.objects.order_by("starts_at").first()
    Shift.objects.filter(pk=s.pk).update(starts_at=timezone.now() - timedelta(hours=13))
    p = s.current_plan()
    code = s.jobs.filter(person_only__isnull=True).first().code
    p.missed = [code]
    p.save()
    services.close_out()
    assert Job.objects.get(shift=s, code=code).status == "missed"
    assert not Job.objects.filter(shift=s, status="done").exists()


def test_password_from_testlab_is_test_only():
    assert PASSWORD == "test-pass-123"
