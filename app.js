const $ = (id) => document.getElementById(id);
const time = () => new Date().toLocaleTimeString('en-GB');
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

const STEPS = ['Detect', 'Diagnose', 'Contain', 'Repair', 'Verify'];
const LABEL = { ok: 'Healthy', down: 'Failing', guard: 'Blocked safely' };

function renderServices() {
  $('services').innerHTML = ['web', 'auth', 'payments', 'db'].map((id) => SERVICES.find((s) => s.id === id)).map((s) => {
    const st = state.status[s.id];
    const value = st === 'ok' ? `${state.series[s.id].at(-1)}<small>ms</small>` : '–';
    const cls = st === 'down' ? 'bad' : st === 'guard' ? 'guard' : '';
    return `<button class="service ${cls}" data-id="${s.id}" aria-pressed="${s.id === state.selected}">
      <b>${s.name}</b><span class="value">${value}</span><span class="state ${cls}">${LABEL[st]}</span></button>`;
  }).join('');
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
    `<line x1="40" x2="${w - 4}" y1="${y(v)}" y2="${y(v)}" stroke="#d3d8d5"/><text x="0" y="${y(v) + 4}" font-size="11" fill="#4d5752">${v}</text>`).join('');
  const step = (w - 44) / 59;
  const gaps = data.map((v, i) => (v === null ? `<rect x="${x(i) - step / 2}" y="15" width="${step + 0.5}" height="150" fill="#f8dedc"/>` : '')).join('');
  $('chart').innerHTML = `${gaps}${grid}<path d="${path}" fill="none" stroke="#14201b" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
  $('chart-note').textContent = `${s.name}, last 60 seconds, ms (red: no response)`;
}

function renderIncident() {
  const inc = state.last;
  if (!inc) {
    $('activity').innerHTML = '<li class="none">No incidents yet. All four services are answering.</li>';
    $('cause').innerHTML = '<p class="empty">The analysis appears here when something fails.</p>';
    $('checks').innerHTML = '<p class="empty">Each fix is tested before the service reopens.</p>';
    return;
  }
  const sc = inc.scenario;
  $('activity').innerHTML = inc.log.map((l) => `<li><time>${l.t}</time><span>${l.text}</span></li>`).join('');
  $('activity').scrollTop = $('activity').scrollHeight;
  $('cause').innerHTML = inc.analysed
    ? `<dl><div><dt>Risk</dt><dd><span class="pill ${sc.risk === 'Critical' ? 'bad' : 'wait'}">${sc.risk}</span></dd></div>
       <div><dt>Cause</dt><dd>${sc.cause}</dd></div>
       <div><dt>Evidence</dt><dd class="mono">${sc.evidence}</dd></div>
       <div><dt>Safeguard</dt><dd>${sc.guard}</dd></div></dl>`
    : '<p class="empty">Collecting logs and metrics…</p>';
  $('checks').innerHTML = sc.checks.map((c, i) =>
    `<div class="check"><span>${c}</span><span class="pill ${i < inc.passed ? 'good' : ''}">${i < inc.passed ? 'Passed' : 'Not run'}</span></div>`).join('');
}

function renderSteps() {
  const inc = state.last;
  $('steps').innerHTML = STEPS.map((name, i) => {
    let cls = '', note = 'Waiting';
    if (inc && i < inc.step) { cls = 'done'; note = 'Done'; }
    else if (inc && i === inc.step) {
      cls = inc.waiting || inc.held ? 'hold' : 'now';
      note = inc.waiting ? 'Needs approval' : inc.held ? 'Rejected' : 'In progress';
    }
    return `<li class="${cls}"><b>${name}</b><span>${note}</span></li>`;
  }).join('');
}

function renderHeadline() {
  const inc = state.run;
  let text = 'All services healthy. The agent is watching.';
  if (inc) text = `${inc.scenario.name}: ${inc.waiting ? 'waiting for your approval' : inc.held ? 'kept blocked, not fixed' : 'agent is handling it'}.`;
  else if (state.last?.held) text = `${state.last.scenario.name}: you kept the service blocked. It is not fixed yet.`;
  else if (state.last) text = `Last incident resolved in ${state.last.seconds} s. ${state.last.passed} of ${state.last.scenario.checks.length} checks passed.`;
  $('headline').textContent = text;
  const phase = $('phase');
  phase.textContent = !inc ? 'Watching' : inc.waiting ? 'Needs approval' : inc.held ? 'Blocked' : 'Responding';
  phase.className = `pill ${!inc ? '' : inc.waiting || inc.held ? 'wait' : 'bad'}`;
  document.querySelectorAll('[data-run], #run-main').forEach((b) => { b.disabled = !!inc; });
}

function renderHistory() {
  $('history').innerHTML = state.history.length
    ? `<table><thead><tr><th>Time</th><th>Incident</th><th>Result</th><th>Duration</th></tr></thead><tbody>${state.history.map((h, i) =>
      `<tr><td class="mono">${h.start}</td><td><button class="btn" data-report="${i}">${h.scenario.name}</button></td>
       <td><span class="pill ${h.resolved ? 'good' : 'wait'}">${h.resolved ? 'Resolved' : 'Kept blocked'}</span></td><td>${h.seconds} s</td></tr>`).join('')}</tbody></table>`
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
  const b = e.target.closest('.service');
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
  const view = ['overview', 'incidents', 'sandbox', 'policy'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  document.querySelectorAll('[data-view]').forEach((s) => { s.hidden = s.dataset.view !== view; });
  document.querySelectorAll('nav a').forEach((a) => {
    if (a.hash === `#${view}`) { a.setAttribute('aria-current', 'page'); $('page-title').textContent = a.textContent; }
    else a.removeAttribute('aria-current');
  });
}
window.addEventListener('hashchange', route);

setInterval(() => {
  SERVICES.forEach((s) => {
    const series = state.series[s.id];
    series.push(state.status[s.id] === 'ok' ? jitter(s.base) : null);
    series.shift();
  });
  $('clock').textContent = time();
  // Re-rendering would drop keyboard focus, so remember it.
  const focused = document.activeElement?.closest?.('.service')?.dataset.id;
  renderServices();
  if (focused) document.querySelector(`.service[data-id="${focused}"]`).focus();
  renderChart();
}, 1000);

$('clock').textContent = time();
route();
renderHistory();
render();
