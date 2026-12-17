/* Sample lab. Every project, person, robot bay and incident here is made up. */
(function (root) {
  const projects = {
    Heron:   { what: "Antibody binding screen",     kind: "Biopharma", weight: 3 },
    Juniper: { what: "Gene-editing screen",         kind: "Biopharma", weight: 3 },
    Cobalt:  { what: "Protein expression panel",    kind: "Biopharma", weight: 2 },
    Marlin:  { what: "Cell line stability, week 9", kind: "Biopharma", weight: 3 },
    Sable:   { what: "Assay transfer",              kind: "Government", weight: 2 },
    Wren:    { what: "Method development",          kind: "Academic",  weight: 1 },
  };
  const skills = { culture: "Cell culture", liquid: "Liquid handling", robot: "Robot recovery", assay: "Assay and readout" };
  const h = (hh, mm = 0) => hh * 60 + mm;
  // [id, project, name, skill, bays, earliest, latest start, minutes, days lost if missed]
  const T = a => a.map(([id, project, name, skill, bays, est, lst, dur, loss]) => ({ id, project, name, skill, bays, est, lst, dur, loss }));
  const brk = (people) => people.map(p => ({ id: "brk-" + p.id, project: null, name: "Break", skill: null, bays: ["K1", "K2"], est: p.from + (p.to - p.from) * .33 | 0, lst: p.from + (p.to - p.from) * .62 | 0, dur: 30, loss: .4, who: p.id }));
  const P = a => a.map(([id, name, sk, from, to, home]) => ({ id, name, skills: sk, from, to, home }));

  const nightP = P([
    ["ana", "Ana R.",   ["culture", "assay"],            0, 720, ["Marlin", "Wren"]],
    ["dev", "Dev K.",   ["liquid", "robot"],             0, 720, ["Heron"]],
    ["mei", "Mei L.",   ["culture", "liquid"],           0, 720, ["Juniper"]],
    ["tom", "Tomás G.", ["robot", "assay"],              0, 720, ["Cobalt"]],
    ["zoe", "Zoe B.",   ["assay", "liquid", "culture"],  0, 600, ["Sable"]],
  ]);
  const night = {
    key: "night", label: "Tuesday night", start: 19, len: 720, people: nightP,
    tasks: T([
      ["H1", "Heron",   "Load binding plates, batch 1", "liquid",  ["B1", "B2"], h(0, 15), h(1),     45, 1],
      ["H2", "Heron",   "Read plates, batch 1",         "assay",   ["B7"],       h(3),     h(3, 45), 30, 2],
      ["H3", "Heron",   "Load binding plates, batch 2", "liquid",  ["B1", "B2"], h(5),     h(6),     45, 1],
      ["H4", "Heron",   "Read plates, batch 2",         "assay",   ["B7"],       h(8),     h(8, 45), 30, 2],
      ["J1", "Juniper", "Transfect 12 plates",          "culture", ["B3"],       h(1),     h(1, 45), 75, 6],
      ["J2", "Juniper", "Media change after transfection", "culture", ["B3", "B4"], h(6, 30), h(7, 15), 60, 6],
      ["J3", "Juniper", "Prep sequencing plates",       "liquid",  ["B2", "B5"], h(8),     h(10),    60, 1],
      ["C1", "Cobalt",  "Induce expression",            "liquid",  ["B5"],       h(0, 30), h(1, 30), 40, 2],
      ["C2", "Cobalt",  "Swap worn gripper pads",       "robot",   ["B5"],       h(2),     h(4),     40, 1],
      ["C3", "Cobalt",  "Harvest and spin down",        "liquid",  ["B5"],       h(6),     h(7),     50, 3],
      ["M1", "Marlin",  "Feed flasks, set A",           "culture", ["B4"],       h(2),     h(3),     60, 9],
      ["M2", "Marlin",  "Feed flasks, set B",           "culture", ["B4"],       h(3),     h(4, 30), 60, 9],
      ["M3", "Marlin",  "Count cells and image",        "assay",   ["B6"],       h(5),     h(6, 30), 45, 2],
      ["S1", "Sable",   "Calibrate pipetting arm",      "robot",   ["B8"],       h(0, 15), h(2),     45, 1],
      ["S2", "Sable",   "Run control plate",            "liquid",  ["B8"],       h(2, 30), h(4),     40, 2],
      ["S3", "Sable",   "Readout and sign-off",         "assay",   ["B6", "B7"], h(5),     h(7),     40, 2],
      ["W1", "Wren",    "Teach new plate pickup",       "robot",   ["B6", "B8"], h(4),     h(9),     60, 0.5],
      ["W2", "Wren",    "Test run, new method",         "liquid",  ["B2", "B8"], h(6),     h(10),    50, 0.5],
    ]),
  };
  const dayP = P([
    ["ana", "Priya S.", ["culture", "assay"],            0, 600, ["Marlin"]],
    ["dev", "Luis M.",  ["liquid", "robot"],             0, 720, ["Heron"]],
    ["mei", "Hana W.",  ["culture", "liquid"],           0, 720, ["Juniper"]],
    ["tom", "Ben O.",   ["robot", "assay"],              0, 720, ["Cobalt"]],
    ["zoe", "Kofi A.",  ["assay", "liquid"],             0, 720, ["Sable"]],
    ["ivy", "Ivy C.",   ["liquid", "culture", "robot"],  120, 720, ["Wren"]],
  ]);
  const day = {
    key: "day", label: "Wednesday day", start: 7, len: 720, people: dayP,
    tasks: T([
      ["H5", "Heron",   "Load binding plates, batch 3", "liquid",  ["B1", "B2"], h(0, 15), h(1, 15), 45, 1],
      ["H6", "Heron",   "Read plates, batch 3",         "assay",   ["B7"],       h(3),     h(3, 45), 30, 2],
      ["H7", "Heron",   "Pick top binders",             "liquid",  ["B1"],       h(5),     h(8),     60, 1],
      ["J4", "Juniper", "Check editing under scope",    "culture", ["B3"],       h(0, 30), h(2),     45, 2],
      ["J5", "Juniper", "Split cells, 24 plates",       "culture", ["B3", "B4"], h(2, 30), h(3, 30), 90, 6],
      ["J6", "Juniper", "Load sequencer",               "liquid",  ["B2"],       h(6),     h(8),     50, 2],
      ["C4", "Cobalt",  "Purify 48 samples",            "liquid",  ["B5"],       h(1),     h(2, 30), 90, 3],
      ["C5", "Cobalt",  "Yield readout",                "assay",   ["B6"],       h(4),     h(5),     40, 2],
      ["M4", "Marlin",  "Feed flasks, set A",           "culture", ["B4"],       h(1),     h(2),     60, 9],
      ["M5", "Marlin",  "Feed flasks, set B",           "culture", ["B4"],       h(5),     h(6),     60, 9],
      ["M6", "Marlin",  "Freeze backup vials",          "culture", ["B4"],       h(7),     h(8, 30), 45, 4],
      ["S4", "Sable",   "Customer demo run",            "liquid",  ["B8"],       h(3),     h(3, 30), 60, 3],
      ["S5", "Sable",   "Second control plate",         "assay",   ["B7"],       h(6),     h(9),     40, 2],
      ["R1", "Cobalt",  "Monthly arm service",          "robot",   ["B5"],       h(7),     h(9),     75, 1],
      ["W3", "Wren",    "Teach tube uncapping",         "robot",   ["B6", "B8"], h(4, 30), h(9),     75, 0.5],
      ["W4", "Wren",    "Test run, new method",         "liquid",  ["B2", "B8"], h(7),     h(10),    50, 0.5],
    ]),
  };
  const satP = P([
    ["ana", "Ana R.",   ["culture", "assay"],            0, 720, ["Marlin", "Heron"]],
    ["dev", "Luis M.",  ["liquid", "robot"],             0, 720, ["Juniper", "Cobalt"]],
    ["zoe", "Zoe B.",   ["assay", "liquid", "culture"],  0, 720, ["Sable"]],
  ]);
  const sat = {
    key: "sat", label: "Saturday night", start: 19, len: 720, people: satP,
    tasks: T([
      ["H8", "Heron",   "Load binding plates, batch 9", "liquid",  ["B1", "B2"], h(0, 30), h(2),     45, 1],
      ["H9", "Heron",   "Read plates, batch 9",         "assay",   ["B7"],       h(3, 30), h(4, 30), 30, 2],
      ["J7", "Juniper", "Media change, 24 plates",      "culture", ["B3"],       h(2),     h(3),     75, 6],
      ["J8", "Juniper", "Harvest for sequencing",       "culture", ["B3"],       h(8),     h(9),     60, 3],
      ["C6", "Cobalt",  "Harvest and spin down",        "liquid",  ["B5"],       h(4),     h(5, 30), 50, 3],
      ["C7", "Cobalt",  "Restart stalled arm check",    "robot",   ["B5"],       h(1),     h(3),     40, 1],
      ["M7", "Marlin",  "Feed flasks, set A",           "culture", ["B4"],       h(2),     h(3),     60, 9],
      ["M8", "Marlin",  "Feed flasks, set B",           "culture", ["B4"],       h(3),     h(4, 30), 60, 9],
      ["S6", "Sable",   "Long-run readout",             "assay",   ["B6", "B7"], h(6),     h(8),     40, 2],
      ["W5", "Wren",    "Overnight method test",        "liquid",  ["B2", "B8"], h(5),     h(10),    50, 0.5],
    ]),
  };
  const wed = { key: "wed", label: "Wednesday night", start: 19, len: 720, people: nightP.filter(p => ["dev", "mei", "tom"].includes(p.id)), /* a lean crew */ tasks: T([
      ["H10", "Heron",   "Load binding plates, batch 4", "liquid",  ["B1", "B2"], h(0, 30), h(1, 30), 45, 1],
      ["H11", "Heron",   "Read plates, batch 4",         "assay",   ["B7"],       h(3, 30), h(4, 15), 30, 2],
      ["J9",  "Juniper", "Media change, 24 plates",      "culture", ["B3"],       h(1),     h(2),     90, 6],
      ["M9",  "Marlin",  "Feed flasks, set A",           "culture", ["B4"],       h(2),     h(3),     60, 9],
      ["M10", "Marlin",  "Feed flasks, set B",           "culture", ["B4"],       h(3),     h(4, 30), 60, 9],
      ["C8",  "Cobalt",  "Start expression, plate 2",    "liquid",  ["B5"],       h(2),     h(3),     40, 2],
      ["C9",  "Cobalt",  "Harvest and spin down",        "liquid",  ["B5"],       h(8),     h(9),     50, 3],
      ["S7",  "Sable",   "Overnight readout",            "assay",   ["B6", "B7"], h(6),     h(8),     40, 2],
    ]) };
  const thu = { key: "thu", label: "Thursday day", start: 7, len: 720, people: dayP, tasks: T([
      ["H12", "Heron",   "Pick top binders, round 2",    "liquid",  ["B1"],       h(1),     h(3),     60, 1],
      ["J10", "Juniper", "Split cells, 24 plates",       "culture", ["B3"],       h(2),     h(3),     90, 6],
      ["J11", "Juniper", "Load sequencer",               "liquid",  ["B2"],       h(6),     h(8),     50, 2],
      ["C10", "Cobalt",  "Purify 48 samples",            "liquid",  ["B5"],       h(1, 30), h(3),     90, 3],
      ["M11", "Marlin",  "Feed flasks, set A",           "culture", ["B4"],       h(1),     h(2),     60, 9],
      ["M12", "Marlin",  "Feed flasks, set B",           "culture", ["B4"],       h(5),     h(6),     60, 9],
      ["S8",  "Sable",   "Control plate 3",              "assay",   ["B7"],       h(4),     h(7),     40, 2],
      ["W6",  "Wren",    "Teach lid handling",           "robot",   ["B6", "B8"], h(2),     h(9),     75, 0.5],
    ]) };
  for (const s of [night, day, wed, thu, sat]) s.tasks.push(...brk(s.people));

  // Runs you might want to start. after = hours since the start, late = minutes it can wait.
  const skillBays = { culture: ["B3", "B4"], liquid: ["B1", "B2", "B5", "B8"], assay: ["B6", "B7"], robot: ["B5", "B6", "B8"] };
  const Q = a => a.map(([name, skill, after, late, dur]) => ({ name, skill, after, late, dur }));
  const runs = {
    edit: { who: "Juniper", name: "Gene-editing run, 24 hours", loss: 4, steps: Q([["Plate the cells", "culture", 0, 0, 60], ["Transfect", "culture", 4, 30, 60], ["Change media", "culture", 10, 45, 45], ["Image and count", "assay", 24, 60, 40]]) },
    expr: { who: "Cobalt", name: "Protein expression, 18 hours", loss: 3, steps: Q([["Start the culture", "liquid", 0, 0, 30], ["Add inducer", "liquid", 3, 20, 30], ["Harvest and spin", "liquid", 15, 45, 50], ["Yield readout", "assay", 18, 90, 40]]) },
    bind: { who: "Heron", name: "Antibody binding, 6 hours", loss: 2, steps: Q([["Load plates", "liquid", 0, 0, 45], ["Wash and add detector", "liquid", 2, 15, 30], ["Read plates", "assay", 3, 15, 30], ["Repeat read", "assay", 6, 30, 30]]) },
  };

  // Last 30 days. day 30 = yesterday. min = hands-on minutes spent. loss = project days lost.
  const causes = {
    lid:     { name: "Plate lid sticks to gripper",          bay: "Bay 3", first: "Arm drops or tilts a plate when a lid comes up with it", check: ["Pause the arm from the bay screen, not the E-stop", "Open the bay once the light is white", "Look at the deck: dry plate means re-seat it, wet plate means stop and quarantine", "Wipe the gripper pads, run the empty pickup test twice", "Resume from the last confirmed step"], fix: "Check for lid-off with the wrist camera before the arm moves, and pause if the lid is still attached" },
    tips:    { name: "Tip rack runs out mid-run",            bay: "Bay 1", first: "Run stops overnight waiting for tips", check: ["Read the tips needed from the run sheet", "Load that number plus one full rack", "Photograph the deck and attach it to the run", "Start only when the count on screen matches the deck"], fix: "Work out tips needed from the protocol and refuse to start a run that will come up short" },
    incub:   { name: "Incubator door fails to seal",         bay: "Bay 4", first: "CO₂ drifts after a door cycle", check: ["Check the CO₂ reading, note the time", "Close by hand, hold 5 seconds, re-read", "If it drifts again within 10 minutes, move plates to the spare incubator", "Tell the project lead how long cells were out of range"], fix: "Alarm on CO₂ slope within 3 minutes of a door cycle instead of waiting for the level limit" },
    barcode: { name: "Barcode won't read",                   bay: "Bay 7", first: "Reader rejects a plate", check: ["Wipe the label and retry once", "Type the plate ID in by hand, second person confirms", "Flag the plate for a new label at shift end"], fix: "Print labels on the matte stock and check them when they are applied" },
    handoff: { name: "Step missed at shift change",          bay: "Whole lab", first: "Both shifts thought the other one had it", check: ["Outgoing lead reads out every open job", "Incoming lead repeats name and time back", "Nobody leaves until each job has one name"], fix: "Show one named owner for every open job at shift change, and block sign-off until each is accepted" },
    sensor:  { name: "Liquid level sensor false alarm",      bay: "Bay 2", first: "Run pauses with a full reservoir", check: ["Look at the reservoir", "Wipe the sensor, restart"], fix: "Recalibrate after every reservoir swap" },
  };
  const E = (day, cause, min, loss, note) => ({ day, cause, min, loss, note });
  const log = [
    E(2, "lid", 50, 0, "Plate tilted, dry. Re-seated."), E(5, "lid", 65, 1, "Wet plate, quarantined one batch."), E(12, "lid", 40, 0, "Caught on camera replay."), E(17, "lid", 55, 1, "Lost a Heron read window."), E(23, "lid", 45, 0, "Pads worn again."), E(28, "lid", 70, 2, "Juniper plate dropped at 03:10."),
    E(4, "tips", 80, 1, "Stopped at 02:00, found at 05:30."), E(11, "tips", 60, 1, "Short by one rack."), E(20, "tips", 75, 0, "Caught by night lead."), E(27, "tips", 60, 1, "New protocol used more tips."),
    E(6, "incub", 45, 0, "Seal re-seated by hand."), E(15, "incub", 120, 3, "CO₂ low for 50 minutes."), E(26, "incub", 60, 0, "Moved to spare."),
    E(3, "barcode", 15, 0, ""), E(7, "barcode", 10, 0, ""), E(9, "barcode", 15, 0, ""), E(13, "barcode", 10, 0, ""), E(22, "barcode", 10, 0, ""),
    E(8, "handoff", 30, 2, "Feed done 3 hours late."), E(16, "handoff", 25, 1, "Two people did the same read."), E(19, "handoff", 10, 0, ""),
    E(21, "sensor", 20, 0, ""),
  ];
  const sops = { lid: 8, barcode: 14, handoff: 18 }; // day the SOP went live

  const api = { projects, skills, shifts: { night, day, wed, thu, sat }, horizon: ["night", "day", "wed", "thu"], runs, skillBays, brk, causes, log, sops };
  if (typeof module !== "undefined") module.exports = api; else root.Lab = api;
})(typeof self !== "undefined" ? self : this);
