"""Shift planning engine. Pure functions, no database. Times are minutes from the start of the shift.

task:   {id, project, name, skill, bays:[..], est, lst, dur, loss, who?}   lst = latest START; loss = days lost if missed
person: {id, name, skills:[..], from, to, projects?:[..]}
plan:   {assign: {task_id: {person, bay, start, end}}, missed: [task_id], interrupted: [task_id]}
"""
from __future__ import annotations

import random
from itertools import product

GAP = 5  # minutes to move and re-gown between two jobs


def can_do(p: dict, t: dict) -> bool:
    if t.get("who"):
        return t["who"] == p["id"]
    return t["skill"] in p["skills"] and (not p.get("projects") or t["project"] in p["projects"])


def cost(t: dict, weights: dict | None) -> float:
    return t["loss"] * ((weights or {}).get(t["project"]) or 1)


def _slot(lo, hi, dur, pb, bb):
    """Earliest start >= lo and <= hi where [s, s+dur] clears every person block (with gap) and bay block."""
    s, moved = lo, True
    while moved:
        moved = False
        for b in pb:
            if s < b["end"] + b["gap"] and s + dur + b["gap"] > b["start"]:
                s, moved = b["end"] + b["gap"], True
        for b in bb:
            if s < b["end"] and s + dur > b["start"]:
                s, moved = b["end"], True
        if s > hi:
            return None
    return s


def _build(order, ctx):
    people, now, prev, locks = ctx["people"], ctx["now"], ctx["prev"], ctx["locks"]
    pb = {p["id"]: [] for p in people}
    bb: dict = {}
    assign, missed, on_project = {}, [], {}
    for d in ctx["down"]:
        bb.setdefault(d["bay"], []).append({"start": d["from"], "end": d["to"]})

    def put(t, a):
        assign[t["id"]] = a
        if a["person"] in pb:
            pb[a["person"]].append({"start": a["start"], "end": a["end"], "gap": 0 if t.get("who") else GAP})
        if a.get("bay"):
            bb.setdefault(a["bay"], []).append({"start": a["start"], "end": a["end"]})
        if t.get("project"):
            on_project.setdefault(t["project"], set()).add(a["person"])

    for t in ctx["tasks"]:
        if t["id"] in ctx["fixed"]:
            put(t, ctx["fixed"][t["id"]])
    for t in order:
        best = None
        for p in people:
            if not can_do(p, t) or (locks.get(t["id"]) and locks[t["id"]] != p["id"]):
                continue
            lo, hi = max(t["est"], now, p["from"]), min(t["lst"], p["to"] - t["dur"])
            if lo > hi:
                continue
            mine = [{**b, "gap": 0} for b in pb[p["id"]]] if t.get("who") else pb[p["id"]]
            for bay in (t.get("bays") or [None]):
                s = _slot(lo, hi, t["dur"], mine, bb.get(bay, []) if bay else [])
                if s is None:
                    continue
                was = prev["assign"].get(t["id"]) if prev else None
                score = (s - lo
                         + (90 if was and (was["person"] != p["id"] or was.get("bay") != bay) else 0)
                         + (abs(was["start"] - s) * 0.5 if was else 0)
                         + (25 if t.get("project") and t["project"] in on_project
                            and p["id"] not in on_project[t["project"]] else 0)
                         + sum(b["end"] - b["start"] for b in pb[p["id"]]) * 0.12)
                if best is None or score < best[0]:
                    best = (score, {"person": p["id"], "bay": bay, "start": s, "end": s + t["dur"]})
        if best:
            put(t, best[1])
        else:
            missed.append(t["id"])
    return {"assign": assign, "missed": missed, "on_project": on_project}


def _grade(pl, ctx):
    v = 0.0
    for tid in pl["missed"]:
        v += 1000 * cost(ctx["by_id"][tid], ctx["weights"])
    for s in pl["on_project"].values():
        v += len(s) - 1
    if ctx["prev"]:
        for tid, a in pl["assign"].items():
            b = ctx["prev"]["assign"].get(tid)
            if b and (a["person"] != b["person"] or a.get("bay") != b.get("bay")):
                v += 6
            elif b and a["start"] != b["start"]:
                v += 1
    return v


def plan(tasks, people, weights=None, now=0, prev=None, down=(), out=(), locks=None, tries=400, seed=7):
    """Build the best plan it can find. With `prev`, work that already started stays where it is,
    unless the person left or the bay went down under it (then it is `interrupted` and re-planned)."""
    down, out, locks = list(down), list(out), locks or {}
    ppl = []
    for p in people:
        o = next((x for x in out if x["person"] == p["id"]), None)
        ppl.append({**p, "to": min(p["to"], o["from"])} if o else p)
    fixed, interrupted = {}, []
    if prev:
        for t in tasks:
            a = prev["assign"].get(t["id"])
            if not a or a["start"] >= now:
                continue
            cut = any(o["person"] == a["person"] and a["end"] > o["from"] for o in out) or any(
                a.get("bay") == d["bay"] and a["start"] < d["to"] and a["end"] > d["from"] for d in down)
            if cut:
                interrupted.append(t["id"])
            else:
                fixed[t["id"]] = a
    ctx = {"tasks": tasks, "people": ppl, "weights": weights, "now": now, "prev": prev, "down": down,
           "locks": locks, "fixed": fixed, "by_id": {t["id"]: t for t in tasks}}
    free = [t for t in tasks if t["id"] not in fixed]
    r = random.Random(seed)
    order = sorted(free, key=lambda t: t["lst"])
    best = _build(order, ctx)
    best_v, best_order = _grade(best, ctx), order
    i = 0
    while i < tries and best_v > 0 and len(free) > 1:
        if i % 5 == 0:
            o = [x[1] for x in sorted(((t["lst"] - 60 * cost(t, weights) * r.random() + 240 * r.random(), t)
                                       for t in free), key=lambda x: x[0])]
        else:
            o = list(best_order)
            if best["missed"] and r.random() < 0.6:
                pick = best["missed"][int(r.random() * len(best["missed"]))]
                stuck = next(k for k, t in enumerate(o) if t["id"] == pick)
            else:
                stuck = int(r.random() * len(o))
            x = o.pop(stuck)
            o.insert(int(r.random() * (stuck + 1)), x)
            if r.random() < 0.4:
                a, b = int(r.random() * len(o)), int(r.random() * len(o))
                o[a], o[b] = o[b], o[a]
        c = _build(o, ctx)
        v = _grade(c, ctx)
        if v <= best_v:
            best, best_v, best_order = c, v, o
        i += 1
    return {"assign": best["assign"], "missed": best["missed"], "interrupted": interrupted}


def check(pl, tasks, people, down=(), out=(), locks=None):
    """Every rule a plan must obey. Returns a list of problems; empty means the plan is valid."""
    bad = []
    by = {t["id"]: t for t in tasks}
    pp = {p["id"]: p for p in people}
    rows = [{"id": tid, **a, "t": by[tid]} for tid, a in pl["assign"].items()]
    for a in rows:
        h = pp[a["person"]]
        if not can_do(h, a["t"]):
            bad.append(f"{a['id']}: {h['name']} lacks the skill")
        if a["start"] < a["t"]["est"] or a["start"] > a["t"]["lst"]:
            bad.append(f"{a['id']}: outside its window")
        if a["start"] < h["from"] or a["end"] > h["to"]:
            bad.append(f"{a['id']}: outside {h['name']}'s hours")
        for o in out:
            if o["person"] == a["person"] and a["end"] > o["from"]:
                bad.append(f"{a['id']}: {h['name']} has left")
        for d in down:
            if d["bay"] == a.get("bay") and a["start"] < d["to"] and a["end"] > d["from"]:
                bad.append(f"{a['id']}: {a['bay']} is down")
        if locks and locks.get(a["id"]) and locks[a["id"]] != a["person"]:
            bad.append(f"{a['id']}: lock ignored")
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            over = a["start"] < b["end"] and b["start"] < a["end"]
            if over and a["person"] == b["person"]:
                bad.append(f"{a['id']}/{b['id']}: same person twice")
            if over and a.get("bay") and a["bay"] == b.get("bay"):
                bad.append(f"{a['id']}/{b['id']}: same bay twice")
    if len(pl["assign"]) + len(pl["missed"]) != len(tasks):
        bad.append("tasks lost")
    return bad


def lost(pl, tasks):
    """Project days lost, by project (the worst missed job of each project counts)."""
    by, m = {t["id"]: t for t in tasks}, {}
    for tid in pl["missed"]:
        t = by[tid]
        if t.get("project") and t["loss"]:
            m[t["project"]] = max(m.get(t["project"], 0), t["loss"])
    return m


def diff(a, b):
    out = []
    ids = list(dict.fromkeys([*a["assign"], *a["missed"], *b["assign"], *b["missed"]]))
    for tid in ids:
        x, y = a["assign"].get(tid), b["assign"].get(tid)
        if x and not y:
            out.append({"id": tid, "kind": "dropped", "from": x})
        elif y and not x:
            out.append({"id": tid, "kind": "added", "to": y})
        elif x and y and x["person"] != y["person"]:
            out.append({"id": tid, "kind": "person", "from": x, "to": y})
        elif x and y and x.get("bay") != y.get("bay"):
            out.append({"id": tid, "kind": "bay", "from": x, "to": y})
        elif x and y and x["start"] != y["start"]:
            out.append({"id": tid, "kind": "time", "from": x, "to": y})
    return out


def escalate(safety: bool, lost_by_project: dict, limit: int):
    """Who has to know. Plain rules so anyone on shift can argue with them."""
    worst = max([0, *lost_by_project.values()])
    w = f"{worst:g} day{'' if worst == 1 else 's'}"
    if safety:
        return {"level": "leadership", "why": "Someone could get hurt. Stop the bay first, then call, whatever the schedule says."}
    if worst >= limit:
        return {"level": "leadership", "why": f"A customer project loses {w}. The limit for calling leadership is {limit}."}
    if worst > 0:
        return {"level": "project lead", "why": f"Work slips by {w}, under the {limit}-day limit. The project lead hears it this shift."}
    return {"level": "my call", "why": "No customer deadline is lost. Fix it, log it, put it in the handoff."}


def next_step(n: int, has_sop: bool, after_sop: int) -> str:
    """What to do about a repeat problem."""
    if n < 2:
        return "watch"
    if not has_sop:
        return "write SOP"
    return "engineering fix" if after_sop >= 2 else "SOP working"


# ---- When can a new multi-step run start? -------------------------------------------------------------------
def _windows(steps, horizon, t):
    out = []
    for i, s in enumerate(steps):
        a = t + s["after"]
        b = a + (s["late"] if i else 0)
        ws = []
        for k, h in enumerate(horizon):
            est, lst = max(h.get("now", 0), a - h["off"]), min(h["len"] - s["dur"], b - h["off"])
            if est <= lst:
                ws.append({"k": k, "est": est, "lst": lst})
        out.append(ws)
    return out


def try_start(steps, horizon, t, weights=None, project=None, loss=1, tries=80):
    """steps:   [{name, skill, bays, after (min), late (min), dur}]   the first step is the start itself
    horizon: [{off, len, tasks, people, plan}]   back-to-back shifts; off = minutes after the first one starts
    Returns {kind: fits|moves|blocked, place: [{step, shift, person, bay, start}], moved, at, why}"""
    win = _windows(steps, horizon, t)

    def job(s, i, w):
        return {"id": f"new{i}", "project": project, "name": s["name"], "skill": s["skill"], "bays": s["bays"],
                "est": w["est"], "lst": w["lst"], "dur": s["dur"], "loss": loss}

    gone = next((i for i, w in enumerate(win) if not w), -1)
    if gone >= 0:
        return {"kind": "blocked", "at": gone, "why": "handover", "place": [], "moved": 0}
    # First try: drop it into the gaps and touch nothing.
    extra = [[] for _ in horizon]
    place, stuck, why = [], -1, ""
    for i, s in enumerate(steps):
        best, people, hands = None, False, False
        for w in win[i]:
            h = horizon[w["k"]]
            blocks = [{**a, "gap": 0 if tid.startswith("brk-") else GAP} for tid, a in h["plan"]["assign"].items()]
            blocks += extra[w["k"]]
            for p in h["people"]:
                if not can_do(p, job(s, i, w)):
                    continue
                people = True
                lo, hi = max(w["est"], p["from"]), min(w["lst"], p["to"] - s["dur"])
                if lo > hi:
                    continue
                mine = [b for b in blocks if b["person"] == p["id"]]
                if _slot(lo, hi, s["dur"], mine, []) is not None:
                    hands = True
                for bay in s["bays"]:
                    x = _slot(lo, hi, s["dur"], mine, [b for b in blocks if b.get("bay") == bay])
                    if x is not None and (best is None or h["off"] + x < best["abs"]):
                        best = {"abs": h["off"] + x, "k": w["k"], "person": p["id"], "bay": bay, "start": x,
                                "end": x + s["dur"]}
        if best:
            extra[best["k"]].append({**best, "gap": GAP})
            place.append({"step": i, "shift": best["k"], "person": best["person"], "bay": best["bay"],
                          "start": best["start"]})
        else:
            stuck, why = i, ("skill" if not people else "bay" if hands else "hands")
            break
    if stuck < 0:
        return {"kind": "fits", "place": place, "moved": 0}
    # Second try: let the planner move other work, as long as nothing new is lost.
    for combo in list(product(*win))[:4]:
        out, moved, ok = [], 0, True
        for k, h in enumerate(horizon):
            add = [job(steps[i], i, w) for i, w in enumerate(combo) if w["k"] == k]
            if not add:
                continue
            p = plan(h["tasks"] + add, h["people"], weights, now=h.get("now", 0), prev=h["plan"], tries=tries)
            if any(m not in h["plan"]["missed"] for m in p["missed"]):
                ok = False
                break
            moved += sum(1 for d in diff(h["plan"], p) if not d["id"].startswith("new"))
            for j in add:
                a = p["assign"][j["id"]]
                out.append({"step": int(j["id"][3:]), "shift": k, "person": a["person"], "bay": a["bay"],
                            "start": a["start"]})
        if ok:
            return {"kind": "moves", "place": sorted(out, key=lambda x: x["step"]), "moved": moved}
    return {"kind": "blocked", "at": stuck, "why": why, "place": place, "moved": 0}
