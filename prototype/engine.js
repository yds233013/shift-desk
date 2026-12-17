/* Shift planning engine. Plain functions, no DOM. Times are minutes from the start of the shift.
   task:   {id, project, name, skill, bays:[..], est, lst, dur, loss, who?}   lst = latest START; loss = project days lost if missed
   person: {id, name, skills:[..], from, to, projects?:[..]}
   plan:   {assign:{taskId:{person,bay,start,end}}, missed:[taskId]}                                                        */
(function (root) {
  const GAP = 5; // minutes to move and re-gown between two jobs

  function rng(seed) { let s = seed >>> 0; return () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

  const canDo = (p, t) => t.who ? t.who === p.id
    : p.skills.includes(t.skill) && (!p.projects || p.projects.includes(t.project));

  const cost = (t, weights) => t.loss * ((weights && weights[t.project]) || 1);

  // Earliest start >= lo, <= hi where [s, s+dur] clears every block on the person and the bay.
  function slot(lo, hi, dur, pb, bb) {
    let s = lo, moved = true;
    while (moved) {
      moved = false;
      for (const b of pb) if (s < b.end + b.gap && s + dur + b.gap > b.start) { s = b.end + b.gap; moved = true; }
      for (const b of bb) if (s < b.end && s + dur > b.start) { s = b.end; moved = true; }
      if (s > hi) return null;
    }
    return s;
  }

  function build(order, ctx) {
    const { people, now, prev, locks } = ctx;
    const pb = {}, bb = {}, assign = {}, missed = [], onProject = {};
    for (const p of people) pb[p.id] = [];
    for (const d of ctx.down) (bb[d.bay] = bb[d.bay] || []).push({ start: d.from, end: d.to });
    const put = (t, a) => {
      assign[t.id] = a;
      pb[a.person] && pb[a.person].push({ start: a.start, end: a.end, gap: t.who ? 0 : GAP });
      if (a.bay) (bb[a.bay] = bb[a.bay] || []).push({ start: a.start, end: a.end });
      if (t.project) (onProject[t.project] = onProject[t.project] || new Set()).add(a.person);
    };
    for (const t of ctx.tasks) if (ctx.fixed[t.id]) put(t, ctx.fixed[t.id]);
    for (const t of order) {
      let best = null;
      for (const p of people) {
        if (!canDo(p, t) || (locks[t.id] && locks[t.id] !== p.id)) continue;
        const lo = Math.max(t.est, now, p.from), hi = Math.min(t.lst, p.to - t.dur);
        if (lo > hi) continue;
        for (const bay of t.bays && t.bays.length ? t.bays : [null]) {
          const s = slot(lo, hi, t.dur, pb[p.id].map(b => t.who ? { ...b, gap: 0 } : b), bay ? bb[bay] || [] : []);
          if (s === null) continue;
          const was = prev && prev.assign[t.id];
          const score = s - lo
            + (was && (was.person !== p.id || was.bay !== bay) ? 90 : 0)
            + (was ? Math.abs(was.start - s) * 0.5 : 0)
            + (t.project && onProject[t.project] && !onProject[t.project].has(p.id) ? 25 : 0)
            + pb[p.id].reduce((a, b) => a + b.end - b.start, 0) * 0.12;
          if (!best || score < best.score) best = { score, person: p.id, bay, start: s, end: s + t.dur };
        }
      }
      if (best) put(t, { person: best.person, bay: best.bay, start: best.start, end: best.end });
      else missed.push(t.id);
    }
    return { assign, missed, onProject };
  }

  function grade(plan, ctx) {
    let v = 0;
    for (const id of plan.missed) v += 1000 * cost(ctx.byId[id], ctx.weights);
    for (const k in plan.onProject) v += plan.onProject[k].size - 1;
    if (ctx.prev) for (const id in plan.assign) {
      const a = plan.assign[id], b = ctx.prev.assign[id];
      if (b && (a.person !== b.person || a.bay !== b.bay)) v += 6; else if (b && a.start !== b.start) v += 1;
    }
    return v;
  }

  /* opts: {tasks, people, weights, now=0, prev, down:[{bay,from,to}], out:[{person,from}], locks:{taskId:personId}, tries} */
  function plan(opts) {
    const now = opts.now || 0, prev = opts.prev || null, down = opts.down || [], out = opts.out || [];
    const people = opts.people.map(p => { const o = out.find(x => x.person === p.id); return o ? { ...p, to: Math.min(p.to, o.from) } : p; });
    const fixed = {}, interrupted = [];
    if (prev) for (const t of opts.tasks) {
      const a = prev.assign[t.id];
      if (!a || a.start >= now) continue;
      const cut = out.find(o => o.person === a.person && a.end > o.from) || down.find(d => a.bay === d.bay && a.start < d.to && a.end > d.from);
      if (cut) interrupted.push(t.id); else fixed[t.id] = a;
    }
    const ctx = { tasks: opts.tasks, people, weights: opts.weights, now, prev, down, locks: opts.locks || {}, fixed, byId: Object.fromEntries(opts.tasks.map(t => [t.id, t])) };
    const free = opts.tasks.filter(t => !fixed[t.id]);
    const r = rng(7), tries = opts.tries || 500;
    let order = [...free].sort((a, b) => a.lst - b.lst), best = build(order, ctx), bestV = grade(best, ctx), bestOrder = order;
    for (let i = 0; i < tries && bestV > 0 && free.length > 1; i++) {
      let o;
      if (i % 5 === 0) o = free.map(t => ({ t, k: t.lst - 60 * cost(t, ctx.weights) * r() + 240 * r() })).sort((a, b) => a.k - b.k).map(x => x.t);
      else {
        o = [...bestOrder];
        const stuck = best.missed.length && r() < 0.6 ? o.findIndex(t => t.id === best.missed[Math.floor(r() * best.missed.length)]) : Math.floor(r() * o.length);
        const [x] = o.splice(stuck, 1); o.splice(Math.floor(r() * (stuck + 1)), 0, x);
        if (r() < 0.4) { const a = Math.floor(r() * o.length), b = Math.floor(r() * o.length); [o[a], o[b]] = [o[b], o[a]]; }
      }
      const c = build(o, ctx), v = grade(c, ctx);
      if (v <= bestV) { best = c; bestV = v; bestOrder = o; }
    }
    return { assign: best.assign, missed: best.missed, interrupted };
  }

  // Every rule a plan must obey. Returns a list of problems; empty means valid.
  function check(p, opts) {
    const bad = [], by = Object.fromEntries(opts.tasks.map(t => [t.id, t])), pp = Object.fromEntries(opts.people.map(x => [x.id, x]));
    const all = Object.entries(p.assign).map(([id, a]) => ({ id, ...a, t: by[id] }));
    for (const a of all) {
      const h = pp[a.person];
      if (!canDo(h, a.t)) bad.push(`${a.id}: ${h.name} lacks the skill`);
      if (a.start < a.t.est || a.start > a.t.lst) bad.push(`${a.id}: outside its window`);
      if (a.start < h.from || a.end > h.to) bad.push(`${a.id}: outside ${h.name}'s hours`);
      for (const o of opts.out || []) if (o.person === a.person && a.end > o.from) bad.push(`${a.id}: ${h.name} has left`);
      for (const d of opts.down || []) if (d.bay === a.bay && a.start < d.to && a.end > d.from) bad.push(`${a.id}: ${a.bay} is down`);
      if (opts.locks && opts.locks[a.id] && opts.locks[a.id] !== a.person) bad.push(`${a.id}: lock ignored`);
    }
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
      const a = all[i], b = all[j], over = a.start < b.end && b.start < a.end;
      if (over && a.person === b.person) bad.push(`${a.id}/${b.id}: same person twice`);
      if (over && a.bay && a.bay === b.bay) bad.push(`${a.id}/${b.id}: same bay twice`);
    }
    if (Object.keys(p.assign).length + p.missed.length !== opts.tasks.length) bad.push("tasks lost");
    return bad;
  }

  function lost(p, tasks) { // project days lost, by project
    const m = {}; for (const id of p.missed) { const t = tasks.find(x => x.id === id); if (t.project && t.loss) m[t.project] = Math.max(m[t.project] || 0, t.loss); }
    return m;
  }

  function diff(a, b) {
    const ids = new Set([...Object.keys(a.assign), ...a.missed, ...Object.keys(b.assign), ...b.missed]), out = [];
    for (const id of ids) {
      const x = a.assign[id], y = b.assign[id];
      if (x && !y) out.push({ id, kind: "dropped", from: x });
      else if (!x && y) out.push({ id, kind: "added", to: y });
      else if (x && y && x.person !== y.person) out.push({ id, kind: "person", from: x, to: y });
      else if (x && y && x.bay !== y.bay) out.push({ id, kind: "bay", from: x, to: y });
      else if (x && y && x.start !== y.start) out.push({ id, kind: "time", from: x, to: y });
    }
    return out;
  }

  /* Who has to know. The rules are plain so anyone on shift can argue with them. */
  function escalate({ safety, lostByProject, limit }) {
    const days = Object.values(lostByProject), worst = Math.max(0, ...days);
    if (safety) return { level: "leadership", why: "Someone could get hurt. Stop the bay first, then call, whatever the schedule says." };
    if (worst >= limit) return { level: "leadership", why: `A customer project loses ${worst} day${worst === 1 ? "" : "s"}. The limit for calling is ${limit}.` };
    if (worst > 0) return { level: "project lead", why: `Work slips by ${worst} day${worst === 1 ? "" : "s"}, under the ${limit}-day limit. The project lead hears it from me tonight.` };
    return { level: "my call", why: "No customer deadline is lost because of this. Fix it, log it, put it in the handoff." };
  }

  /* Repeat problems: what to do next depends on whether an SOP already exists and whether it worked. */
  function repeats(log, sops) {
    const g = {};
    for (const e of log) (g[e.cause] = g[e.cause] || []).push(e);
    return Object.entries(g).map(([cause, ev]) => {
      const sop = sops[cause], after = sop == null ? 0 : ev.filter(e => e.day > sop).length;
      const hours = ev.reduce((a, e) => a + e.min, 0) / 60, days = ev.reduce((a, e) => a + (e.loss || 0), 0);
      const next = ev.length < 2 ? "watch" : sop == null ? "write SOP" : after >= 2 ? "engineering fix" : "SOP working";
      return { cause, n: ev.length, hours, days, sop, after, next, ev };
    }).sort((a, b) => (b.days * 24 + b.hours) - (a.days * 24 + a.hours));
  }

  /* When can a new run start? Each step is due a fixed time after the start and may be a little late.
     steps:   [{name, skill, bays, after, late, dur}]   the first step is never late: it IS the start
     horizon: [{key, off, len, tasks, people, plan}]    back-to-back shifts, off = minutes from the first one
     Returns {kind:"fits"|"moves"|"blocked", place:[{step, shift, person, bay, start}], moved, at, why}             */
  function windows(steps, horizon, t) {
    return steps.map((s, i) => {
      const a = t + s.after, b = a + (i ? s.late : 0);
      return horizon.map((h, k) => ({ k, est: Math.max(0, a - h.off), lst: Math.min(h.len - s.dur, b - h.off) })).filter(w => w.est <= w.lst);
    });
  }
  function tryStart({ steps, horizon, t, weights, project, loss = 1, tries = 120 }) {
    const win = windows(steps, horizon, t), job = (s, i, w) => ({ id: "new" + i, project, name: s.name, skill: s.skill, bays: s.bays, est: w.est, lst: w.lst, dur: s.dur, loss });
    const gone = win.findIndex(w => !w.length);
    if (gone >= 0) return { kind: "blocked", at: gone, why: "handover", place: [] };
    // First try: drop it into the gaps and touch nothing.
    const extra = horizon.map(() => []), place = []; let stuck = -1, why = "";
    steps.forEach((s, i) => {
      if (stuck >= 0) return; let best = null, people = false, hands = false;
      for (const w of win[i]) { const h = horizon[w.k], all = Object.entries(h.plan.assign).map(([id, a]) => ({ ...a, gap: id.startsWith("brk-") ? 0 : GAP })).concat(extra[w.k]);
        for (const p of h.people) { if (!canDo(p, job(s, i, w))) continue; people = true;
          const lo = Math.max(w.est, p.from), hi = Math.min(w.lst, p.to - s.dur); if (lo > hi) continue;
          const mine = all.filter(b => b.person === p.id); if (slot(lo, hi, s.dur, mine, []) !== null) hands = true;
          for (const bay of s.bays) { const x = slot(lo, hi, s.dur, mine, all.filter(b => b.bay === bay).concat()); if (x !== null && (!best || h.off + x < best.abs)) best = { abs: h.off + x, k: w.k, person: p.id, bay, start: x, end: x + s.dur }; } } }
      if (best) { extra[best.k].push({ ...best, gap: GAP }); place.push({ step: i, shift: best.k, person: best.person, bay: best.bay, start: best.start }); }
      else { stuck = i; why = !people ? "skill" : hands ? "bay" : "hands"; }
    });
    if (stuck < 0) return { kind: "fits", place, moved: 0 };
    // Second try: let the planner move other work, as long as nothing new is lost. Steps near a handover may sit on either side.
    const opts = win.reduce((acc, ws) => acc.flatMap(c => ws.map(w => [...c, w])), [[]]).slice(0, 4);
    for (const c of opts) {
      const out = []; let moved = 0, ok = true;
      for (let k = 0; k < horizon.length && ok; k++) {
        const add = c.map((w, i) => w.k === k ? job(steps[i], i, w) : null).filter(Boolean); if (!add.length) continue;
        const h = horizon[k], p = plan({ tasks: [...h.tasks, ...add], people: h.people, weights, prev: h.plan, tries });
        if (p.missed.some(id => !h.plan.missed.includes(id))) { ok = false; break; }
        moved += diff(h.plan, p).filter(d => !d.id.startsWith("new")).length;
        for (const j of add) { const a = p.assign[j.id]; out.push({ step: +j.id.slice(3), shift: k, person: a.person, bay: a.bay, start: a.start }); }
      }
      if (ok) return { kind: "moves", place: out.sort((a, b) => a.step - b.step), moved };
    }
    return { kind: "blocked", at: stuck, why, place };
  }

  const api = { tryStart, plan, check, lost, diff, escalate, repeats, canDo, cost, GAP };
  if (typeof module !== "undefined") module.exports = api; else root.Engine = api;
})(typeof self !== "undefined" ? self : this);
