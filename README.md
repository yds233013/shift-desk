# Shift Desk

A shift planner for a robot lab that runs day and night. Plan who does which job, break something, see the plan repair itself and who needs to know, then turn repeat problems into SOPs or engineering requests.

It also finds when to start a new multi-step run so every hands-on step lands when someone trained is free, shows which person each shift can't do without, and lets you enter your own jobs, people and priorities (saved in your browser).

Open `index.html` in a browser. No install, no server. `npm test` runs the planner's tests.

- `engine.js` plans a shift: skills, hours, breaks (two people at most at once), one job per bay, and start windows. It re-plans from any moment without moving work that already started.
- `data.js` is a made-up lab. No real company, person or project.
- `app.js` is the page.

Tests check 400 random labs against every rule, including breakdowns and people leaving, and compare the planner with an exhaustive search on 120 small labs (it matched on 119).

Every start time the finder offers is checked against the same rules, on the sample runs and 300 random ones.

Not used on a real shift. Start windows and days lost are typed in; a real version would read them from the protocols.
