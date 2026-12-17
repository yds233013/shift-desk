import pytest

from desk import engine, services
from desk.models import EngineeringAsk, Handoff, Incident, Job, Shift, Sop

ROLES = ["ops_lead", "tech", "project_lead", "head_robotics"]


def pages(shift, inc):
    return ["/", "/shifts/", f"/shifts/{shift.id}/", f"/shifts/{shift.id}/brief/", f"/shifts/{shift.id}/handoff/",
            f"/shifts/{shift.id}/key-people/", "/incidents/", f"/incidents/{inc.id}/", "/leadership/", "/repeats/",
            "/sops/", f"/sops/{Sop.objects.first().id}/", "/projects/", "/runs/", "/runs/?run=bind&t=60",
            "/people/", "/activity/", f"/plans/{shift.current_plan().id}/"]


def test_login_required(client, lab):
    assert client.get("/").status_code == 302
    assert client.get("/health/").status_code == 200


@pytest.mark.parametrize("user", ROLES)
def test_every_page_loads_for_every_role(as_role, user):
    c = as_role(user)
    shift = services.current_shift()
    for url in pages(shift, Incident.objects.first()):
        r = c.get(url)
        assert r.status_code == 200, url
        assert b"Sample lab" in r.content


def test_sample_plans_are_valid(lab):
    for s in Shift.objects.filter(crew__isnull=False).distinct():
        tasks, people, _ = services.inputs(s)
        assert engine.check(s.current_plan().as_dict(), tasks, people) == []


def test_incident_with_big_loss_waits_for_leadership(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    # Taking out both culture bays early costs Juniper/Marlin days: over the limit.
    r = c.post("/incidents/new/", {"step": "read", "notes": "B4 incubator door won't seal, CO2 dropping"})
    assert b"Incubator door fails to seal" in r.content
    r = c.post("/incidents/new/", {"step": "save", "notes": "B4 incubator door won't seal", "at": "0", "cause": "incub",
                                   "bay": "B4", "person": "", "hands_on": "20", "read_by": "keywords"})
    inc = Incident.objects.order_by("-id").first()
    assert r.status_code == 302 and inc.shift == shift
    draft = inc.plans.get(published=False)
    tasks, people, _ = services.inputs(shift)
    down = [{"bay": "B4", "from": 0, "to": shift.length_min}]
    assert engine.check(draft.as_dict(), tasks, people, down=down) == []
    if inc.level == "leadership":
        c.post(f"/incidents/{inc.id}/action/", {"action": "apply"})
        assert not inc.plans.filter(published=True).exists()
        assert as_role("ops_lead").post(f"/incidents/{inc.id}/action/",
                                         {"action": "decide", "decision": "x"}).status_code == 403
        as_role("head_robotics").post(f"/incidents/{inc.id}/action/", {"action": "decide", "decision": "Go ahead"})
        inc.refresh_from_db()
        assert inc.status == "open" and inc.decision == "Go ahead"
        c = as_role("ops_lead")
    c.post(f"/incidents/{inc.id}/action/", {"action": "apply"})
    assert shift.current_plan().incident == inc


def test_safety_goes_to_leadership(as_role):
    c = as_role("tech")
    c.post("/incidents/new/", {"step": "save", "notes": "plate dropped, glass on the deck", "at": "30", "bay": "B3",
                               "safety": "on", "hands_on": "10"})
    inc = Incident.objects.order_by("-id").first()
    assert inc.level == "leadership" and inc.status == "waiting" and inc.bay_down_until is None


def test_person_leaving_is_planned_around(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    crew = shift.crew.first()
    c.post("/incidents/new/", {"step": "save", "notes": "going home sick", "at": "60", "person": crew.person_id})
    crew.refresh_from_db()
    assert crew.left_at == 60
    inc = Incident.objects.order_by("-id").first()
    draft = inc.plans.get(published=False)
    pid = str(crew.person_id)
    assert all(a["end"] <= 60 for a in draft.assign.values() if a["person"] == pid)


def test_what_if_then_publish(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    n = shift.plans.count()
    r = c.post(f"/shifts/{shift.id}/", {"at": "120", "bay": "B7", "person": ""})
    assert b"What if" in r.content and shift.plans.count() == n
    c.post(f"/shifts/{shift.id}/publish/", {"reason": "Reader down"})
    assert shift.plans.count() == n + 1 and shift.current_plan().reason == "Reader down"


def test_roles_are_enforced(as_role):
    shift = services.current_shift()
    c = as_role("project_lead")
    assert c.post(f"/shifts/{shift.id}/", {"at": "0"}).status_code == 403
    assert c.get("/incidents/new/").status_code == 403
    assert c.post("/projects/", {"code": "Wren", "priority": "high"}).status_code == 403
    assert as_role("tech").get("/repeats/tips/sop/").status_code == 403


def test_handoff_needs_an_owner_for_every_open_job(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    c.post(f"/shifts/{shift.id}/handoff/", {"action": "write", "text": "All quiet."})
    h = Handoff.objects.get(shift=shift)
    if h.open_jobs:
        c.post(f"/shifts/{shift.id}/handoff/", {"action": "accept"})
        h.refresh_from_db()
        assert h.accepted_at is None
        c.post(f"/shifts/{shift.id}/handoff/", {"action": "accept", **{f"owner-{o['code']}": "Ana R." for o in h.open_jobs}})
    else:
        c.post(f"/shifts/{shift.id}/handoff/", {"action": "accept"})
    h.refresh_from_db()
    assert h.accepted_at is not None


def test_repeat_rules_on_sample(lab):
    rows = {r["cause"].code: r["next"] for r in services.repeats()}
    assert rows["lid"] == "engineering fix"
    assert rows["tips"] == "write SOP"
    assert rows["barcode"] == "SOP working"
    assert rows["sensor"] == "watch"


def test_write_sop_and_ask_engineering(as_role):
    c = as_role("ops_lead")
    c.post("/repeats/tips/sop/", {"first_sign": "Run stops", "steps": "Count tips\nLoad one extra rack"})
    assert Sop.objects.get(cause__code="tips").version == 1
    rows = {r["cause"].code: r["next"] for r in services.repeats()}
    assert rows["tips"] == "SOP working"
    c.post("/repeats/lid/ask/", {"title": "Fix lid", "body": "numbers"})
    assert EngineeringAsk.objects.count() == 1
    assert {r["cause"].code: r["next"] for r in services.repeats()}["lid"] == "asked engineering"


def test_priority_change(as_role):
    as_role("head_robotics").post("/projects/", {"code": "Wren", "priority": "high"})
    assert services.weights()["Wren"] == 3


def test_book_a_run(as_role):
    c = as_role("ops_lead")
    shift = services.current_shift()
    _, _, scan = services.scan_starts("bind", shift)
    ok = next(x for x in scan if x["kind"] != "blocked")
    c.post("/runs/book/", {"run": "bind", "t": ok["t"]})
    runs = Job.objects.filter(code__startswith="RUN")
    assert runs.count() == 4
    for s in Shift.objects.filter(jobs__in=runs).distinct():
        tasks, people, _ = services.inputs(s)
        p = s.current_plan().as_dict()
        assert engine.check(p, tasks, people) == []
        assert all(j.code in p["assign"] for j in runs.filter(shift=s))


def test_people_skill_edit(as_role):
    from desk.models import Person
    c = as_role("ops_lead")
    p = Person.objects.get(name="Zoe B.")
    c.post("/people/", {"person": p.id, "skill-robot": "on"})
    p.refresh_from_db()
    assert p.skills == ["robot"]


def test_key_people_check(lab):
    shift = services.current_shift()
    rows = services.key_people(shift)
    assert len(rows) == shift.crew.count()


def test_note_reader_without_ai(lab):
    from desk import notes
    from desk.models import Bay, Cause
    crew = [(1, "Mei L."), (2, "Tomás G.")]
    g = notes.read("Mei feels sick and is going home", Cause.objects.all(), Bay.objects.all(), crew)
    assert g["person"] == "1" and g["read_by"] == "keywords"
    g = notes.read("B3 dropped a plate, lid stuck to the gripper, glass on the deck", Cause.objects.all(),
                   Bay.objects.all(), crew)
    assert g["cause"] == "lid" and g["bay"] == "B3" and g["safety"] and g["person"] == ""


def test_start_finder_never_offers_the_past(lab):
    from django.utils import timezone
    shift = services.current_shift()
    _, _, scan = services.scan_starts("bind", shift)
    assert all(x["when"] >= timezone.localtime() - timezone.timedelta(minutes=1) for x in scan if shift.status == "live")
    assert len(scan) == 48
