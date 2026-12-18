# Shift Desk

Shift planning and incident handling for a lab that runs robots around the clock: day, night and weekend shifts,
what to do when something breaks mid-shift, and turning problems that keep coming back into SOPs and engineering work.

It starts empty. The lab sets itself up in the app: skills, bays, people, projects, the weekly shift pattern and the
recurring work. From then on every shift is built and planned automatically.

## Getting started

1. Open the app. The first visit asks for the lab name, time zone and the first account (the owner).
2. **Lab setup** walks through the rest, with a checklist:
   - **Skills**: the kinds of work that need a trained person (e.g. cell culture, liquid handling, robot recovery).
   - **Bays**: workcells, instruments and benches, with the skills each can do. One job per bay at a time.
   - **People**: everyone who works shifts and their skills. Several can be pasted in at once.
   - **Projects**: customer and internal programs. Priority decides what gives way first when not everything fits.
   - **Shift pattern**: shift times (e.g. Day 07:00, Night 19:00, Weekend), which days they run, and who normally
     works each one, on which days and for which hours.
   - **Recurring work**: jobs that happen on a shift every time (feeds, plate reads, calibrations), with the window
     they have to start in, how long they take, the skill they need and what a miss costs.
   - **Run types** (optional): multi-step runs whose later steps land on later shifts.
   - **Problem types** (optional): known recurring problems. New ones can also be named while logging an incident.
   - **Team**: logins for leads, technicians, project leads and leadership. Each gets a one-time password and picks
     their own at first sign-in.
3. Shifts for the next two days appear under **Shifts**, each with a plan. Change the pattern and the shifts that
   haven't started are rebuilt; a shift changed by hand is left alone.

## Pages

| Page | What it's for |
|---|---|
| **Today** | The running shift: who is doing what, on which bay, what's due in the next two hours, open incidents, problems that need an SOP or an engineering fix. Mark jobs done. |
| **Shifts** | Every shift and its plan. Add or remove crew, add a one-off job, change the lead; the shift is re-planned and the new version published. **What if** someone leaves at 02:00 or a bay goes down until 04:00: see what moves and what each project loses before changing anything. Every published plan is kept. |
| **Shift brief / Handoff** | The start-of-shift brief is built from the plan and the last handoff. The end-of-shift handoff is drafted from the jobs and incidents, and the next lead can't accept it until every open job has one named owner. |
| **Coverage check** | Re-plans a shift as if each person didn't come in, to show who needs a backup before it starts. |
| **Incidents** | Write what happened in plain words. The desk reads the note (problem type, bay, safety, who is leaving), re-plans the rest of the shift and says who has to know: the shift lead, the project lead, or leadership (anyone could get hurt, or a project loses the set number of days or more). |
| **Escalations** | Leadership's inbox: only what crosses the line. The new plan can't go live until they decide. |
| **Repeat problems / SOPs** | Last 30 days, worst first. Twice with no SOP: write one. Twice more after the SOP: the procedure isn't enough, so a request goes to engineering with the numbers, tracked until it ships. Every SOP version is kept. |
| **Projects** | One card per project for project team meetings: done, missed, at risk on the next shifts, incidents. Priority can be changed here. |
| **Run scheduler** | For a multi-step run, checks every half hour over the next day against the real shift plans and shows which start times work, which need other work moved, and which would strand a step and why. One click books it. |
| **Lab setup / Activity** | Everything above that the planner uses; and every change, who made it and when. |

Roles: **Operations** (runs shifts and the lab setup), **Technician** (logs incidents, marks work done, writes
handoffs), **Project lead** (read-only), **Leadership** (decides escalations, can change setup). The owner account
can do everything. Each page only offers what the role may do, and the server checks again.

## How the planner works

`desk/engine.py` is plain Python with no database. It builds a plan with list scheduling plus seeded random restarts
and local search, and respects skills, working hours, job time windows, one job per bay at a time, breaks (length and
how many people at once are set in Settings) and 5 minutes between jobs. A re-plan keeps work that already started in
place unless the person left or the bay went down under it. `engine.check()` lists every rule a plan breaks; the app
refuses to publish a plan that breaks any.

## Run it locally

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and PostgreSQL.

```
createdb shiftdesk
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

Open http://localhost:8000 and create the lab.

Tests: `uv run pytest`. The planner is checked against 150 random labs, re-plans and an exhaustive search on small
labs; the app tests set up a lab through the pages and run every flow for every role. The small lab the tests use
lives in `tests/testlab.py` and never ships with the app.

## Hosting

The `Dockerfile` runs `start.sh`: migrate, build the next shifts from the pattern, then gunicorn. Set `DATABASE_URL`,
`SECRET_KEY`, `ALLOWED_HOSTS` and `DEBUG=0`. Set `SETUP_TOKEN` so only someone with that code can create the lab on
first visit. Set `ANTHROPIC_API_KEY` to have Claude read incident notes; without it, keyword rules do, and the person
logging always checks the result before saving.

`prototype/` is the first single-page version.
