const $ = (id) => document.getElementById(id);
const time = () => new Date().toLocaleTimeString('en-GB');
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const service = (id) => SERVICES.find((s) => s.id === id);

// The X. One arm per service: its outline, the direction it breaks away, and the middle of the cut.
const MARK = {
  beam: [[24, 32], [96, 32], [232, 224]],
  arms: {
    web: { points: [[24, 32], [96, 32], [174.3, 142.6], [157.1, 154.9]], out: [-0.578, 0.816], cut: [165.7, 148.7], inBeam: true },
    auth: { points: [[232, 32], [173, 115.3], [160.6, 97.9]], out: [0.808, 0.589], cut: [167, 106.6] },
    payments: { points: [[24, 224], [96, 224], [141, 160.4], [117, 138.2]], out: [-0.678, -0.735], cut: [129, 149.3] },
    db: { points: [[174.3, 142.6], [232, 224], [157.1, 154.9]], out: [0.578, -0.816], cut: [165.7, 148.7], inBeam: true },
  },
};
const polygon = (points, attrs = '') => `<path d="M${points.map((p) => p.join(' ')).join('L')}Z" ${attrs}/>`;

// A flat X. gaps: how far each arm is out, 0 to 1.
function flatX(gaps) {
  const arms = Object.entries(MARK.arms).map(([id, a]) => {
    const g = gaps[id] || 0;
    return polygon(a.points, `class="${g ? 'broken' : ''}" transform="translate(${(a.out[0] * g * 30).toFixed(1)} ${(-a.out[1] * g * 30).toFixed(1)})"`);
  });
  const whole = !gaps.web && !gaps.db;
  return `<svg viewBox="-6 2 268 252">${whole ? polygon(MARK.beam) + arms[1] + arms[2] : arms.join('')}</svg>`;
}

const state = {
  selected: 'auth',
  status: Object.fromEntries(SERVICES.map((s) => [s.id, 'ok'])),
  series: Object.fromEntries(SERVICES.map((s) => [s.id, Array.from({ length: 60 }, () => jitter(s.base))])),
  run: null,       // the incident being handled
  last: null,      // the latest incident, shown on the Overview
  history: [],
  open: null,      // the incident whose report is open
  hover: null,     // the bar under the pointer
  agent: { online: true, lastSeen: time() },
  failNext: false, // make the next repair fail its tests
  resetting: false,
};

function jitter(base) { return Math.round(base * (0.85 + Math.random() * 0.3)); }

const VIEWS = {
  overview: [],
  incidents: ['Incidents', 'Everything the agent handled since you opened this page.'],
  sandbox: ['Sandbox', 'Break one part of the demo shop and watch the agent respond.'],
  policy: ['Policy', 'What the agent may do without asking you.'],
};
const currentView = () => (Object.hasOwn(VIEWS, location.hash.slice(1)) ? location.hash.slice(1) : 'overview');
const STEPS = ['Detect', 'Diagnose', 'Contain', 'Repair', 'Verify'];

// Incident statuses come from the backend contract. The dashboard only maps them to a step.
const STEP_OF = { detected: 0, analyzing: 1, containing: 2, awaiting_approval: 3, repairing: 3, rejected: 3, verifying: 4, escalated: 4, resolved: 5 };
const RESULT = { resolved: 'Resolved', rejected: 'Kept closed', escalated: 'Needs a person' };
const stuck = (inc) => inc.status === 'rejected' || inc.status === 'escalated';
const canAct = () => state.agent.online && !state.resetting;

// How far a service's arm has broken away: 1 when it fails, closer with every step, 0 when it is proven healthy.
function armGap(id) {
  if (state.status[id] === 'ok') return 0;
  const inc = state.last;
  if (!inc || inc.scenario.service !== id || stuck(inc)) return 0.7;
  if (state.status[id] === 'down') return 1;
  if (inc.status !== 'verifying') return inc.status === 'repairing' ? 0.5 : 0.7;
  return 0.12 + 0.3 * (1 - inc.passed / inc.scenario.checks.length);
}

// The shape of the 3D object: the whole X, or what the agent is doing right now.
function shapeNow() {
  const inc = state.last;
  return { analyzing: 'search', containing: 'lock', awaiting_approval: 'ask', repairing: 'gear', verifying: 'x', rejected: 'lock', escalated: 'lock' }[inc?.status] || 'solid';
}
function caption() {
  const inc = state.last, total = inc?.scenario.checks.length;
  if (!state.agent.online) return 'No live data';
  if (inc?.status === 'escalated') return 'Locked, needs a person';
  return { solid: inc?.status === 'detected' ? `${service(inc.scenario.service).name} broke away` : 'Each arm is one service',
    search: 'Searching the logs', lock: 'Locked for safety', gear: 'Repairing', ask: 'Your decision', x: `${inc?.passed} of ${total} proven` }[shapeNow()];
}

// Corners match the arms of the X: top left, top right, bottom left, bottom right.
$('services').innerHTML = Object.keys(MARK.arms).map((id) =>
  `<button data-id="${id}"><b>${service(id).name}</b><span></span></button>`).join('');

function renderServices() {
  $('services').querySelectorAll('button').forEach((b) => {
    const { id } = b.dataset;
    const st = state.status[id], ms = state.series[id].at(-1);
    b.className = st === 'ok' || !state.agent.online ? '' : 'bad';
    b.setAttribute('aria-pressed', id === state.selected);
    b.lastChild.textContent = !state.agent.online ? 'No live data' : st === 'down' ? 'No response' : st === 'guard' ? 'Closed safely' : ms === null ? 'Starting' : `${ms} ms`;
  });
}

function renderChart() {
  const s = service(state.selected), data = state.series[s.id];
  if (!$('chart').children.length) $('chart').innerHTML = '<i></i>'.repeat(60);
  data.forEach((v, i) => {
    const bar = $('chart').children[i];
    bar.className = v === null ? 'out' : '';
    bar.style.height = v === null ? '100%' : `${Math.min(100, (v / s.base) * 45)}%`;
  });
  const h = state.hover, bad = data[h ?? 59] === null;
  $('chart-name').textContent = `${s.name} response, last 60 s`;
  $('chart-now').className = bad ? 'bad' : '';
  $('chart-now').textContent = h === null && !state.agent.online ? `Stopped at ${state.agent.lastSeen}` : h !== null
    ? `${59 - h} s ago: ${data[h] === null ? 'no response' : `${data[h]} ms`}`
    : data[59] === null ? 'No response' : `${data[59]} ms now`;
  $('chart').setAttribute('aria-label', `${s.name}: ${$('chart-now').textContent}`);
}

function checkResult(inc, i) {
  if (i < inc.passed) return 'Passed';
  if (i === inc.passed && inc.status === 'verifying') return inc.failed ? 'Failed' : 'Running';
  if (i === inc.passed && inc.status === 'escalated') return 'Failed';
  return stuck(inc) || inc.failed ? 'Not run' : 'Waiting';
}
const checkList = (inc) => inc.scenario.checks.map((c, i) => {
  const r = checkResult(inc, i);
  return `<li class="${r.toLowerCase().replace(' ', '-')}"><span>${esc(c)}</span><b>${r}</b></li>`;
}).join('');
const logList = (inc) => inc.log.map((l) => `<li><time>${l.t}</time><span>${esc(l.text)}</span></li>`).join('');

function renderIncident() {
  const inc = state.last;
  $('idle').hidden = !!inc;
  $('working').hidden = !inc;
  $('more').hidden = !inc || currentView() !== 'overview';
  if (!inc) return;
  const sc = inc.scenario;
  $('checks').innerHTML = checkList(inc);
  if ($('activity').children.length !== inc.log.length || inc.log.length === 1) $('activity').innerHTML = logList(inc);
  const rule = RULES.find(([name]) => name === sc.rule)?.[1];
  $('more').innerHTML = `
    <div class="why"><h2>Why it failed</h2>${inc.analysed
      ? `<p class="big">${esc(sc.cause)}</p><p class="soft">${esc(sc.evidence)}</p>`
      : '<p class="soft">Reading logs and metrics.</p>'}</div>
    <div class="timer ${inc.status === 'resolved' ? 'over' : ''}"><h2>${esc(service(sc.service).name)} ${inc.status === 'resolved' ? 'was closed for' : 'closed for'}</h2><p><b id="clock"></b> sec</p></div>
    <div><h2>The repair</h2><p class="big">${esc(inc.analysed ? sc.action : 'Not chosen yet')}</p><p class="soft">${inc.status === 'escalated' ? `Rolled back: ${esc(sc.rollback.toLowerCase())}.` : inc.analysed ? `Policy: ${esc(rule)}. Risk: ${esc(sc.risk.toLowerCase())}.` : 'The agent picks one once the cause is known.'}</p></div>`;
  renderClock();
}

function renderClock() {
  const inc = state.last;
  if (inc && $('clock')) $('clock').textContent = Math.round(inc.status === 'resolved' ? inc.seconds : (Date.now() - inc.t0) / 1000);
}

function renderSteps() {
  const inc = state.last, at = inc && STEP_OF[inc.status];
  $('steps').innerHTML = STEPS.map((name, i) => {
    let cls = '', note = '';
    if (inc && i < at) { cls = 'done'; note = 'Done'; }
    else if (inc && i === at) {
      note = inc.failed ? 'Failed' : { awaiting_approval: 'Needs you', rejected: 'Rejected' }[inc.status] || 'Now';
      cls = note === 'Now' ? 'now' : 'hold';
    }
    return `<li class="${cls}"><b>${name}</b><span>${note}</span></li>`;
  }).join('');
}

function headline() {
  const inc = state.last;
  if (state.resetting) return ['Resetting.', 'The sandbox is going back to its starting state.'];
  if (!state.agent.online) {
    return [inc && state.run ? inc.scenario.down : 'Agent offline.', `${state.run ? 'The agent went offline, so the repair is paused. ' : ''}Last seen at ${state.agent.lastSeen}. What you see here may be out of date.`];
  }
  if (!inc) return ['All clear.', 'All four services are answering and the agent is watching.'];
  const sc = inc.scenario;
  if (inc.status === 'escalated') return ['Needs a person.', `The repair failed a test and was rolled back. ${sc.closed}`];
  if (inc.status === 'rejected') return [sc.down, `${sc.closed} You rejected the repair, so it stays that way.`];
  if (inc.status === 'resolved') {
    const blocked = SERVICES.filter((s) => state.status[s.id] !== 'ok').map((s) => `${s.name} is still closed.`);
    return [sc.back, [`Repaired in ${inc.seconds} seconds. ${inc.passed} of ${sc.checks.length} checks passed.`, ...blocked].join(' ')];
  }
  return [sc.down, {
    detected: 'The agent noticed and is looking closer.',
    analyzing: 'The agent is looking for the cause.',
    containing: 'The cause is known. The agent is closing what is at risk.',
    awaiting_approval: `${sc.closed} The agent needs your approval to go on.`,
    repairing: `${sc.closed} The agent is repairing the service.`,
    verifying: inc.failed ? `${sc.closed} A test failed, so the agent is undoing the repair.` : `${sc.closed} It reopens when every check has passed.`,
  }[inc.status]];
}

function renderHeadline() {
  const view = currentView();
  const [title, detail] = view === 'overview' ? headline() : VIEWS[view];
  const set = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };
  set('page-title', title);
  set('detail', detail);
  const { online } = state.agent, asking = state.run?.status === 'awaiting_approval';
  document.querySelectorAll('[data-run], #run-main, [data-reset]').forEach((b) => { b.disabled = !!state.run || !canAct(); });
  document.querySelectorAll('#approve, #reject').forEach((b) => { b.disabled = !online || state.run?.sending; });
  set('approve', state.run?.sending === 'approve' ? 'Sending' : 'Approve');
  set('reject', state.run?.sending === 'reject' ? 'Sending' : 'Keep it closed');
  set('run-main', !online ? 'Agent is offline' : state.resetting ? 'Resetting' : state.run ? 'The agent is working' : 'Simulate login failure');
  $('run-main').hidden = view !== 'overview' || asking;
  $('reset-main').hidden = view !== 'overview' || !!state.run || !canAct() || SERVICES.every((s) => state.status[s.id] === 'ok');
  $('run-main').classList.toggle('primary', $('reset-main').hidden);
  $('approval').hidden = !asking;
  set('agent', online ? 'Agent online' : 'Agent offline');
  $('agent').classList.toggle('bad', !online);
  $('main').classList.toggle('stale', !online);
  set('connection', online ? 'Disconnect agent' : 'Reconnect agent');
  $('fail-next').checked = state.failNext;
  $('fail-next').disabled = !!state.run;
}

const repairNote = (inc) => ({ rejected: ' (rejected, not run)', escalated: ` (failed a test, rolled back: ${inc.scenario.rollback.toLowerCase()})` }[inc.status] || '');

function renderHistory() {
  if (!state.history.length) {
    $('history').innerHTML = `<div class="none">${flatX({})}<p class="big">No incidents yet.</p><p class="soft">Run one from the Sandbox. Its report will appear here.</p><a class="btn" href="#sandbox">Open Sandbox</a></div>`;
    $('report').hidden = true;
    return;
  }
  const open = state.open;
  $('history').innerHTML = state.history.map((h, i) =>
    `<button data-report="${i}" aria-pressed="${h === open}">${flatX({ [h.scenario.service]: h.status === 'resolved' ? 0 : 0.8 })}<span><b>${esc(h.scenario.name)}</b>
     <small>${h.start}, ${h.status === 'resolved' ? `resolved in ${h.seconds}&nbsp;s` : RESULT[h.status].toLowerCase()}</small></span></button>`).join('');
  $('report').hidden = !open;
  if (!open) return;
  const sc = open.scenario;
  $('report').innerHTML = `
    <div class="report-head"><div><h2>${esc(sc.name)}</h2><p class="soft">Simulated incident, ${open.start}</p></div><button class="btn" id="download">Download report</button></div>
    <dl><div><dt>Result</dt><dd>${RESULT[open.status]}</dd></div><div><dt>Duration</dt><dd>${open.seconds} s</dd></div>
      <div><dt>Risk</dt><dd>${esc(sc.risk)}</dd></div><div><dt>Checks</dt><dd>${open.passed} of ${sc.checks.length}</dd></div></dl>
    <h3>Root cause</h3><p>${esc(sc.cause)}</p><p class="soft">${esc(sc.evidence)}</p>
    <h3>Safeguard</h3><p>${esc(sc.guard)}</p>
    <h3>Repair</h3><p>${esc(sc.action)}${esc(repairNote(open))}</p>
    <h3>Timeline</h3><ol class="log">${logList(open)}</ol>
    <h3>Verification</h3><ul class="checks">${checkList(open)}</ul>`;
}

function render() {
  renderServices(); renderChart(); renderIncident(); renderSteps(); renderHeadline();
  $('caption').textContent = caption();
  $('flat').innerHTML = flatX(Object.fromEntries(SERVICES.map((s) => [s.id, armGap(s.id)])));
  window.drawX?.(); // only set when the visitor prefers reduced motion
}

function log(inc, text) { inc.log.push({ t: time(), text }); render(); }

// Like wait, but an offline agent does nothing until it is back.
async function work(ms) {
  await wait(ms);
  while (!state.agent.online) await wait(200);
}

function setStatus(inc, status, text) {
  inc.status = status;
  if (text) log(inc, text);
  else render();
}

async function runScenario(id) {
  if (state.run || !canAct()) return;
  const sc = SCENARIOS.find((s) => s.id === id);
  const inc = { scenario: sc, status: 'detected', log: [], passed: 0, failed: false, analysed: false, start: time(), t0: Date.now() };
  const failAt = state.failNext ? sc.checks.length - 2 : -1; // which test will fail
  state.failNext = false;
  state.run = state.last = inc;
  state.selected = sc.service;
  state.status[sc.service] = 'down';
  location.hash = 'overview';
  scrollTo(0, 0);
  log(inc, `Detected: ${sc.name.toLowerCase().replace('api', 'API')}`);
  await work(1500);
  setStatus(inc, 'analyzing');
  await work(2400);
  inc.analysed = true;
  setStatus(inc, 'containing', `Cause found, risk is ${sc.risk.toLowerCase()}`);
  await work(1500);
  state.status[sc.service] = 'guard';
  log(inc, sc.closed.replace(/\.$/, ''));
  await work(1400);

  if (sc.approval) {
    const approved = await askApproval(inc);
    log(inc, approved ? 'You approved the repair' : 'You rejected the repair');
    if (!approved) { finish(inc, 'rejected'); return; }
  }

  setStatus(inc, 'repairing', 'Repair started');
  await work(2600);
  setStatus(inc, 'verifying');
  for (let i = 0; i < sc.checks.length; i++) {
    await work(1100);
    if (i === failAt) {
      inc.failed = true;
      log(inc, `Test failed: ${sc.checks[i].toLowerCase()}`);
      await work(1800);
      log(inc, `Rolled back: ${sc.rollback.toLowerCase()}`);
      finish(inc, 'escalated');
      return;
    }
    inc.passed = i + 1;
    render();
  }
  state.status[sc.service] = 'ok';
  log(inc, `All ${sc.checks.length} checks passed, service reopened`);
  finish(inc, 'resolved');
}

function askApproval(inc) {
  $('approval-title').textContent = `${inc.scenario.action}?`;
  setStatus(inc, 'awaiting_approval', 'Waiting for your approval');
  return new Promise((resolve) => {
    const answer = async (choice) => {
      inc.sending = choice;
      render();
      await work(700); // the backend confirms before the status changes
      inc.sending = null;
      resolve(choice === 'approve');
    };
    $('approve').onclick = () => answer('approve');
    $('reject').onclick = () => answer('reject');
  });
}

// Back to the starting state. Reports of earlier incidents stay.
async function resetSandbox() {
  if (state.run || !canAct()) return;
  state.resetting = true;
  location.hash = 'overview';
  render();
  await wait(1600);
  SERVICES.forEach((s) => { state.status[s.id] = 'ok'; });
  state.last = null;
  state.failNext = false;
  state.resetting = false;
  render();
}

function setAgent(online) {
  if (!online) state.agent.lastSeen = time();
  state.agent.online = online;
  render();
}

function finish(inc, status) {
  inc.status = status;
  inc.seconds = ((Date.now() - inc.t0) / 1000).toFixed(1);
  state.history.unshift(inc);
  state.open = inc;
  state.run = null;
  renderHistory();
  render();
}

function report(inc) {
  const sc = inc.scenario;
  return [
    `# Incident report: ${sc.name}`,
    '(Simulated incident in a sandbox)',
    '',
    `- Started: ${inc.start}`,
    `- Duration: ${inc.seconds} s`,
    `- Risk: ${sc.risk}`,
    `- Result: ${RESULT[inc.status]}`,
    '',
    `## Root cause\n${sc.cause}\nEvidence: ${sc.evidence}`,
    '',
    `## Safeguard\n${sc.guard}`,
    '',
    `## Repair\n${sc.action}${repairNote(inc)}`,
    '',
    `## Timeline\n${inc.log.map((l) => `- ${l.t} ${l.text}`).join('\n')}`,
    '',
    `## Verification\n${sc.checks.map((c, i) => `- [${i < inc.passed ? 'x' : ' '}] ${c}`).join('\n')}`,
  ].join('\n');
}

$('history').addEventListener('click', (e) => {
  const b = e.target.closest('[data-report]');
  if (!b) return;
  const i = b.dataset.report;
  state.open = state.history[i];
  renderHistory();
  $('history').querySelector(`[data-report="${i}"]`).focus();
});
$('report').addEventListener('click', (e) => {
  if (e.target.id !== 'download') return;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([report(state.open)], { type: 'text/markdown' }));
  a.download = `incident-${state.open.scenario.id}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
});
$('services').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  state.selected = b.dataset.id;
  renderServices();
  renderChart();
});
$('chart').addEventListener('pointermove', (e) => {
  const box = $('chart').getBoundingClientRect();
  state.hover = Math.min(59, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * 60)));
  renderChart();
});
$('chart').addEventListener('pointerleave', () => { state.hover = null; renderChart(); });
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-run]');
  if (b) runScenario(b.dataset.run);
});
$('run-main').addEventListener('click', () => runScenario('auth_failure'));
document.querySelectorAll('[data-reset]').forEach((b) => b.addEventListener('click', resetSandbox));
$('connection').addEventListener('click', () => setAgent(!state.agent.online));
$('fail-next').addEventListener('change', (e) => { state.failNext = e.target.checked; });

$('quick').innerHTML = SCENARIOS.map((s) =>
  `<button data-run="${s.id}">${flatX({ [s.service]: 0.8 })}<span><b>${s.button}</b><small>${s.what}</small></span></button>`).join('');
$('scenarios').innerHTML = SCENARIOS.map((s) =>
  `<div class="scenario">${flatX({ [s.service]: 0.8 })}<div><h2>${s.name}</h2><p>${s.what}</p><p class="soft">${s.guard}${s.approval ? ' The repair needs your approval.' : ''}</p></div>
   <button class="btn" data-run="${s.id}">${s.button}</button></div>`).join('');
$('rules').innerHTML = [['Automatic', 'On its own'], ['Needs your approval', 'Asks you first'], ['Never', 'Never']].map(([rule, title]) =>
  `<div><h2>${title}</h2><ul>${RULES.filter((r) => r[1] === rule).map(([a]) => `<li>${a}</li>`).join('')}</ul></div>`).join('');

function route() {
  const view = currentView();
  $('main').className = view;
  document.querySelectorAll('[data-view]').forEach((s) => { s.hidden = s.dataset.view !== view; });
  document.querySelectorAll('nav a').forEach((a) => {
    if (a.hash === `#${view}`) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  scrollTo(0, 0);
  render();
}
window.addEventListener('hashchange', route);

setInterval(() => {
  renderClock();
  if (!state.agent.online) return; // no heartbeat, no new numbers
  SERVICES.forEach((s) => {
    const series = state.series[s.id];
    series.push(state.status[s.id] === 'ok' ? jitter(s.base) : null);
    series.shift();
  });
  renderServices();
  renderChart();
}, 1000);

renderHistory();
route();
