const $ = (id) => document.getElementById(id);
const time = () => new Date().toLocaleTimeString('en-GB');
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const service = (id) => SERVICES.find((s) => s.id === id);

// Redraws a part of the page only when it changed, and keeps the keyboard focus on the same button.
const drawnHtml = {};
function put(id, html) {
  if (drawnHtml[id] === html) return;
  drawnHtml[id] = html;
  const key = $(id).contains(document.activeElement) && document.activeElement.dataset.key;
  $(id).innerHTML = html;
  if (key) $(id).querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus();
}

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
  metric: 'response', // what the chart shows: response, cpu or memory
  host: { cpu: Array.from({ length: 60 }, () => jitter(24)), memory: Array.from({ length: 60 }, () => jitter(46)) },
  filter: { risk: '', status: '' }, // on the Incidents page
  agent: { online: true, lastSeen: time() },
  fleet: { apps: [], agents: [], app: null }, // the Agents page
  failNext: false, // make the next repair fail its tests
  resetting: false,
};

function jitter(base) { return Math.round(base * (0.85 + Math.random() * 0.3)); }

const VIEWS = {
  overview: [],
  incidents: ['Incidents', 'Everything the agent handled since you opened this page.'],
  sandbox: ['Sandbox', 'Break one part of the demo shop and watch the agent respond.'],
  agents: ['Agents', 'Register the applications you want to protect and the agents that watch them.'],
  policy: ['Policy', 'What the agent may do without asking you.'],
  signin: ['Sign in.', 'Use your SentinelX account to see live incidents.'],
};
if (live) {
  VIEWS.incidents[1] = 'Everything the agent has reported.';
  VIEWS.sandbox[1] = 'Break one part of the sandbox and watch the agent respond.';
}
const currentView = () => (live && !live.signedIn ? 'signin' : location.hash === '#signin' ? 'overview' : Object.hasOwn(VIEWS, location.hash.slice(1)) ? location.hash.slice(1) : 'overview');
const STEPS = live?.steps || ['Detect', 'Diagnose', 'Contain', 'Repair', 'Verify'];

// Incident statuses come from the backend contract. The dashboard only maps them to a step.
const STEP_OF = { detected: 0, analyzing: 1, containing: 2, awaiting_approval: 3, repairing: 3, rejected: 3, verifying: 4, escalated: 4, resolved: 5 };
const RESULT = { resolved: 'Resolved', rejected: live ? 'Rejected' : 'Kept closed', escalated: 'Needs a person' };
const resultOf = (inc) => RESULT[inc.status] || 'In progress';
const proven = (inc) => (inc.scenario.checks.length ? inc.passed / inc.scenario.checks.length : 0);
const amount = (s) => (s < 100 ? [live ? Math.round(s) : s, 's'] : s < 6000 ? [Math.round(s / 60), 'min'] : s < 172800 ? [Math.round(s / 3600), 'h'] : [Math.round(s / 86400), 'days']);
const duration = (inc) => (inc.seconds == null ? 'Still open' : amount(inc.seconds).join('\u00a0'));
const stuck = (inc) => inc.status === 'rejected' || inc.status === 'escalated';
const canAct = () => state.agent.online && !state.resetting;

// How far a service's arm has broken away: 1 when it fails, closer with every step, 0 when it is proven healthy.
function armGap(id) {
  if (state.status[id] === 'ok') return 0;
  const inc = state.last;
  if (!inc || inc.scenario.service !== id || stuck(inc)) return 0.7;
  if (state.status[id] === 'down') return 1;
  if (inc.status !== 'verifying') return inc.status === 'repairing' ? 0.5 : 0.7;
  return 0.12 + 0.3 * (1 - proven(inc));
}

// The shape of the 3D object: the whole X, or what the agent is doing right now.
function shapeNow() {
  if (live) return live.shape();
  const inc = state.last;
  return { analyzing: 'search', containing: 'lock', awaiting_approval: 'ask', repairing: 'gear', verifying: 'x', rejected: 'lock', escalated: 'lock' }[inc?.status] || 'solid';
}
function caption() {
  if (live) return live.caption();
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
    if (live) {
      b.setAttribute('aria-pressed', id === state.selected);
      b.className = st === 'ok' || !live.fresh ? '' : 'bad';
      b.lastChild.textContent = !live.fresh ? 'No live data' : { ok: 'No open incident', down: 'Failing', guard: 'Safeguard on' }[st];
      return;
    }
    b.className = st === 'ok' || !state.agent.online ? '' : 'bad';
    b.setAttribute('aria-pressed', id === state.selected);
    b.lastChild.textContent = !state.agent.online ? 'No live data' : st === 'down' ? 'No response' : st === 'guard' ? 'Closed safely' : ms === null ? 'Starting' : `${ms} ms`;
  });
}

function renderChart() {
  const s = service(state.selected), data = state.series[s.id];
  if (!$('chart').children.length) $('chart').innerHTML = '<i></i>'.repeat(60);
  document.querySelectorAll('[data-metric]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.metric === state.metric));
  if (live) { live.chart(); return; }
  if (state.metric !== 'response') { hostChart(state.host[state.metric].map((v) => ({ v })), 'last 60 s', (i) => `${59 - i} s ago`); return; }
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

// CPU or memory in percent, for both modes. rows: { v } per bar, or nothing where there is no reading.
function hostChart(rows, span, when) {
  rows.forEach((r, i) => {
    $('chart').children[i].className = r?.v >= 90 ? 'out' : '';
    $('chart').children[i].style.height = r ? `${Math.max(3, r.v)}%` : '0';
  });
  const at = state.hover ?? 59, shown = rows[at], stopped = !live && state.hover === null && !state.agent.online;
  $('chart-name').textContent = `${state.metric === 'cpu' ? 'CPU' : 'Memory'} where the agent runs${span ? `, ${span}` : ''}`;
  $('chart-now').className = shown?.v >= 90 ? 'bad' : '';
  $('chart-now').textContent = stopped ? `Stopped at ${state.agent.lastSeen}` : !shown ? 'No readings' : state.hover === null ? `${Math.round(shown.v)}% now` : `${when(at)}: ${Math.round(shown.v)}%`;
  $('chart').setAttribute('aria-label', `${$('chart-name').textContent}: ${$('chart-now').textContent}`);
}

// ---- Numbers about all incidents
const allIncidents = () => (live || !state.run ? state.history : [state.run, ...state.history]);
const FILTERS = { open: (i) => i.status !== 'resolved', stopped: stuck };
const matches = (i, { risk, status }) => (!risk || i.scenario.risk === risk) && (!status || (FILTERS[status]?.(i) ?? i.status === status));
const mean = (values) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);

function renderCounts() {
  const all = allIncidents();
  put('counts', [['Active', '', 'open'], ['Critical', 'Critical', 'open'], ['Resolved', '', 'resolved']].map(([name, risk, status]) => {
    const n = all.filter((i) => matches(i, { risk, status })).length;
    return `<a href="#incidents" data-key="${name}" data-risk="${risk}" data-status="${status}" class="${n && status === 'open' ? 'bad' : ''}"><b>${n}</b><span>${name}</span></a>`;
  }).join(''));
}

// A repair counts as tried once the agent ran it. Rejected and blocked actions are left out.
function renderFigures() {
  const all = allIncidents(), found = all.map((i) => i.detect).filter((s) => s != null);
  const solved = all.filter((i) => i.status === 'resolved'), tried = all.filter((i) => i.tried ?? ['resolved', 'escalated'].includes(i.status));
  const worked = tried.filter((i) => i.status === 'resolved').length;
  const show = (s) => (s === null ? 'No data' : amount(Number(s.toFixed(1))).join('\u00a0'));
  const of = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  put('figures', [
    ['Mean time to detect', show(mean(found)), found.length ? `From the first bad log, ${of(found.length, 'incident', 'incidents')}` : 'Appears after an incident'],
    ['Mean time to recover', show(mean(solved.map((i) => Number(i.seconds)))), solved.length ? `Until every check passed, ${of(solved.length, 'incident', 'incidents')}` : 'Appears after a repair'],
    [live ? 'Safeguards that worked' : 'Repairs that worked', tried.length ? `${Math.round((worked / tried.length) * 100)}%` : 'No data', tried.length ? `${worked} of ${tried.length} passed their checks` : 'Rejected ones are not counted'],
  ].map(([name, value, note]) => `<div><dt>${name}</dt><dd>${value}</dd><small>${note}</small></div>`).join(''));
}

// ---- What happened to the proposed action. Live mode fills in inc.facts from the backend.
function facts(inc) {
  if (inc.facts) return inc.facts;
  const { status, scenario: sc } = inc, done = ['verifying', 'resolved', 'escalated'].includes(status);
  return [
    ['Policy check', !inc.analysed ? 'Waiting' : sc.approval ? 'Passed, needs your approval' : 'Passed, may run on its own'],
    ['Your decision', !sc.approval ? 'Not needed' : status === 'awaiting_approval' ? 'Waiting for you' : status === 'rejected' ? 'Rejected' : done || status === 'repairing' ? 'Approved' : 'Waiting'],
    ['Execution', status === 'rejected' ? 'Not run' : status === 'repairing' ? 'Running' : done ? 'Done' : 'Waiting'],
    ['Rollback', status === 'escalated' ? `Done. ${sc.rollback}` : inc.failed ? 'Running' : ['resolved', 'rejected'].includes(status) ? 'Not needed' : 'None so far'],
  ];
}
const factList = (inc) => `<dl class="facts">${facts(inc).map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>`;
const kindOf = (inc, i) => (inc.scenario.security?.includes(i) ? 'Security' : 'Function');

function checkResult(inc, i) {
  if (inc.results) return inc.results[i] ? 'Passed' : 'Failed';
  if (i < inc.passed) return 'Passed';
  if (i === inc.passed && inc.status === 'verifying') return inc.failed ? 'Failed' : 'Running';
  if (i === inc.passed && inc.status === 'escalated') return 'Failed';
  return stuck(inc) || inc.failed ? 'Not run' : 'Waiting';
}
const checkList = (inc, proof) => inc.scenario.checks.map((c, i) => {
  const r = checkResult(inc, i);
  return `<li class="${r.toLowerCase().replace(' ', '-')}"><span>${esc(c)}<small>${kindOf(inc, i)} test${proof && inc.proof?.[i] ? `. ${esc(inc.proof[i])}` : ''}</small></span><b>${r}</b></li>`;
}).join('');
const logList = (inc) => inc.log.map((l) => `<li><time>${l.t}</time><span>${esc(l.text)}</span></li>`).join('');

function renderIncident() {
  const inc = state.last;
  $('idle').hidden = !!inc;
  $('working').hidden = !inc;
  $('more').hidden = !inc || currentView() !== 'overview';
  if (!inc) return;
  const sc = inc.scenario;
  $('checks').innerHTML = checkList(inc) || `<li class="waiting"><span>${stuck(inc) ? 'No checks were run' : 'The agent sends its test results here'}</span></li>`;
  const activity = logList(inc);
  if ($('activity').innerHTML !== activity) $('activity').innerHTML = activity;
  $('more').innerHTML = `
    <div class="why"><h2>Why it failed</h2>${inc.analysed
      ? `<p class="big">${esc(sc.cause)}</p><p class="soft">${esc(sc.evidence)}</p>`
      : `<p class="soft">${inc.stalled ? 'The analysis did not finish.' : 'Reading logs and metrics.'}</p>`}${inc.ai ? `<p class="soft">${esc(inc.ai.by)}</p>` : ''}</div>
    <div class="timer ${inc.status === 'resolved' ? 'over' : ''}"><h2>${live ? `Incident ${inc.status === 'resolved' ? 'handled in' : 'open for'}` : `${esc(service(sc.service).name)} ${inc.status === 'resolved' ? 'was closed for' : 'closed for'}`}</h2><p><b id="clock"></b> <span id="unit">sec</span></p></div>
    <div><h2>${live ? 'The safeguard' : 'The repair'}</h2><p class="big">${esc(inc.analysed ? sc.action : 'Not chosen yet')}</p>${inc.analysed ? `<p class="soft">${esc(inc.why || `Risk: ${sc.risk.toLowerCase()}.`)}</p>${factList(inc)}` : `<p class="soft">The ${live ? 'AI' : 'agent'} picks one once the cause is known.</p>`}</div>`;
  renderClock();
}

function renderClock() {
  const inc = state.last;
  if (!inc || !$('clock')) return;
  const s = Math.max(0, Math.round(inc.status === 'resolved' ? inc.seconds : (Date.now() - inc.t0) / 1000));
  const [n, unit] = live ? amount(s) : [s, 's'];
  $('clock').textContent = n;
  $('unit').textContent = unit === 's' ? 'sec' : unit;
}

function renderSteps() {
  const inc = state.last, at = inc && (inc.step ?? STEP_OF[inc.status]);
  $('steps').innerHTML = STEPS.map((name, i) => {
    let cls = '', note = '';
    if (inc && i < at) { cls = 'done'; note = 'Done'; }
    else if (inc && i === at) {
      note = inc.failed || inc.stalled ? 'Failed' : { awaiting_approval: 'Needs you', rejected: 'Rejected' }[inc.status] || 'Now';
      cls = note === 'Now' ? 'now' : 'hold';
    }
    return `<li class="${cls}"><b>${name}</b><span>${note}</span></li>`;
  }).join('');
}

function headline() {
  if (live) return live.headline();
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
  const { online } = state.agent, current = live ? state.last : state.run, asking = current?.status === 'awaiting_approval' && !live?.autopilot;
  document.querySelectorAll('[data-run], #run-main, [data-reset]').forEach((b) => { b.disabled = !!state.run || !canAct(); });
  document.querySelectorAll('#approve, #reject').forEach((b) => { b.disabled = !(live ? live.canDecide : online) || !!current?.sending; });
  set('approve', current?.sending === 'approve' ? 'Sending' : 'Approve');
  set('reject', current?.sending === 'reject' ? 'Sending' : live ? 'Reject' : 'Keep it closed');
  set('run-main', !online ? 'Agent is offline' : state.resetting ? 'Resetting' : state.run ? 'The agent is working' : 'Simulate login failure');
  $('run-main').hidden = view !== 'overview' || asking;
  $('reset-main').hidden = view !== 'overview' || !!state.run || !canAct() || SERVICES.every((s) => state.status[s.id] === 'ok');
  $('run-main').classList.toggle('primary', $('reset-main').hidden);
  if (live) {
    $('run-main').hidden = view !== 'overview' || !current?.stalled;
    $('run-main').disabled = false;
    $('reset-main').hidden = true;
    set('run-main', 'Analyze again');
    if (asking) set('approval-title', `${current.scenario.action}?`);
  }
  $('approval').hidden = !asking;
  set('agent', live ? live.agentLabel : online ? 'Agent online' : 'Agent offline');
  $('agent').classList.toggle('bad', !online);
  $('main').classList.toggle('stale', live ? !live.fresh : !online);
  if (live) return;
  renderScenarioStates();
  set('connection', online ? 'Disconnect agent' : 'Reconnect agent');
  $('fail-next').checked = state.failNext;
  $('fail-next').disabled = !!state.run;
}

const repairNote = (inc) => (live ? (inc.why ? ` (${inc.why})` : '') : { rejected: ' (rejected, not run)', escalated: ` (failed a test, rolled back: ${inc.scenario.rollback.toLowerCase()})` }[inc.status] || '');

const sure = (inc) => (inc.confidence == null ? 'Not known yet' : `${Math.round(inc.confidence * 100)}%`);

function renderHistory() {
  const all = allIncidents(), shown = all.filter((i) => matches(i, state.filter)), { open } = state;
  $('filters').hidden = !all.length;
  if (!all.length) {
    put('history', `<div class="none">${flatX({})}<p class="big">No incidents yet.</p><p class="soft">${live ? 'When the agent reports a failure, it will appear here.' : 'Run one from the Sandbox. Its report will appear here.'}</p>${live ? '' : '<a class="btn" href="#sandbox">Open Sandbox</a>'}</div>`);
    $('report').hidden = true;
    return;
  }
  put('history', shown.map((h) =>
    `<button data-report="${h.id}" data-key="${h.id}" aria-pressed="${h.id === open?.id}">${flatX({ [h.scenario.service]: h.status === 'resolved' ? 0 : 0.8 })}<span><b>${esc(h.scenario.name)}</b>
     <small>${h.start}, ${h.status === 'resolved' ? `resolved in ${duration(h)}` : resultOf(h).toLowerCase()}</small></span><em class="${h.scenario.risk === 'Critical' ? 'bad' : ''}">${h.scenario.risk}</em></button>`).join('') || '<p class="soft">No incident matches these filters.</p>');
  $('report').hidden = !open;
  if (!open) return;
  const sc = open.scenario;
  put('report', `
    <div class="report-head"><div><h2>${esc(sc.name)}</h2><p class="soft">${live ? 'Detected' : 'Simulated incident,'} ${open.start}</p></div><button class="btn" id="download" data-key="download">Download report</button></div>
    <dl><div><dt>Result</dt><dd>${resultOf(open)}</dd></div><div><dt>Duration</dt><dd>${duration(open)}</dd></div>
      <div><dt>Risk</dt><dd>${esc(sc.risk)}</dd></div><div><dt>${live ? 'AI confidence' : 'Confidence'}</dt><dd>${open.analysed ? sure(open) : 'Not yet'}</dd></div><div><dt>Checks</dt><dd>${open.passed} of ${sc.checks.length}</dd></div></dl>
    <h3>Root cause</h3><p>${open.analysed ? esc(sc.cause) : 'Not known yet.'}</p>${open.ai ? `<p>${esc(open.ai.text)}</p><p class="soft">${esc(open.ai.by)}</p>` : live ? '' : '<p class="soft">Scripted for the simulation.</p>'}
    <h3>Log evidence</h3>${open.evidence?.length ? `<ol class="log evidence">${open.evidence.map((l) => `<li><time>${l.t}</time><b class="${/ERROR|CRITICAL/.test(l.level) ? 'bad' : ''}">${esc(l.level)}</b><span>${esc(l.text)}</span></li>`).join('')}</ol>` : '<p class="soft">No log lines attached.</p>'}
    <h3>${live ? 'Safeguard' : 'Repair'}</h3><p>${esc(sc.action || 'None')}${esc(repairNote(open))}</p>${live ? '' : `<p class="soft">${esc(sc.guard)}</p>`}${factList(open)}
    <h3>Verification</h3><ul class="checks">${checkList(open, true) || '<li class="waiting"><span>No test results</span></li>'}</ul>
    <h3>Timeline</h3><ol class="log">${logList(open)}</ol>`);
}

// Where each failure of the simulation stands, on the Sandbox page
function renderScenarioStates() {
  document.querySelectorAll('.scenario [data-run]').forEach((b) => {
    const sc = SCENARIOS.find((s) => s.id === b.dataset.run), inc = state.last?.scenario === sc && state.last;
    const text = !inc || state.status[sc.service] === 'ok' ? 'Healthy' : stuck(inc) ? RESULT[inc.status] : 'Being handled';
    showState(b.parentElement, text);
  });
}
function showState(row, text, reason = '') {
  const tag = row.querySelector('.state');
  if (tag.textContent !== text) tag.textContent = text;
  tag.classList.toggle('bad', !['Healthy', 'Safeguard on', 'Unknown'].includes(text));
  if (row.querySelector('.reason').textContent !== reason) row.querySelector('.reason').textContent = reason;
}

function render() {
  renderCounts();
  if (currentView() === 'incidents') { renderFigures(); renderHistory(); }
  window.renderFleet?.();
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
  if (live || state.run || !canAct()) return;
  const sc = SCENARIOS.find((s) => s.id === id);
  const inc = { scenario: sc, status: 'detected', log: [], passed: 0, failed: false, analysed: false, start: time(), t0: Date.now(),
    id: `run-${state.history.length + 1}`, detect: sc.detect, confidence: sc.confidence,
    evidence: sc.logs.map((text, i) => ({ t: new Date(Date.now() - (sc.logs.length - i) * 1000).toLocaleTimeString('en-GB'), level: i === sc.logs.length - 1 ? 'ERROR' : 'WARNING', text })) };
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
  if (live || state.run || !canAct()) return;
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
  render();
}

function report(inc) {
  const sc = inc.scenario;
  return [
    `# Incident report: ${sc.name}`,
    ...(live ? [] : ['(Simulated incident in a sandbox)']),
    '',
    `- Started: ${inc.start}`,
    `- Duration: ${duration(inc)}`,
    `- Risk: ${sc.risk}`,
    `- Result: ${resultOf(inc)}`,
    '',
    `## Root cause\n${sc.cause}\nConfidence: ${sure(inc)}`,
    '',
    `## Log evidence\n${inc.evidence.map((l) => `- ${l.t} ${l.level} ${l.text}`).join('\n') || 'None'}`,
    '',
    ...(inc.ai ? [`## AI analysis\n${inc.ai.text}\n${inc.ai.by}`, ''] : []),
    ...(live ? [] : [`## Safeguard\n${sc.guard}`, '']),
    `## ${live ? 'Safeguard' : 'Repair'}\n${sc.action}${repairNote(inc)}\n${facts(inc).map(([k, v]) => `- ${k}: ${v}`).join('\n')}`,
    '',
    `## Timeline\n${inc.log.map((l) => `- ${l.t} ${l.text}`).join('\n')}`,
    '',
    `## Verification\n${sc.checks.map((c, i) => `- [${(inc.results ? inc.results[i] : i < inc.passed) ? 'x' : ' '}] ${c} (${kindOf(inc, i).toLowerCase()} test, ${checkResult(inc, i).toLowerCase()})`).join('\n')}`,
  ].join('\n');
}

$('history').addEventListener('click', (e) => {
  const b = e.target.closest('[data-report]');
  if (!b) return;
  state.open = allIncidents().find((i) => i.id === b.dataset.report);
  if (live) live.open(state.open);
  render();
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
  state.metric = 'response';
  renderServices();
  renderChart();
});
$('metrics').addEventListener('click', (e) => {
  if (!e.target.dataset.metric) return;
  state.metric = e.target.dataset.metric;
  renderChart();
  live?.poke();
});
const setFilter = (risk, status) => { $('filter-risk').value = risk; $('filter-status').value = status; state.filter = { risk, status }; };
$('counts').addEventListener('click', (e) => { const a = e.target.closest('a'); if (a) setFilter(a.dataset.risk, a.dataset.status); });
$('filters').addEventListener('change', () => { setFilter($('filter-risk').value, $('filter-status').value); render(); });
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

const ALL_EIGHT = '<a class="btn" href="#sandbox">See all eight</a>';
const onePerService = (rows) => SERVICES.map((s) => rows.find((r) => r.service === s.id));
$('quick').innerHTML = onePerService(SCENARIOS).map((s) =>
  `<button data-run="${s.id}">${flatX({ [s.service]: 0.8 })}<span><b>${s.button}</b><small>${s.what}</small></span></button>`).join('') + ALL_EIGHT;
$('scenarios').innerHTML = SCENARIOS.map((s) =>
  `<div class="scenario">${flatX({ [s.service]: 0.8 })}<div><b class="state"></b><h2>${s.name}</h2><p>${s.what}</p><p class="soft">${s.guard}${s.approval ? ' The repair needs your approval.' : ''}</p><p class="reason"></p></div>
   <button class="btn" data-run="${s.id}">${s.button}</button></div>`).join('');
$('rules').innerHTML = [['Automatic', 'On its own'], ['Needs your approval', 'Asks you first'], ['Never', 'Never']].map(([rule, title]) =>
  `<div><h2>${title}</h2><ul>${(live?.rules || RULES).filter((r) => r[1] === rule).map(([a]) => `<li>${a}</li>`).join('')}</ul></div>`).join('');

function route() {
  const view = currentView();
  $('main').className = view;
  document.querySelectorAll('[data-view]').forEach((s) => { s.hidden = s.dataset.view !== view; });
  document.querySelectorAll('nav a').forEach((a) => {
    if (a.hash === `#${view}`) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  document.querySelector('nav').hidden = $('signout').hidden = view === 'signin';
  if (!live) $('signout').hidden = true;
  scrollTo(0, 0);
  render();
  live?.poke();
}
window.addEventListener('hashchange', route);

setInterval(() => {
  renderClock();
  if (live || !state.agent.online) return; // no heartbeat, no new numbers
  SERVICES.forEach((s) => {
    const series = state.series[s.id];
    series.push(state.status[s.id] === 'ok' ? jitter(s.base) : null);
    series.shift();
  });
  const strain = state.run && state.status[state.run.scenario.service] === 'down' ? state.run.scenario.host : null;
  for (const [name, base] of [['cpu', 24], ['memory', 46]]) {
    state.host[name].push(strain?.[name] ? Math.min(99, strain[name] + Math.round(Math.random() * 2)) : jitter(base));
    state.host[name].shift();
  }
  renderServices();
  renderChart();
}, 1000);

live?.start();
// fleet.js, the last script that draws, calls route()
