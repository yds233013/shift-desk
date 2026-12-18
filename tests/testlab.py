"""A small lab for the tests only. Nothing here ships with the app: a real lab sets itself up through Lab setup."""
from datetime import time

from django.contrib.auth.models import User

from desk import services
from desk.models import Bay, Cause, CrewPattern, JobTemplate, Person, Profile, Project, RunType, ShiftType, Site, Skill

PASSWORD = "test-pass-123"
SKILLS = ["Cell culture", "Liquid handling", "Robot recovery", "Assay"]
CODES = ["cell-culture", "liquid-handling", "robot-recovery", "assay"]
CUL, LIQ, ROB, ASY = CODES
BAYS = [("B1", "Plate handler 1", [LIQ]), ("B2", "Plate handler 2", [LIQ]), ("B3", "Culture cell A", [CUL]),
        ("B4", "Culture cell B", [CUL]), ("B5", "Expression line", [LIQ, ROB]), ("B6", "Imaging", [ASY, ROB]),
        ("B7", "Plate reader", [ASY]), ("B8", "Method bench", [LIQ, ROB])]
SKILL_BAYS = {s: [b for b, _, sk in BAYS if s in sk] for s in CODES}
PROJECTS = [("Alpha", "high"), ("Beta", "high"), ("Gamma", "normal"), ("Delta", "low")]
PEOPLE = {"Avery": [CUL, ASY], "Blake": [LIQ, ROB], "Casey": [CUL, LIQ], "Drew": [ROB, ASY], "Emery": [ASY, LIQ, CUL],
          "Finley": [CUL, ASY], "Gray": [LIQ, ROB], "Harper": [CUL, LIQ], "Indy": [ROB, ASY], "Jules": [ASY, LIQ]}
NIGHT = ["Avery", "Blake", "Casey", "Drew", "Emery"]
DAY = ["Finley", "Gray", "Harper", "Indy", "Jules"]


def h(hh, mm=0):
    return hh * 60 + mm


# project, name, skill, bays, earliest, latest start, minutes, days lost
JOBS = [
    ("Alpha", "Load binding plates", LIQ, ["B1", "B2"], h(0, 15), h(1), 45, 1),
    ("Alpha", "Read plates", ASY, ["B7"], h(3), h(3, 45), 30, 2),
    ("Beta", "Transfect 12 plates", CUL, ["B3"], h(1), h(1, 45), 75, 6),
    ("Beta", "Media change", CUL, ["B3", "B4"], h(6, 30), h(7, 15), 60, 6),
    ("Gamma", "Induce expression", LIQ, ["B5"], h(0, 30), h(1, 30), 40, 2),
    ("Gamma", "Harvest and spin down", LIQ, ["B5"], h(6), h(7), 50, 3),
    ("Alpha", "Feed flasks", CUL, ["B4"], h(2), h(3), 60, 4),
    ("Gamma", "Calibrate arm", ROB, ["B8"], h(0, 15), h(2), 45, 1),
    ("Delta", "Method test run", LIQ, ["B2", "B8"], h(6), h(10), 50, 0.5),
    ("Beta", "Image and count", ASY, ["B6"], h(5), h(6, 30), 45, 2),
]
USERS = [("ops_lead", "ops", "Blake"), ("tech", "tech", "Casey"), ("project_lead", "lead", None),
         ("leadership", "leadership", None)]


def engine_people(names, skills=PEOPLE):
    return [{"id": n, "name": n, "skills": skills[n], "from": 0, "to": 720} for n in names]


def engine_tasks():
    return [{"id": f"j{i}", "project": p, "name": n, "skill": s, "bays": b, "est": e, "lst": l, "dur": d, "loss": x}
            for i, (p, n, s, b, e, l, d, x) in enumerate(JOBS)]


def build():
    Site.get()
    for s in SKILLS:
        Skill.objects.create(name=s)
    for code, name, sk in BAYS:
        Bay.objects.create(code=code, name=name, skills=sk)
    projects = {c: Project.objects.create(code=c, priority=p, lead=f"{c} lead") for c, p in PROJECTS}
    people = {n: Person.objects.create(name=n, skills=sk) for n, sk in PEOPLE.items()}
    day = ShiftType.objects.create(name="Day", start=time(7), length_min=720, days=list(range(7)))
    night = ShiftType.objects.create(name="Night", start=time(19), length_min=720, days=list(range(7)))
    for st, crew in ((day, DAY), (night, NIGHT)):
        for i, n in enumerate(crew):
            CrewPattern.objects.create(shift_type=st, person=people[n], days=list(range(7)), is_lead=i == 0)
        for p, n, s, b, e, l, d, x in JOBS:
            JobTemplate.objects.create(shift_type=st, project=projects[p], name=n, skill=s, bays=b, earliest=e,
                                       latest=l, minutes=d, days_lost=x, days=list(range(7)))
    Cause.objects.create(name="Plate lid sticks to gripper", where="B3", keywords=["lid", "gripper", "dropped"])
    Cause.objects.create(name="Incubator door fails to seal", where="B4", keywords=["incubator", "co2", "seal"])
    RunType.objects.create(name="Binding run", project=projects["Alpha"], days_lost=2, steps=[
        {"name": "Load plates", "skill": LIQ, "after": 0, "late": 0, "dur": 45},
        {"name": "Read plates", "skill": ASY, "after": 180, "late": 15, "dur": 30}])
    owner = User.objects.create_superuser("owner", "", PASSWORD)
    Profile.objects.create(user=owner, role="ops")
    for u, role, person in USERS:
        user = User.objects.create_user(u, "", PASSWORD)
        Profile.objects.create(user=user, role=role, person=people.get(person))
    services.ensure_shifts()
