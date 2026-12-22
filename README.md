# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

**Status: simulation.** There is no real local agent or AI yet. Incidents, causes, checks and response times are scripted.

## Run
Open `index.html` in a browser. There is nothing to install. The 3D X loads three.js from a CDN; without internet a flat X takes its place.

## Try it
1. **Simulate login failure** on the Overview.
2. In **Sandbox**, choose **Stall payments**. The agent stops and waits for your approval.
3. In **Sandbox**, turn on **Make the next repair fail** and run any failure. A test fails, the repair is rolled back and the service stays closed. **Reset sandbox** starts over.
4. In **Sandbox**, choose **Disconnect agent** to see the dashboard without live data.
5. In **Incidents**, open a report and download it.

## Files
| File | What to change there |
| --- | --- |
| `data.js` | Services, failure scenarios and policy rules |
| `app.js` | Incident flow (`runScenario`) and rendering |
| `x3d.js` | The 3D X. Each arm is one service and breaks away when that service fails |
| `style.css` | Colours (top of the file) and layout |
| `index.html` | Page structure |

## The X
Top left is the web server, top right login, bottom left payments, bottom right the database. `armGap` in `app.js` decides how far an arm is out: fully when the service fails, closer with every check that passes, closed once the repair is proven.

While the agent works, the X turns into what is happening (`shapeNow` in `app.js`): a magnifying glass while it looks for the cause, a padlock when access is closed, a question mark when it needs you, a gear during the repair, then the X again, one part for each check that passes. The shapes are small drawings in `SHAPES` in `x3d.js`.

## Connecting a real agent
`runScenario` in `app.js` plays an incident with timers. Replace those timers with events from the agent, and update:
- `state.status[service]`: `ok`, `down` or `guard` (blocked safely)
- `state.series[service]`: response times in ms, `null` when there is no response
- `inc.status`: `detected`, `analyzing`, `containing`, `awaiting_approval`, `repairing`, `verifying`, `resolved`, `rejected` or `escalated`
- `inc.failed`: `true` when a check has failed
- `state.agent`: `online` and `lastSeen`, through `setAgent()`
- `inc.passed`: how many checks have passed

Then call `render()`. Wrap any new text from logs or AI in `esc()` before adding it to the page.
