const $ = (id) => document.getElementById(id);
const time = () => new Date().toLocaleTimeString('en-GB');
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const state = {
  selected: 'auth',
  status: Object.fromEntries(SERVICES.map((s) => [s.id, 'ok'])),
  series: Object.fromEntries(SERVICES.map((s) => [s.id, Array.from({ length: 60 }, () => jitter(s.base))])),
  run: null,       // the incident being handled
  last: null,      // the latest incident, shown in the panels
  history: [],
};

function jitter(base) { return Math.round(base * (0.9 + Math.random() * 0.2)); }

const VIEWS = {
  overview: [],
  incidents: ['Incidents', 'Everything the agent handled in this session.'],
  sandbox: ['Sandbox', 'Break one part of the demo shop and watch the agent respond.'],
  policy: ['Policy', 'What the agent may do without asking you.'],
};
const currentView = () => (Object.hasOwn(VIEWS, location.hash.slice(1)) ? location.hash.slice(1) : 'overview');
const STEPS = ['Detect', 'Diagnose', 'Contain', 'Repair', 'Verify'];
const PATH = ['web', 'auth', 'payments', 'db'].map((id) => SERVICES.find((s) => s.id === id));

$('services').innerHTML = PATH.map((s) =>
  `<button class="node" data-id="${s.id}"><span class="dot"></span><b>${s.name}</b><span class="val"></span></button>`).join('');

function renderServices() {
  document.querySelectorAll('.node').forEach((node) => {
    const id = node.dataset.id;
    const st = state.status[id];
    const healed = st === 'ok' && state.last?.resolved && state.last.scenario.service === id;
    node.className = `node ${st === 'ok' ? (healed ? 'healed' : '') : st}`;
    node.setAttribute('aria-pressed', id === state.selected);
    const ms = state.series[id].at(-1);
    node.querySelector('.val').textContent = st === 'down' ? 'No response' : st === 'guard' ? 'Blocked safely' : ms === null ? 'Starting' : `${ms} ms`;
  });
}

function renderChart() {
  const s = SERVICES.find((x) => x.id === state.selected);
  const data = state.series[s.id];
  const max = s.base * 2;
  const w = $('chart').clientWidth || 600;
  $('chart').setAttribute('viewBox', `0 0 ${w} 180`);
  const x = (i) => 40 + (i * (w - 44)) / 59;
  const y = (v) => 165 - (Math.min(v, max) / max) * 150;
  let path = '', pen = false;
  data.forEach((v, i) => {
    if (v === null) { pen = false; return; }
    path += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    pen = true;
  });
  const grid = [0, s.base, max].map((v) =>
    `<line x1="40" x2="${w - 4}" y1="${y(v)}" y2="${y(v)}" stroke="#2b2e2d"/><text x="0" y="${y(v) + 4}" font-size="13" fill="#a3a6a4">${v}</text>`).join('');
  const step = (w - 44) / 59;
  const gaps = data.map((v, i) => (v === null ? `<rect x="${x(i) - step / 2}" y="15" width="${step + 0.5}" height="150" fill="#4a201b"/>` : '')).join('');
  $('chart').innerHTML = `${gaps}${grid}<path d="${path}" fill="none" stroke="#f3f3f1" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
  $('chart-note').textContent = `${s.name}, last 60 seconds, in ms. Red means no response.`;
}

function renderIncident() {
  const inc = state.last;
  if (!inc) {
    $('activity').innerHTML = '<li class="none">Nothing yet. The agent is watching all four services.</li>';
    $('cause').innerHTML = '<p class="empty">The cause appears here when something fails.</p>';
    $('checks').innerHTML = '<p class="empty">Every repair is tested before a service reopens.</p>';
    return;
  }
  const sc = inc.scenario;
  $('activity').innerHTML = inc.log.map((l) => `<li><time>${l.t}</time><span>${esc(l.text)}</span></li>`).join('');
  $('cause').innerHTML = inc.analysed
    ? `<dl><div><dt>Risk</dt><dd>${esc(sc.risk)}</dd></div>
       <div><dt>Cause</dt><dd>${esc(sc.cause)}</dd></div>
       <div><dt>Evidence</dt><dd>${esc(sc.evidence)}</dd></div></dl>`
    : '<p class="empty">Reading logs and metrics…</p>';
  $('checks').innerHTML = sc.checks.map((c, i) => {
    const result = i < inc.passed ? 'Passed' : inc.step === 4 && i === inc.passed ? 'Running' : inc.held ? 'Not run' : 'Waiting';
    return `<div class="check"><span>${esc(c)}</span><b class="${result.toLowerCase()}">${result}</b></div>`;
  }).join('');
}

function renderSteps() {
  const inc = state.last;
  $('steps').innerHTML = STEPS.map((name, i) => {
    let cls = '', note = '';
    if (inc && i < inc.step) { cls = 'done'; note = 'Done'; }
    else if (inc && i === inc.step) {
      cls = inc.waiting || inc.held ? 'hold' : 'now';
      note = inc.waiting ? 'Approval' : inc.held ? 'Rejected' : 'Now';
    }
    return `<li class="${cls}">${name}<span>${note}</span></li>`;
  }).join('');
}

function headline() {
  const inc = state.last;
  if (!inc) return ['All four services are healthy.', 'The agent is watching.'];
  const sc = inc.scenario;
  if (inc.held) return [`${sc.down} ${sc.closed}`, 'You rejected the repair, so the service stays blocked.'];
  if (inc.resolved) {
    const blocked = SERVICES.filter((s) => state.status[s.id] !== 'ok').map((s) => `${s.name} is still blocked.`);
    return [sc.back, [`Fixed in ${inc.seconds} seconds. ${inc.passed} of ${sc.checks.length} checks passed.`, ...blocked].join(' ')];
  }
  const title = inc.step >= 3 ? `${sc.down} ${sc.closed}` : sc.down;
  if (inc.waiting) return [title, 'The agent needs your approval to continue.'];
  return [title, ['The agent noticed and is looking closer.', 'The agent is looking for the cause.', 'The cause is known. The agent is closing the risky part.', 'The agent is repairing the service.', 'The agent is testing the repair before reopening.'][inc.step]];
}

function renderHeadline() {
  const [title, detail] = headline();
  const view = currentView();
  const set = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };
  set('page-title', view === 'overview' ? title : VIEWS[view][0]);
  set('detail', view === 'overview' ? detail : VIEWS[view][1]);
  document.querySelectorAll('[data-run], #run-main').forEach((b) => { b.disabled = !!state.run; });
  $('run-main').hidden = view === 'sandbox' || view === 'policy';
}

function renderHistory() {
  $('history').innerHTML = state.history.length
    ? `<table><thead><tr><th>Time</th><th>Incident</th><th>Result</th><th>Duration</th></tr></thead><tbody>${state.history.map((h, i) =>
      `<tr><td>${h.start}</td><td><button class="link" data-report="${i}">${esc(h.scenario.name)}</button></td>
       <td class="${h.resolved ? 'good' : 'held'}">${h.resolved ? 'Resolved' : 'Kept blocked'}</td><td>${h.seconds} s</td></tr>`).join('')}</tbody></table>`
    : '<p class="empty">No incidents recorded in this session. Run one from the Sandbox.</p>';
}

function render() { renderServices(); renderChart(); renderIncident(); renderSteps(); renderHeadline(); }

function log(inc, text) { inc.log.push({ t: time(), text }); render(); }

async function runScenario(id) {
  if (state.run) return;
  const sc = SCENARIOS.find((s) => s.id === id);
  const inc = { scenario: sc, log: [], passed: 0, analysed: false, step: 0, start: time(), t0: Date.now() };
  state.run = state.last = inc;
  state.selected = sc.service;
  state.status[sc.service] = 'down';
  location.hash = 'overview';
  log(inc, `${sc.name} detected.`);
  await wait(700);
  inc.step = 1;
  render();
  await wait(900);
  inc.analysed = true;
  inc.step = 2;
  log(inc, `Root cause found. Risk: ${sc.risk}.`);
  await wait(1200);
  state.status[sc.service] = 'guard';
  inc.step = 3;
  log(inc, sc.guard);
  await wait(1400);

  if (sc.approval && !(await askApproval(inc))) {
    inc.held = true;
    log(inc, 'You rejected the action. The service stays blocked.');
    finish(inc, false);
    return;
  }

  log(inc, `${sc.action}.`);
  await wait(1800);
  inc.step = 4;
  render();
  for (let i = 0; i < sc.checks.length; i++) {
    await wait(700);
    inc.passed = i + 1;
    render();
  }
  state.status[sc.service] = 'ok';
  inc.step = 5;
  log(inc, `${sc.checks.length} of ${sc.checks.length} checks passed. Normal operation restored.`);
  finish(inc, true);
}

function askApproval(inc) {
  inc.waiting = true;
  $('approval-title').textContent = `Approval needed: ${inc.scenario.action.toLowerCase()}`;
  $('approval-text').textContent = 'The policy does not let the agent change where payments are sent on its own.';
  $('approval').hidden = false;
  log(inc, 'Waiting for your approval.');
  return new Promise((resolve) => {
    const answer = (ok) => { $('approval').hidden = true; inc.waiting = false; resolve(ok); };
    $('approve').onclick = () => answer(true);
    $('reject').onclick = () => answer(false);
  });
}

function finish(inc, resolved) {
  inc.resolved = resolved;
  inc.seconds = ((Date.now() - inc.t0) / 1000).toFixed(1);
  state.history.unshift(inc);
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
    `Started: ${inc.start}`,
    `Duration: ${inc.seconds} s`,
    `Risk: ${sc.risk}`,
    `Result: ${inc.resolved ? 'Resolved' : 'Kept blocked, not resolved'}`,
    '',
    `## Root cause\n${sc.cause}\nEvidence: ${sc.evidence}`,
    '',
    `## Safeguard\n${sc.guard}`,
    '',
    `## Timeline\n${inc.log.map((l) => `- ${l.t} ${l.text}`).join('\n')}`,
    '',
    `## Verification\n${sc.checks.map((c, i) => `- [${i < inc.passed ? 'x' : ' '}] ${c}`).join('\n')}`,
  ].join('\n');
}

let shown = null;
$('history').addEventListener('click', (e) => {
  const b = e.target.closest('[data-report]');
  if (!b) return;
  shown = state.history[b.dataset.report];
  $('report').textContent = report(shown);
  $('report-panel').hidden = false;
});
$('download').addEventListener('click', () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([report(shown)], { type: 'text/markdown' }));
  a.download = `incident-${shown.scenario.id}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
});
$('services').addEventListener('click', (e) => {
  const b = e.target.closest('.node');
  if (!b) return;
  state.selected = b.dataset.id;
  renderServices();
  renderChart();
});
$('scenarios').innerHTML = SCENARIOS.map((s) =>
  `<div class="scenario"><div><h2>${s.name}</h2><p>${s.what}${s.approval ? ' The fix needs your approval.' : ''}</p></div>
   <button class="btn" data-run="${s.id}">${s.button}</button></div>`).join('');
$('scenarios').addEventListener('click', (e) => {
  const b = e.target.closest('[data-run]');
  if (b) runScenario(b.dataset.run);
});
$('run-main').addEventListener('click', () => runScenario('auth'));
$('rules').innerHTML = RULES.map(([a, r]) => `<tr><td>${a}</td><td>${r}</td></tr>`).join('');

function route() {
  const view = currentView();
  document.querySelectorAll('[data-view]').forEach((s) => { s.hidden = s.dataset.view !== view; });
  document.querySelectorAll('nav a').forEach((a) => {
    if (a.hash === `#${view}`) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  render(); // the chart needs a visible width
}
window.addEventListener('hashchange', route);
window.addEventListener('resize', renderChart);

setInterval(() => {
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
