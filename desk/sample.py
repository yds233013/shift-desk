"""The sample lab. Every project, person, bay and incident here is made up, and the app says so on every page."""

def h(hh, mm=0):
    return hh * 60 + mm


PROJECTS = [
    # code, what, customer kind, priority, lead
    ("Heron", "Antibody binding screen", "Biopharma", "high", "R. Okafor"),
    ("Juniper", "Gene-editing screen", "Biopharma", "high", "S. Patel"),
    ("Cobalt", "Protein expression panel", "Biopharma", "normal", "M. Chen"),
    ("Marlin", "Cell line stability, week 9", "Biopharma", "high", "A. Duarte"),
    ("Sable", "Assay transfer", "Government", "normal", "K. Ito"),
    ("Wren", "Method development", "Academic", "low", "J. Novak"),
]

BAYS = [
    ("B1", "Plate handler 1", ["liquid"]),
    ("B2", "Plate handler 2", ["liquid"]),
    ("B3", "Culture cell A", ["culture"]),
    ("B4", "Culture cell B", ["culture"]),
    ("B5", "Expression line", ["liquid", "robot"]),
    ("B6", "Imaging station", ["assay", "robot"]),
    ("B7", "Plate reader", ["assay"]),
    ("B8", "Method bench", ["liquid", "robot"]),
]
SKILL_BAYS = {"culture": ["B3", "B4"], "liquid": ["B1", "B2", "B5", "B8"], "assay": ["B6", "B7"], "robot": ["B5", "B6", "B8"]}

PEOPLE = {
    # key: name, skills, home projects
    "ana": ("Ana R.", ["culture", "assay"], ["Marlin", "Wren"]),
    "dev": ("Dev K.", ["liquid", "robot"], ["Heron"]),
    "mei": ("Mei L.", ["culture", "liquid"], ["Juniper"]),
    "tom": ("Tomás G.", ["robot", "assay"], ["Cobalt"]),
    "zoe": ("Zoe B.", ["assay", "liquid", "culture"], ["Sable"]),
    "priya": ("Priya S.", ["culture", "assay"], ["Marlin"]),
    "luis": ("Luis M.", ["liquid", "robot"], ["Heron"]),
    "hana": ("Hana W.", ["culture", "liquid"], ["Juniper"]),
    "ben": ("Ben O.", ["robot", "assay"], ["Cobalt"]),
    "kofi": ("Kofi A.", ["assay", "liquid"], ["Sable"]),
    "ivy": ("Ivy C.", ["liquid", "culture", "robot"], ["Wren"]),
}

# crews: (person key, from minute, to minute)
NIGHT_CREW = [("ana", 0, 720), ("dev", 0, 720), ("mei", 0, 720), ("tom", 0, 720), ("zoe", 0, 600)]
LEAN_NIGHT_CREW = [("dev", 0, 720), ("mei", 0, 720), ("tom", 0, 720)]
DAY_CREW = [("priya", 0, 600), ("luis", 0, 720), ("hana", 0, 720), ("ben", 0, 720), ("kofi", 0, 720), ("ivy", 120, 720)]
WEEKEND_CREW = [("ana", 0, 720), ("luis", 0, 720), ("zoe", 0, 720)]

# jobs: project, name, skill, bays, earliest, latest start, minutes, days lost if missed
NIGHT_JOBS = [
    ("Heron", "Load binding plates, batch 1", "liquid", ["B1", "B2"], h(0, 15), h(1), 45, 1),
    ("Heron", "Read plates, batch 1", "assay", ["B7"], h(3), h(3, 45), 30, 2),
    ("Heron", "Load binding plates, batch 2", "liquid", ["B1", "B2"], h(5), h(6), 45, 1),
    ("Heron", "Read plates, batch 2", "assay", ["B7"], h(8), h(8, 45), 30, 2),
    ("Juniper", "Transfect 12 plates", "culture", ["B3"], h(1), h(1, 45), 75, 6),
    ("Juniper", "Media change after transfection", "culture", ["B3", "B4"], h(6, 30), h(7, 15), 60, 6),
    ("Juniper", "Prep sequencing plates", "liquid", ["B2", "B5"], h(8), h(10), 60, 1),
    ("Cobalt", "Induce expression", "liquid", ["B5"], h(0, 30), h(1, 30), 40, 2),
    ("Cobalt", "Swap worn gripper pads", "robot", ["B5"], h(2), h(4), 40, 1),
    ("Cobalt", "Harvest and spin down", "liquid", ["B5"], h(6), h(7), 50, 3),
    ("Marlin", "Feed flasks, set A", "culture", ["B4"], h(2), h(3), 60, 9),
    ("Marlin", "Feed flasks, set B", "culture", ["B4"], h(3), h(4, 30), 60, 9),
    ("Marlin", "Count cells and image", "assay", ["B6"], h(5), h(6, 30), 45, 2),
    ("Sable", "Calibrate pipetting arm", "robot", ["B8"], h(0, 15), h(2), 45, 1),
    ("Sable", "Run control plate", "liquid", ["B8"], h(2, 30), h(4), 40, 2),
    ("Sable", "Readout and sign-off", "assay", ["B6", "B7"], h(5), h(7), 40, 2),
    ("Wren", "Teach new plate pickup", "robot", ["B6", "B8"], h(4), h(9), 60, 0.5),
    ("Wren", "Test run, new method", "liquid", ["B2", "B8"], h(6), h(10), 50, 0.5),
]
LEAN_NIGHT_JOBS = [
    ("Heron", "Load binding plates, batch 4", "liquid", ["B1", "B2"], h(0, 30), h(1, 30), 45, 1),
    ("Heron", "Read plates, batch 4", "assay", ["B7"], h(3, 30), h(4, 15), 30, 2),
    ("Juniper", "Media change, 24 plates", "culture", ["B3"], h(1), h(2), 90, 6),
    ("Marlin", "Feed flasks, set A", "culture", ["B4"], h(2), h(3), 60, 9),
    ("Marlin", "Feed flasks, set B", "culture", ["B4"], h(3), h(4, 30), 60, 9),
    ("Cobalt", "Start expression, plate 2", "liquid", ["B5"], h(2), h(3), 40, 2),
    ("Cobalt", "Harvest and spin down", "liquid", ["B5"], h(8), h(9), 50, 3),
    ("Sable", "Overnight readout", "assay", ["B6", "B7"], h(6), h(8), 40, 2),
]
DAY_JOBS = [
    ("Heron", "Load binding plates, batch 3", "liquid", ["B1", "B2"], h(0, 15), h(1, 15), 45, 1),
    ("Heron", "Read plates, batch 3", "assay", ["B7"], h(3), h(3, 45), 30, 2),
    ("Heron", "Pick top binders", "liquid", ["B1"], h(5), h(8), 60, 1),
    ("Juniper", "Check editing under scope", "culture", ["B3"], h(0, 30), h(2), 45, 2),
    ("Juniper", "Split cells, 24 plates", "culture", ["B3", "B4"], h(2, 30), h(3, 30), 90, 6),
    ("Juniper", "Load sequencer", "liquid", ["B2"], h(6), h(8), 50, 2),
    ("Cobalt", "Purify 48 samples", "liquid", ["B5"], h(1), h(2, 30), 90, 3),
    ("Cobalt", "Yield readout", "assay", ["B6"], h(4), h(5), 40, 2),
    ("Marlin", "Feed flasks, set A", "culture", ["B4"], h(1), h(2), 60, 9),
    ("Marlin", "Feed flasks, set B", "culture", ["B4"], h(5), h(6), 60, 9),
    ("Marlin", "Freeze backup vials", "culture", ["B4"], h(7), h(8, 30), 45, 4),
    ("Sable", "Customer demo run", "liquid", ["B8"], h(3), h(3, 30), 60, 3),
    ("Sable", "Second control plate", "assay", ["B7"], h(6), h(9), 40, 2),
    ("Cobalt", "Monthly arm service", "robot", ["B5"], h(7), h(9), 75, 1),
    ("Wren", "Teach tube uncapping", "robot", ["B6", "B8"], h(4, 30), h(9), 75, 0.5),
    ("Wren", "Test run, new method", "liquid", ["B2", "B8"], h(7), h(10), 50, 0.5),
]
WEEKEND_JOBS = [
    ("Heron", "Load binding plates, batch 9", "liquid", ["B1", "B2"], h(0, 30), h(2), 45, 1),
    ("Heron", "Read plates, batch 9", "assay", ["B7"], h(3, 30), h(4, 30), 30, 2),
    ("Juniper", "Media change, 24 plates", "culture", ["B3"], h(2), h(3), 75, 6),
    ("Juniper", "Harvest for sequencing", "culture", ["B3"], h(8), h(9), 60, 3),
    ("Cobalt", "Harvest and spin down", "liquid", ["B5"], h(4), h(5, 30), 50, 3),
    ("Cobalt", "Restart stalled arm check", "robot", ["B5"], h(1), h(3), 40, 1),
    ("Marlin", "Feed flasks, set A", "culture", ["B4"], h(2), h(3), 60, 9),
    ("Marlin", "Feed flasks, set B", "culture", ["B4"], h(3), h(4, 30), 60, 9),
    ("Sable", "Long-run readout", "assay", ["B6", "B7"], h(6), h(8), 40, 2),
    ("Wren", "Overnight method test", "liquid", ["B2", "B8"], h(5), h(10), 50, 0.5),
]


def roster(local_start):
    """Which crew and job list a shift gets, from its weekday and start hour (the weekly roster)."""
    wd, night = local_start.weekday(), local_start.hour >= 12
    if wd >= 5 or (wd == 4 and night):
        return WEEKEND_CREW, WEEKEND_JOBS
    if night and wd == 2:
        return LEAN_NIGHT_CREW, LEAN_NIGHT_JOBS
    return (NIGHT_CREW, NIGHT_JOBS) if night else (DAY_CREW, DAY_JOBS)


# Recurring problems. sign = how it shows up first. keywords = how the note reader spots it without Claude.
CAUSES = [
    ("lid", "Plate lid sticks to gripper", "B3", "Arm drops or tilts a plate when a lid comes up with it",
     "Check for lid-off with the wrist camera before the arm moves, and pause if the lid is still attached",
     ["lid", "gripper", "tilt", "dropped", "drop", "plate fell", "plate tilted"]),
    ("tips", "Tip rack runs out mid-run", "B1", "Run stops overnight waiting for tips",
     "Work out tips needed from the protocol and refuse to start a run that will come up short",
     ["tip", "tips", "rack empty", "out of tips"]),
    ("incub", "Incubator door fails to seal", "B4", "CO2 drifts after a door cycle",
     "Alarm on CO2 slope within 3 minutes of a door cycle instead of waiting for the level limit",
     ["incubator", "co2", "door", "seal"]),
    ("barcode", "Barcode won't read", "B7", "Reader rejects a plate",
     "Print labels on the matte stock and check them when they are applied", ["barcode", "label", "scan", "reader"]),
    ("handoff", "Step missed at shift change", "Whole lab", "Both shifts thought the other one had it",
     "Show one named owner for every open job at shift change, and block sign-off until each is accepted",
     ["handoff", "shift change", "nobody did", "thought", "missed step"]),
    ("sensor", "Liquid level sensor false alarm", "B2", "Run pauses with a full reservoir",
     "Recalibrate after every reservoir swap", ["sensor", "level", "reservoir", "false alarm"]),
]
SOPS = {
    # cause: (day the SOP went live, counted back from today, steps)
    "lid": (22, ["Pause the arm from the bay screen, not the E-stop", "Open the bay once the light is white",
                 "Look at the deck: dry plate means re-seat it, wet plate means stop and quarantine",
                 "Wipe the gripper pads, run the empty pickup test twice", "Resume from the last confirmed step"]),
    "barcode": (16, ["Wipe the label and retry once", "Type the plate ID in by hand, second person confirms",
                     "Flag the plate for a new label at shift end"]),
    "handoff": (12, ["Outgoing lead reads out every open job", "Incoming lead repeats name and time back",
                     "Nobody leaves until each job has one name"]),
}
# Past incidents: (days ago, cause, hands-on minutes, {project: days lost}, safety, note)
HISTORY = [
    (28, "lid", 50, {}, False, "Plate tilted on B3, dry. Re-seated."),
    (25, "lid", 65, {"Heron": 1}, False, "Wet plate on B3, quarantined one batch."),
    (18, "lid", 40, {}, False, "Lid came up with the plate, caught on camera replay."),
    (13, "lid", 55, {"Heron": 1}, False, "Gripper lifted the lid again, lost a Heron read window."),
    (7, "lid", 45, {}, False, "Pads worn again, plate tilted."),
    (2, "lid", 70, {"Juniper": 2}, True, "Juniper plate dropped at 03:10, media on the deck. Bay stopped."),
    (26, "tips", 80, {"Heron": 1}, False, "Run stopped at 02:00 waiting for tips, found at 05:30."),
    (19, "tips", 60, {"Cobalt": 1}, False, "Short by one tip rack."),
    (10, "tips", 75, {}, False, "Out of tips, caught by night lead."),
    (3, "tips", 60, {"Heron": 1}, False, "New protocol used more tips, rack empty at 01:40."),
    (24, "incub", 45, {}, False, "Incubator door seal re-seated by hand."),
    (15, "incub", 120, {"Marlin": 3}, False, "CO2 low for 50 minutes after door cycle."),
    (4, "incub", 60, {}, False, "Door would not seal, moved plates to spare."),
    (27, "barcode", 15, {}, False, "Barcode did not scan."), (23, "barcode", 10, {}, False, "Label smudged."),
    (21, "barcode", 15, {}, False, "Reader rejected plate."), (17, "barcode", 10, {}, False, "Barcode did not scan."),
    (8, "barcode", 10, {}, False, "Label peeled."),
    (22, "handoff", 30, {"Marlin": 2}, False, "Feed done 3 hours late, both shifts thought the other had it."),
    (14, "handoff", 25, {"Heron": 1}, False, "Two people did the same read at shift change."),
    (11, "handoff", 10, {}, False, "Missed step at shift change, caught at 07:20."),
    (9, "sensor", 20, {}, False, "Level sensor false alarm on B2."),
]
