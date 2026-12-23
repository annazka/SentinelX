// The Agents page: applications, their agents, one-time tokens and the installation guide.
// Live mode sends every change to the backend (live.fleet). The simulation keeps them in memory until the page is reloaded.
const demoFleet = live ? null : (() => {
  const id = () => 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/x/g, () => Math.floor(Math.random() * 16).toString(16));
  const token = () => `sx_simulated_${id().replaceAll('-', '')}`;
  const shop = { application_id: id(), name: 'Demo shop' };
  const all = [{ application_id: shop.application_id, agent_id: id(), demo: true }];
  const show = (app) => { state.fleet.app = app; state.fleet.agents = all.filter((a) => a.application_id === app.application_id); };
  state.fleet.apps = [shop];
  show(shop);
  return {
    choose: async (appId) => show(state.fleet.apps.find((a) => a.application_id === appId)),
    addApp: async (name) => { const app = { application_id: id(), name }; state.fleet.apps.unshift(app); show(app); },
    addAgent: async () => { const agent = { application_id: state.fleet.app.application_id, agent_id: id() }; all.unshift(agent); show(state.fleet.app); return { ...agent, token: token() }; },
    rotate: async (agentId) => ({ agent_id: agentId, token: token() }),
    revoke: async (agentId) => { all.find((a) => a.agent_id === agentId).revoked_at = new Date().toISOString(); },
  };
})();
const fleetApi = live ? live.fleet : demoFleet;
const page = { issued: null, ask: null, busy: false, note: '' }; // issued: the token shown once. ask: a change that waits for a second click

const agentState = (a) => (a.revoked_at ? 'Revoked' : a.demo ? (state.agent.online ? 'Online' : 'Offline') : a.connection_status === 'online' ? 'Online' : a.last_seen_at ? 'Offline' : 'Never connected');
const stamp = (iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
const heartbeat = (a) => (a.demo ? (state.agent.online ? 'Last heartbeat just now' : `Last heartbeat at ${state.agent.lastSeen}`) : a.last_seen_at ? `Last heartbeat ${stamp(a.last_seen_at)}` : 'No heartbeat yet');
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
  $('add-agent').disabled = !app || page.busy;
  $('add-app').querySelector('button').disabled = page.busy;
  if ($('fleet-note').textContent !== page.note) $('fleet-note').textContent = page.note;
  put('token', page.issued ? `<div class="issued"><strong>Copy this token now</strong><p>It is shown only once. If you lose it, rotate the token to get a new one.</p>
    <code id="token-value">${esc(page.issued.token)}</code><div class="actions"><button class="btn dark" data-copy="token-value">Copy token</button><button class="btn" id="token-done">I saved it</button></div></div>` : '');
  put('agent-list', agents.map((a) => {
    const st = agentState(a), ask = page.ask?.id === a.agent_id && RISKY[page.ask.what];
    return `<div class="agent"><div class="row"><b>${st}</b><code>${a.agent_id}</code></div><p class="soft">${heartbeat(a)}</p>${
      a.demo ? '<p class="soft">Part of the simulation, so its token cannot be changed.</p>' : a.revoked_at ? '' : ask
        ? `<p>${ask[1]}</p><div class="actions"><button class="btn primary" data-sure="${page.ask.what}" data-key="sure" ${off}>${ask[0]}</button><button class="btn" data-cancel data-key="cancel">Cancel</button></div>`
        : `<div class="actions">${Object.entries(RISKY).map(([what, [name]]) => `<button class="btn" data-ask="${what}" data-id="${a.agent_id}" data-key="${what}-${a.agent_id}" ${off}>${name}</button>`).join('')}</div>`}</div>`;
  }).join('') || (app ? '<p class="soft">No agent yet. Register one to get its token.</p>' : ''));

  const target = page.issued?.agent_id || agents.find((a) => !a.revoked_at)?.agent_id;
  put('guide', `<h2>Install an agent</h2>
    <ol>
      <li><p>Register an agent and copy its token.</p></li>
      <li><p>In the <code>agent</code> folder, copy <code>.env.example</code> to <code>.env</code> and set these four values.</p>
        <pre id="env">SENTINELX_BACKEND_URL=${esc((live && CONFIG.apiUrl) || 'http://127.0.0.1:8000')}
SENTINELX_APPLICATION_ID=${app?.application_id || ''}
SENTINELX_AGENT_ID=${target || ''}
SENTINELX_AGENT_TOKEN=${page.issued ? esc(page.issued.token) : 'paste the token here'}</pre>
        <button class="btn" data-copy="env" data-key="env">Copy values</button></li>
      <li><p><b>For the sandbox:</b> copy <code>sandbox/.env.example</code> to <code>.env</code> in the project folder, fill in the application ID and a control token, then run this there.</p>
        <pre id="compose">docker compose -f docker-compose.sandbox.yml up --build</pre><button class="btn" data-copy="compose" data-key="compose">Copy command</button></li>
      <li><p><b>For a real application:</b> list its health checks in <code>.env</code> and leave the sandbox values empty. Then run this in the <code>agent</code> folder. <code>agent/README.md</code> explains how to let the agent apply safeguards.</p>
        <pre id="run">pip install -r requirements.txt
python -m sentinelx_agent.main</pre><button class="btn" data-copy="run" data-key="run">Copy commands</button></li>
      <li><p>The agent turns <b>Online</b> on this page after its first heartbeat.</p></li>
    </ol>`);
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
    if (what === 'addApp') $('add-app').reset();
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
  else if (b.id === 'add-agent') change('addAgent');
  else if (b.id === 'token-done') { page.issued = null; page.note = ''; renderFleet(); }
});
$('add-app').addEventListener('submit', (e) => { e.preventDefault(); const name = $('app-name').value.trim(); if (name) change('addApp', name); });

route();
