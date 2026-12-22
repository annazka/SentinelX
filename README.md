# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

**Status: simulation.** There is no real local agent or AI yet. Incidents, causes, checks and response times are scripted.

## Run
Open `index.html` in a browser. There is nothing to install.

## Try it
1. **Simulate login failure** on the Overview.
2. In **Sandbox**, choose **Stall payments**. The agent stops and waits for your approval.
3. In **Incidents**, open a report and download it.

## Files
| File | What to change there |
| --- | --- |
| `data.js` | Services, failure scenarios and policy rules |
| `app.js` | Incident flow (`runScenario`) and rendering |
| `style.css` | Colours (top of the file) and layout |
| `index.html` | Page structure |

## Connecting a real agent
`runScenario` in `app.js` plays an incident with timers. Replace those timers with events from the agent, and update:
- `state.status[service]`: `ok`, `down` or `guard` (blocked safely)
- `state.series[service]`: response times in ms, `null` when there is no response
- `inc.step`: 0 detect, 1 diagnose, 2 contain, 3 repair, 4 verify, 5 finished
- `inc.passed`: how many checks have passed

Then call `render()`. Wrap any new text from logs or AI in `esc()` before adding it to the page.
