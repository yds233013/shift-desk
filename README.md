# Shift Desk

A web app for running the floor of a lab that runs robots around the clock: day, night and weekend shifts, incidents
during the shift, and problems that keep coming back.

Everything in the sample lab (projects, people, bays, incidents) is made up, and every page says so.

Live: https://web-production-850e0d2d.up.railway.app (sign-in needed; ask me for a login).

## What it does

| Page | What you do there |
|---|---|
| **Today** | See the live shift: who is doing what, on which bay, what is due in the next two hours, open incidents, problems that need an SOP or an engineering fix. Mark jobs done. |
| **Shifts** | Every shift, with its plan. **What if** someone leaves at 02:00, or a bay goes down until 04:00? The planner re-plans from that minute, keeps work that already started, shows what moves and what each customer loses. Nothing changes until you publish it. Every published plan is kept as a version. |
| **Brief / Handoff** | The start-of-shift brief is built from the plan and the last handoff. The end-of-shift handoff is drafted from the jobs and incidents. The next shift lead can't accept it until every open job has one named owner. |
| **Who we can't lose** | Re-plans each shift as if each person never came in, to show who needs a backup before the shift starts. |
| **Incidents** | Write what happened in plain words. The desk reads the note (problem, bay, safety, who is leaving), re-plans the shift and says who has to know: *my call*, *project lead*, or *leadership* (anyone could get hurt, or a customer loses 3+ days). Leadership cases wait for a decision before the new plan can go live. |
| **Leadership** | The Head of Robotics' inbox: only what crosses the line, with everything needed to decide on one page. |
| **Repeat problems** | Last 30 days, worst first. Twice with no SOP: write one. Twice more after the SOP: the procedure is not enough, so an ask goes to engineering with the numbers. Asks are tracked until they ship. |
| **Projects** | One card per customer project for the project team meetings: done, missed, at risk on the next shifts, incidents. Priority (low / normal / high) decides who loses out first when the lab can't do everything. |
| **Start a run** | For a multi-step run (e.g. a 24-hour gene-editing run), checks every half hour over the next day against the real shift plans and shows which start times work, which need other work moved, and which would miss a step and why. One click books it into the plans. |
| **People** | Skills per person. The planner only gives a job to someone with the skill. |
| **Log** | Every change, who made it and when. |

Roles: `ops` (foundry operations, runs the shift), `tech`, `lead` (project lead, read-only), `leadership`
(decides escalations). Each page only offers the actions the role is allowed to take, and the server checks again.

## How the planner works

`desk/engine.py` is plain Python with no database. It builds a plan with list scheduling plus seeded random
restarts and local search, and respects skills, working hours, job time windows, one job per bay at a time,
breaks (at most two people on break at once) and 5 minutes between jobs. A re-plan keeps work that already started
in place unless the person left or the bay went down under it. `engine.check()` lists every rule a plan breaks;
the app refuses to publish a plan that breaks any.

## Run it

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and PostgreSQL.

```
createdb shiftdesk
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo      # prints the password for the sample users
uv run python manage.py runserver
```

Sign in as `ops_lead`, `tech`, `project_lead` or `head_robotics`.

Tests: `uv run pytest` (planner checked against 150 random labs, re-plans, an exhaustive search on small labs,
and every page and flow for every role).

Hosted: the `Dockerfile` runs `start.sh` (migrate, build the sample lab once, fill the roster, gunicorn). Set
`DATABASE_URL`, `SECRET_KEY`, `ALLOWED_HOSTS`, `DEBUG=0`, and optionally `DEMO_PASSWORD`.
Set `ANTHROPIC_API_KEY` to have Claude read incident notes; without it, keyword rules do, and the person logging
always checks the result before saving.

`prototype/` is the first single-page version.
