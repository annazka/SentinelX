const fleetApi = live?.fleet;
// The Agents page: applications, their agents, one-time tokens and the installation guide.
const page = { issued: null, ask: null, busy: false, note: '' }; // issued: the token shown once. ask: a change that waits for a second click

const agentState = (a) => (a.revoked_at ? 'Revoked' : a.connection_status === 'online' ? 'Online' : a.last_seen_at ? 'Offline' : 'Never connected');
const stamp = (iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
const heartbeat = (a) => (a.last_seen_at ? `Last heartbeat ${stamp(a.last_seen_at)}` : 'No heartbeat yet');
const RISKY = {
  rotate: ['Rotate token', 'The current token stops working at once. The agent stays offline until you give it the new one.'],
  revoke: ['Revoke agent', 'This agent can never connect again. To watch the application again, register a new one.'],
};

function renderFleet() {
  if (currentView() !== 'agents') return;
  const { apps, agents, app } = state.fleet, off = page.busy ? 'disabled' : '';
  put('apps', apps.map((a) => {
    const on = a.application_id === app?.application_id;
    return `<button data-app="${a.application_id}" data-key="${a.application_id}" aria-pressed="${on}" ${off}><b>${esc(a.name)}</b><small>${on ? 'Shown now' : 'Show this one'}</small></button>`;
  }).join('') || '<p class="soft">No application yet.</p>');
  $('agents-title').textContent = app ? `Agents of ${app.name}` : 'Agents';
  if ($('fleet-note').textContent !== page.note) $('fleet-note').textContent = page.note;
  put('token', page.issued ? `<div class="issued"><strong>Copy this token now</strong><p>It is shown only once. If you lose it, rotate the token to get a new one.</p>
    <code id="token-value">${esc(page.issued.token)}</code><div class="actions"><button class="btn dark" data-copy="token-value">Copy token</button><button class="btn" id="token-done">I saved it</button></div></div>` : '');
  put('agent-list', agents.map((a) => {
    const st = agentState(a), ask = page.ask?.id === a.agent_id && RISKY[page.ask.what];
    return `<div class="agent"><div class="row"><b>${st}</b><code>${a.agent_id}</code></div><p class="soft">${heartbeat(a)}</p>${
      a.revoked_at ? '' : ask
        ? `<p>${ask[1]}</p><div class="actions"><button class="btn primary" data-sure="${page.ask.what}" data-key="sure" ${off}>${ask[0]}</button><button class="btn" data-cancel data-key="cancel">Cancel</button></div>`
        : `<div class="actions">${Object.entries(RISKY).map(([what, [name]]) => `<button class="btn" data-ask="${what}" data-id="${a.agent_id}" data-key="${what}-${a.agent_id}" ${off}>${name}</button>`).join('')}</div>`}</div>`;
  }).join('') || (app ? '<p class="soft">No agent yet. Run sentinelx init.</p>' : ''));

  put('guide', '<h2>Connect from the terminal</h2><p>From your application directory, run <code>sentinelx init</code> and <code>sentinelx start</code>. If you rotate a token, update <code>SENTINELX_AGENT_TOKEN</code> in that project’s <code>.sentinelx/.env</code> and restart its agent.</p><pre>sentinelx status</pre>');

}

// Runs one change and keeps a new token on screen. what: a name in fleetApi
async function change(what, ...args) {
  if (page.busy) return;
  // Changing the application would throw away a token that nobody has saved
  if (page.issued && what !== 'revoke') { page.note = 'Save the token below first, then choose "I saved it".'; renderFleet(); return; }
  Object.assign(page, { busy: true, note: '' });
  renderFleet();
  try {
    const result = await fleetApi[what](...args);
    if (result?.token) page.issued = result;
    page.ask = null;
  } catch (e) { page.note = e.status ? e.message : 'The backend did not answer.'; }
  page.busy = false;
  renderFleet();
  live?.poke();
}

async function copy(button) {
  const source = $(button.dataset.copy), before = button.textContent;
  try { await navigator.clipboard.writeText(source.textContent); button.textContent = 'Copied'; }
  catch { getSelection().selectAllChildren(source); button.textContent = 'Press Ctrl+C'; }
  setTimeout(() => { button.textContent = before; }, 1800);
}

document.querySelector('.fleet').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.copy) copy(b);
  else if (d.app) { if (d.app !== state.fleet.app?.application_id) change('choose', d.app); }
  else if (d.ask) { page.ask = { what: d.ask, id: d.id }; renderFleet(); $('agent-list').querySelector('[data-cancel]').focus(); }
  else if ('cancel' in d) { page.ask = null; renderFleet(); }
  else if (d.sure) change(d.sure, page.ask.id);
  else if (b.id === 'token-done') { page.issued = null; page.note = ''; renderFleet(); }
});

if (live) live.bootstrap().finally(route);
else route();
