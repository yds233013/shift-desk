const { test } = require("node:test"), A = require("node:assert"), E = require("../engine.js"), D = require("../data.js");
const W = Object.fromEntries(Object.entries(D.projects).map(([k, v]) => [k, v.weight]));
const base = s => ({ tasks: s.tasks, people: s.people, weights: W });
let seed = 1; const R = () => (seed = (seed * 16807) % 2147483647) / 2147483647, ri = (a, b) => a + Math.floor(R() * (b - a + 1));
function world(n, np) {
  const sk = ["a", "b"], bays = ["X", "Y"];
  return { weights: { P: 1, Q: 2 }, people: Array.from({ length: np }, (_, i) => ({ id: "p" + i, name: "p" + i, skills: R() < .5 ? sk : [sk[i % 2]], from: 0, to: 300 })),
    tasks: Array.from({ length: n }, (_, i) => { const est = ri(0, 150); return { id: "t" + i, project: R() < .5 ? "P" : "Q", skill: sk[ri(0, 1)], bays: R() < .5 ? bays : [bays[ri(0, 1)]], est, lst: est + ri(0, 90), dur: ri(20, 80), loss: ri(1, 5) }; }) };
}
for (const k in D.shifts) test("sample plan is valid: " + k, () => { const o = base(D.shifts[k]), p = E.plan(o); A.deepEqual(E.check(p, o), []); });

test("400 random labs: every plan obeys every rule, with breakdowns, sick calls and locks", () => {
  for (let i = 0; i < 400; i++) {
    const o = world(ri(4, 14), ri(2, 4)), a = E.plan({ ...o, tries: 60 }); A.deepEqual(E.check(a, o), []);
    const now = ri(20, 200), o2 = { ...o, now, prev: a, tries: 60, down: [{ bay: "X", from: now, to: now + ri(10, 200) }], out: R() < .5 ? [{ person: "p0", from: now }] : [] };
    const b = E.plan(o2); A.deepEqual(E.check(b, o2), []);
    for (const id in a.assign) if (a.assign[id].start < now && !b.interrupted.includes(id)) A.deepEqual(b.assign[id], a.assign[id], "work already started must not move");
    for (const id in b.assign) if (!a.assign[id] || a.assign[id].start >= now || b.interrupted.includes(id)) A.ok(b.assign[id].start >= now, "nothing new starts in the past");
  }
});

// Exhaustive search over every order and every person/bay choice, for small labs.
function exact(o) {
  let best = Infinity; const c = t => E.cost(t, o.weights);
  const go = (left, pb, bb, v) => {
    if (v >= best) return; if (!left.length) { best = v; return; }
    go([], pb, bb, v + left.reduce((a, t) => a + c(t), 0));
    left.forEach((t, i) => { const rest = left.filter((_, j) => j !== i);
      for (const p of o.people) if (E.canDo(p, t)) for (const b of t.bays) {
        const s = Math.max(t.est, p.from, pb[p.id] ?? 0, bb[b] ?? 0);
        if (s > t.lst || s + t.dur > p.to) continue;
        go(rest, { ...pb, [p.id]: s + t.dur + E.GAP }, { ...bb, [b]: s + t.dur }, v);
      } });
  };
  go(o.tasks, {}, {}, 0); return best;
}
test("matches exhaustive search on small labs", () => {
  let same = 0; const N = 120;
  for (let i = 0; i < N; i++) { const o = world(5, 2), p = E.plan(o), v = p.missed.reduce((a, id) => a + E.cost(o.tasks.find(t => t.id === id), o.weights), 0), x = exact(o); A.ok(v >= x - 1e-9, "better than exhaustive means a rule was broken"); if (v <= x + 1e-9) same++; }
  console.log(`optimal in ${same}/${N}`); A.ok(same >= N * .97);
});
test("same input, same plan", () => { const o = base(D.shifts.night); A.deepEqual(E.plan(o), E.plan(o)); });
test("a lock is respected", () => { const o = { ...base(D.shifts.night), locks: { H1: "zoe" } }; const p = E.plan(o); A.equal(p.assign.H1.person, "zoe"); A.deepEqual(E.check(p, o), []); });
test("escalation rules", () => {
  A.equal(E.escalate({ safety: true, lostByProject: {}, limit: 3 }).level, "leadership");
  A.equal(E.escalate({ lostByProject: { a: 3 }, limit: 3 }).level, "leadership");
  A.equal(E.escalate({ lostByProject: { a: 1 }, limit: 3 }).level, "project lead");
  A.equal(E.escalate({ lostByProject: {}, limit: 3 }).level, "my call");
});
test("repeat rules", () => { const r = Object.fromEntries(E.repeats(D.log, D.sops).map(x => [x.cause, x.next])); A.deepEqual(r, { lid: "engineering fix", tips: "write SOP", incub: "write SOP", barcode: "SOP working", handoff: "SOP working", sensor: "watch" }); });

const horizon = () => D.horizon.map((k, i) => { const s = D.shifts[k]; return { key: k, off: i * 720, len: 720, tasks: s.tasks, people: s.people, plan: E.plan(base(s)) }; });
const full = r => r.steps.map(s => ({ ...s, after: s.after * 60, bays: D.skillBays[s.skill] }));
function verify(r, steps, H, t) { // rebuild each shift with the new steps in it and check every rule again
  if (r.kind === "blocked") return; A.equal(r.place.length, steps.length);
  r.place.forEach((p, i) => { const abs = H[p.shift].off + p.start, due = t + steps[i].after; A.ok(abs >= due && abs <= due + (i ? steps[i].late : 0), `step ${i} off its time`); });
  if (r.kind !== "fits") return;
  H.forEach((h, k) => { const mine = r.place.filter(p => p.shift === k); if (!mine.length) return;
    const tasks = [...h.tasks, ...mine.map(p => ({ id: "n" + p.step, project: "Heron", name: "x", ...steps[p.step], est: p.start, lst: p.start, loss: 1 }))];
    const assign = { ...h.plan.assign, ...Object.fromEntries(mine.map(p => ["n" + p.step, { person: p.person, bay: p.bay, start: p.start, end: p.start + steps[p.step].dur }])) };
    A.deepEqual(E.check({ assign, missed: h.plan.missed }, { tasks, people: h.people }), []); });
}
test("start finder: every offered start keeps each step on time and breaks no rule", () => {
  const H = horizon();
  for (const k in D.runs) { const steps = full(D.runs[k]), c = { fits: 0, moves: 0, blocked: 0 }, last = 2880 - steps.at(-1).after;
    for (let t = 0; t < last; t += 30) { const r = E.tryStart({ steps, horizon: H, t, weights: W, project: "Heron", loss: 2, tries: 60 }); verify(r, steps, H, t); c[r.kind]++; }
    console.log(k, JSON.stringify(c)); A.ok(c.fits + c.moves > 0 && c.blocked > 0); }
});
test("start finder: 300 random runs", () => {
  const H = horizon(), sk = Object.keys(D.skillBays);
  for (let i = 0; i < 300; i++) { let at = 0; const steps = Array.from({ length: ri(1, 5) }, (_, j) => { const skill = sk[ri(0, 3)]; if (j) at += ri(60, 500); return { name: "s", skill, bays: D.skillBays[skill], after: at, late: ri(0, 60), dur: ri(15, 90) }; });
    const t = ri(0, 2000); verify(E.tryStart({ steps, horizon: H, t, weights: W, project: "Heron", tries: 20 }), steps, H, t); }
});
test("start finder: says why", () => {
  const H = horizon().slice(0, 1).map(h => ({ ...h, people: h.people.filter(p => !p.skills.includes("robot")), plan: { assign: {}, missed: [] } }));
  const go = s => E.tryStart({ steps: [{ name: "a", bays: ["B8"], after: 0, late: 0, dur: 30, ...s }], horizon: H, t: 700, weights: W, project: "Heron" });
  A.equal(go({ skill: "robot" }).why, "handover");
  A.equal(E.tryStart({ steps: [{ name: "a", skill: "robot", bays: ["B8"], after: 0, late: 0, dur: 30 }], horizon: H, t: 60, weights: W, project: "Heron" }).why, "skill");
});
