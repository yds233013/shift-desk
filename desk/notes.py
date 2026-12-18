"""Read a rough incident note: which known problem it is, which bay, whether anyone could get hurt.

With ANTHROPIC_API_KEY set, Claude reads the note. Without it (or if the call fails), simple keyword rules do.
Either way the person logging the incident sees the guess and can change every field before saving.
"""
from __future__ import annotations

import json
import re
import urllib.request

from django.conf import settings

SAFETY_WORDS = ["hurt", "injur", "cut", "spill", "spilled", "smoke", "fire", "shock", "pinch", "glass", "broke",
                "biohazard", "media on the deck", "e-stop", "estop", "leak"]


LEAVE_WORDS = ["home", "sick", "leave", "leaving", "left", "unwell", "hurt", "injured", "family", "emergency"]


def who_leaves(note: str, crew):
    """crew: [(person_id, name)]. A first name in the note next to a leaving word means that person is out."""
    low = note.lower()
    if not any(w in low for w in LEAVE_WORDS):
        return ""
    for pid, name in crew:
        first = name.split()[0].lower()
        if re.search(rf"\b{re.escape(first)}\b", low):
            return str(pid)
    return ""


def by_keywords(note: str, causes, bays):
    low = note.lower()
    best, score = None, 0
    for c in causes:
        s = sum(1 for k in c.keywords if k in low)
        if s > score:
            best, score = c, s
    bay = next((b.code for b in bays if re.search(rf"\b{b.code.lower()}\b", low)), "")
    if not bay and best and best.where in {b.code for b in bays}:
        bay = best.where
    safety = any(w in low for w in SAFETY_WORDS)
    return {"cause": best.code if best else "", "bay": bay, "safety": safety, "read_by": "keywords"}


def by_claude(note: str, causes, bays):
    key = settings.ANTHROPIC_API_KEY
    if not key:
        return None
    menu = "\n".join(f"- {c.code}: {c.name} (usually {c.where})" for c in causes)
    bay_list = ", ".join(f"{b.code} {b.name}" for b in bays)
    prompt = (f"A lab technician wrote this incident note during a night shift:\n\n{note}\n\n"
              f"Known recurring problems:\n{menu}\n\nBays: {bay_list}\n\n"
              'Answer with JSON only: {"cause": "<code or empty>", "bay": "<bay code or empty>", '
              '"safety": <true if anyone could get hurt or there is a spill, broken glass or biohazard>}')
    body = json.dumps({"model": settings.ANTHROPIC_MODEL, "max_tokens": 200,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            text = json.loads(r.read())["content"][0]["text"]
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except Exception:
        return None
    codes, bay_codes = {c.code for c in causes}, {b.code for b in bays}
    return {"cause": data.get("cause") if data.get("cause") in codes else "",
            "bay": data.get("bay") if data.get("bay") in bay_codes else "",
            "safety": bool(data.get("safety")), "read_by": "claude"}


def read(note: str, causes, bays, crew=()):
    causes, bays = list(causes), list(bays)
    out = by_claude(note, causes, bays) or by_keywords(note, causes, bays)
    out["person"] = who_leaves(note, crew)
    return out
