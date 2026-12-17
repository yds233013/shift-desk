"""The planner has to obey every rule on any lab, and should find the best plan on small ones."""
import itertools
import random

from desk import engine, sample


def lab(seed, n_tasks=10, n_people=3):
    r = random.Random(seed)
    skills = ["culture", "liquid", "assay", "robot"]
    people = [{"id": f"p{i}", "name": f"P{i}", "skills": r.sample(skills, r.randint(1, 3)),
               "from": r.choice([0, 0, 60]), "to": r.choice([720, 720, 600])} for i in range(n_people)]
    tasks = []
    for i in range(n_tasks):
        sk = r.choice(skills)
        est = r.randint(0, 600)
        dur = r.choice([30, 45, 60, 90])
        tasks.append({"id": f"t{i}", "project": r.choice("ABC"), "name": f"T{i}", "skill": sk,
                      "bays": r.sample(sample.SKILL_BAYS[sk], 1), "est": est,
                      "lst": min(720 - dur, est + r.randint(0, 180)), "dur": dur, "loss": r.choice([1, 2, 6])})
    return tasks, people


def test_random_labs_obey_every_rule():
    for seed in range(150):
        tasks, people = lab(seed, 14, 4)
        p = engine.plan(tasks, people, tries=60)
        assert engine.check(p, tasks, people) == [], seed


def test_replans_obey_rules_and_keep_started_work():
    for seed in range(80):
        tasks, people = lab(seed, 12, 4)
        p0 = engine.plan(tasks, people, tries=40)
        now = 240
        out = [{"person": people[0]["id"], "from": now}]
        down = [{"bay": "B3", "from": now, "to": 480}]
        p1 = engine.plan(tasks, people, prev=p0, now=now, out=out, down=down, tries=40)
        assert engine.check(p1, tasks, people, down=down, out=out) == [], seed
        for tid, a in p0["assign"].items():
            if a["start"] < now and tid not in p1["interrupted"]:
                assert p1["assign"][tid] == a


def brute_best(tasks, people):
    best = None
    for order in itertools.permutations(tasks):
        ctx = {"tasks": tasks, "people": people, "weights": None, "now": 0, "prev": None, "down": [], "locks": {},
               "fixed": {}, "by_id": {t["id"]: t for t in tasks}}
        res = engine._build(list(order), ctx)
        v = sum(engine.cost(ctx["by_id"][x], None) for x in res["missed"])
        best = v if best is None else min(best, v)
    return best


def test_matches_exhaustive_search_on_small_labs():
    hits = total = 0
    for seed in range(60):
        tasks, people = lab(seed, 5, 2)
        p = engine.plan(tasks, people, tries=200)
        got = sum(engine.cost(t, None) for t in tasks if t["id"] in p["missed"])
        total += 1
        hits += got <= brute_best(tasks, people)
    assert hits >= total - 2


def test_escalation_rules():
    assert engine.escalate(True, {}, 3)["level"] == "leadership"
    assert engine.escalate(False, {"A": 3}, 3)["level"] == "leadership"
    assert engine.escalate(False, {"A": 2}, 3)["level"] == "project lead"
    assert engine.escalate(False, {}, 3)["level"] == "my call"


def test_repeat_rule():
    assert engine.next_step(1, False, 0) == "watch"
    assert engine.next_step(2, False, 0) == "write SOP"
    assert engine.next_step(5, True, 1) == "SOP working"
    assert engine.next_step(5, True, 2) == "engineering fix"


def test_sample_night_shift_fits_everything_and_one_person_per_project_does_not():
    crew, jobs = sample.NIGHT_CREW, sample.NIGHT_JOBS
    people = [{"id": k, "name": k, "skills": sample.PEOPLE[k][1], "from": f, "to": t} for k, f, t in crew]
    tasks = [{"id": f"j{i}", "project": p, "name": n, "skill": s, "bays": b, "est": e, "lst": l, "dur": d, "loss": x}
             for i, (p, n, s, b, e, l, d, x) in enumerate(jobs)]
    assert engine.plan(tasks, people)["missed"] == []
    home = [{**p, "projects": sample.PEOPLE[p["id"]][2]} for p in people]
    assert len(engine.plan(tasks, home)["missed"]) >= 3


def test_start_finder_places_steps_legally():
    crew, jobs = sample.NIGHT_CREW, sample.NIGHT_JOBS
    people = [{"id": k, "name": k, "skills": sample.PEOPLE[k][1], "from": f, "to": t} for k, f, t in crew]
    tasks = [{"id": f"j{i}", "project": p, "name": n, "skill": s, "bays": b, "est": e, "lst": l, "dur": d, "loss": x}
             for i, (p, n, s, b, e, l, d, x) in enumerate(jobs)]
    base = engine.plan(tasks, people, tries=100)
    hz = [{"off": 0, "len": 720, "tasks": tasks, "people": people, "plan": base},
          {"off": 720, "len": 720, "tasks": tasks, "people": people, "plan": base}]
    steps = [{"name": "a", "skill": "liquid", "bays": sample.SKILL_BAYS["liquid"], "after": 0, "late": 0, "dur": 30},
             {"name": "b", "skill": "assay", "bays": sample.SKILL_BAYS["assay"], "after": 180, "late": 20, "dur": 30}]
    kinds = set()
    for t in range(0, 1200, 60):
        res = engine.try_start(steps, hz, t, tries=30)
        kinds.add(res["kind"])
        if res["kind"] == "fits":
            for pl in res["place"]:
                h = hz[pl["shift"]]
                s = steps[pl["step"]]
                due = t + s["after"] - h["off"]
                assert due <= pl["start"] <= due + s["late"]
                for a in h["plan"]["assign"].values():
                    if a["person"] == pl["person"] or a.get("bay") == pl["bay"]:
                        assert pl["start"] >= a["end"] or pl["start"] + s["dur"] <= a["start"]
    assert "fits" in kinds
