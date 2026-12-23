// The real backend. Turns its REST answers into the same shapes the simulation uses, so app.js draws both.
// `live` is null in the simulation: when config.js is empty, or when the address has ?demo.
const live = CONFIG.apiUrl && CONFIG.supabaseUrl && CONFIG.supabaseKey && !new URLSearchParams(location.search).has('demo') ? (() => {
  const POLL = 2500, OFFLINE_AFTER = 120_000; // the backend also stops trusting a heartbeat after 120 s
  const KEY = 'sentinelx-session';
  const APP_KEY = 'sentinelx-application';
  const KINDS = {
    authentication_failure: { service: 'auth', source: 'auth', action: 'enable_fail_closed', button: 'Crash login', name: 'Login failure', down: 'Login is down.', signs: 'Timeouts, crashes or refused connections in the login service.' },
    database_failure: { service: 'db', source: 'database', action: 'enter_database_limited_mode', button: 'Cut database', name: 'Database failure', down: 'The database is cut off.', signs: 'Lost connections or an exhausted connection pool.' },
    external_api_failure: { service: 'payments', source: 'external_api', action: 'open_circuit_breaker', button: 'Stall payments', name: 'Payment API failure', down: 'Payments are stalled.', signs: 'Timeouts or 502, 503 and 504 answers from the outside API.' },
    resource_exhaustion: { service: 'web', source: 'resource_exhaustion', action: 'apply_resource_limits', button: 'Exhaust resources', name: 'Resource exhaustion', down: 'Resources are exhausted.', signs: 'Resource pool capacity exceeded.' },
    sensitive_error_exposure: { service: 'web', source: 'sensitive_error_exposure', action: 'enable_safe_error_handler', button: 'Expose error', name: 'Sensitive error exposure', down: 'Secrets are leaking.', signs: 'Unsafe details in error responses.' },
    transaction_corruption: { service: 'db', source: 'transaction_corruption', action: 'rollback_failed_transaction', button: 'Corrupt transaction', name: 'Transaction corruption', down: 'A transaction is corrupted.', signs: 'Partial updates after a failed transaction.' },
    race_condition: { service: 'db', source: 'race_condition', action: 'enforce_idempotency_guard', button: 'Trigger race', name: 'Race condition', down: 'An operation ran twice.', signs: 'Duplicate execution of concurrent operations.' },
    unhandled_exception: { service: 'web', source: 'unhandled_exception', action: 'enable_exception_validation', button: 'Omit parameter', name: 'Unhandled exception', down: 'The app is crashing.', signs: 'Missing input causes an unhandled error.' },
  };
  const ACTIONS = {
    enable_fail_closed: 'Deny private data until login works',
    enter_database_limited_mode: 'Put the database in limited mode',
    open_circuit_breaker: 'Stop calling the payment API',
    apply_resource_limits: 'Apply resource limits',
    enable_safe_error_handler: 'Enable safe error handling',
    rollback_failed_transaction: 'Roll back the failed transaction',
    enforce_idempotency_guard: 'Enforce idempotency safeguards',
    enable_exception_validation: 'Enable exception validation',
  };
  const RULES_LIVE = [
    ['Read redacted logs and find the cause', 'Automatic'],
    ['Test a safeguard after applying it', 'Automatic'],
    ...Object.values(ACTIONS).map((a) => [a, 'Needs your approval']),
    ['Run any action outside this list', 'Never'],
    ['Turn off login checks to restore service', 'Never'],
  ];
  const STATUS = { detected: 'detected', investigating: 'analyzing', awaiting_approval: 'awaiting_approval', mitigating: 'repairing', verifying: 'verifying', resolved: 'resolved', escalated: 'escalated' };
  const EVENTS = {
    incident_detected: () => 'Detected in the logs',
    analysis_started: () => 'Analysis started',
    analysis_completed: (d) => (d.action_id ? `Cause found, risk is ${d.risk}` : 'Analysis done, no safe action found'),
    analysis_failed: () => 'Analysis failed',
    analysis_expired: () => 'Analysis took too long',
    policy_validated: () => 'Policy check passed',
    policy_rejected: () => 'Policy blocked the action',
    action_approved: () => 'You approved the safeguard',
    action_autopilot_authorized: () => 'Autopilot authorized the safeguard',
    action_rejected: () => 'You rejected the safeguard',
    action_dispatched: () => 'The agent took the action',
    dispatch_policy_rejected: () => 'Policy blocked the action before it ran',
    action_timed_out: () => 'The agent did not answer in time',
    action_result_received: (d) => (d.status === 'succeeded' ? 'Safeguard applied' : `Safeguard ${String(d.status).replace('_', ' ')}`),
    verification_passed: () => 'All checks passed',
    verification_failed: () => 'A check failed',
  };

  let session = JSON.parse(sessionStorage.getItem(KEY) || 'null');
  let app = null, agent = null, loaded = false, lost = false, lastUpdate = '';
  let sandbox = null, pending = [], acting = '', note = '', list = [], samples = {};
  let shownId = null, openId = null, sending = null, signingUp = false;
  let timer, busy = false, again = false;
  let boxed = null; // true: a sandbox application, false: a real one, null: not known yet
  const known = new Map(); // what a report says about an incident and the incident list does not
  const tried = new Set(), problems = new Map(); // analyses started here, and why one failed

  const clock = (iso) => new Date(iso).toLocaleTimeString('en-GB');
  const day = (iso) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  const fail = (status, message) => Object.assign(new Error(message), { status });

  // ---- Requests
  async function auth(path, body) {
    const r = await fetch(`${CONFIG.supabaseUrl.replace(/\/$/, '')}/auth/v1/${path}`, {
      method: 'POST', headers: { apikey: CONFIG.supabaseKey, 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(10_000),
    });
    const s = await r.json().catch(() => ({}));
    if (!r.ok) throw fail([400, 401, 403].includes(r.status) ? 401 : r.status, s.msg || s.error_description || 'Sign-in refused');
    if (!s.access_token) return false; // a new account that must be confirmed by email first
    session = { token: s.access_token, refresh: s.refresh_token, until: Date.now() + s.expires_in * 1000 };
    sessionStorage.setItem(KEY, JSON.stringify(session));
    return true;
  }

  let renewing = null; // Supabase accepts a refresh token once, so parallel requests share one renewal
  const renew = () => (renewing ??= auth('token?grant_type=refresh_token', { refresh_token: session.refresh }).finally(() => { renewing = null; }));

  async function api(path, body, timeout = 10_000) {
    if (!session) throw fail(401, 'Signed out');
    if (session.until - Date.now() < 60_000) await renew();
    const send = () => fetch(`${CONFIG.apiUrl.replace(/\/$/, '')}/api/v1${path}`, {
      method: body ? 'POST' : 'GET',
      headers: { Authorization: `Bearer ${session?.token}`, ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body), signal: AbortSignal.timeout(timeout),
    });
    let r = await send();
    if (r.status === 401) { await renew(); r = await send(); }
    if (!r.ok) {
      const detail = (await r.json().catch(() => ({}))).detail;
      throw fail(r.status, typeof detail === 'string' ? detail : `The backend answered ${r.status}.`);
    }
    return r.json();
  }

  // ---- Backend answers to what app.js draws
  function summary(i) {
    const kind = KINDS[i.scenario], more = known.get(i.incident_id);
    const t0 = Date.parse(i.detected_at);
    return {
      id: i.incident_id, status: more?.rejected ? 'rejected' : STATUS[i.status], detect: more?.detect, tried: !!more?.tried,
      facts: [], evidence: [], t0, start: `${day(i.detected_at)}, ${clock(i.detected_at)}`,
      seconds: i.resolved_at ? Math.max(0, (Date.parse(i.resolved_at) - t0) / 1000) : null,
      scenario: { ...kind, id: i.scenario, risk: i.risk ? i.risk[0].toUpperCase() + i.risk.slice(1) : 'Unknown', checks: [] },
      log: [], passed: 0, results: [],
    };
  }

  function detailed(r) {
    const inc = summary(r.incident), sc = inc.scenario;
    inc.status = STATUS[r.incident.status];
    const run = r.analysis_runs.at(-1), found = r.analysis_runs.findLast((x) => x.analysis)?.analysis;
    const action = r.actions.at(-1), checks = r.verification_results.at(-1)?.checks || [];
    const approval = action && r.approvals.find((a) => a.action_id === action.action_id);
    inc.analysed = !!found;
    inc.actionId = action?.action_id;
    const rollback = action?.evidence?.find((e) => /rollback/i.test(e)); // the agent reports a rollback only in these sentences
    const rolledBack = !!rollback && !/failed|could not/i.test(rollback);
    inc.applied = action?.status === 'succeeded' && !rolledBack;
    sc.cause = found?.suspected_cause || 'Not known yet.';
    sc.evidence = r.evidence.length ? `log: "${r.evidence.at(-1).message.slice(0, 160)}"` : 'No log lines attached.';
    sc.action = action ? ACTIONS[action.action_type] || action.action_type : 'None';
    sc.checks = checks.map((c) => (/^[a-z_]+$/.test(c.name) ? c.name[0].toUpperCase() + c.name.slice(1).replaceAll('_', ' ') : c.name)); // the agent sends names like sandbox_service_health
    inc.results = checks.map((c) => c.passed);
    inc.passed = inc.results.filter(Boolean).length;
    inc.proof = checks.map((c) => c.evidence);
    sc.security = checks.flatMap((c, i) => (c.category === 'security' ? [i] : []));
    inc.confidence = found?.confidence;
    inc.evidence = r.evidence.slice(-12).map((l) => ({ t: clock(l.timestamp), level: l.level, text: l.message.slice(0, 500) }));
    inc.ai = found && { text: found.rationale, by: `${found.model}, ${Math.round(found.confidence * 100)}% confident` };
    inc.log = r.timeline.flatMap((e) => {
      const entry = { t: clock(e.timestamp), text: EVENTS[e.event_type]?.(e.details) || e.event_type.replaceAll('_', ' ') };
      return e.event_type === 'action_result_received' && action ? [entry, ...(action.evidence || []).map((text) => ({ t: entry.t, text }))] : [entry];
    });

    // Where it stopped, and why
    if (inc.status === 'escalated') {
      if (!action) [inc.step, inc.why] = [1, 'The analysis did not find a safe action.'];
      else if (approval?.decision === 'rejected') { inc.status = 'rejected'; [inc.step, inc.why] = [2, 'You rejected the safeguard, so nothing was changed.']; }
      else if (action.status === 'rejected') [inc.step, inc.why] = action.dispatched_at ? [3, 'The agent refused the action, so nothing was changed.'] : [2, 'The policy blocked the action, so nothing was changed.'];
      else if (action.status !== 'succeeded') [inc.step, inc.why] = [3, action.status === 'timed_out' ? 'The agent did not answer in time. The safeguard may not be on.' : 'The agent could not apply the safeguard.'];
      else [inc.step, inc.why] = [4, rolledBack ? `Verification failed (${inc.passed} of ${checks.length} passed). The safeguard was rolled back.` : `Verification failed (${inc.passed} of ${checks.length} passed). Review the action evidence.`];
      inc.failed = inc.status === 'escalated';
    } else inc.step = { detected: 0, analyzing: 1, awaiting_approval: 2, repairing: 3, verifying: 4, resolved: 5 }[inc.status];

    const expired = run?.status === 'running' && Date.now() - Date.parse(run.started_at) > 600_000; // the backend allows a retry after 10 minutes
    inc.stalled = (inc.status === 'detected' && (problems.has(inc.id) || run?.status === 'failed') && !(tried.has(inc.id) && !problems.has(inc.id)))
      || (inc.status === 'analyzing' && expired);
    if (inc.stalled) inc.step = 1;
    inc.sent = action?.status === 'executing';
    const blocked = action?.status === 'rejected' && !approval && !action.dispatched_at;
    inc.facts = !action ? [['Policy check', found ? 'No action to check' : 'Waiting']] : [
      ['Policy check', action.status === 'proposed' ? 'Being checked' : blocked ? `Blocked. ${action.policy_reason || ''}` : 'Passed, needs your approval'],
      ['Authorization', approval ? (approval.decision === 'approved' ? 'Approved' : 'Rejected') : r.timeline.some((e) => e.event_type === 'action_autopilot_authorized') ? 'Autopilot authorized' : blocked ? 'Not needed' : app?.autopilot ? 'Waiting for Autopilot' : 'Waiting for you'],
      ['Execution', { approved: 'Waiting for the agent', executing: 'Running', succeeded: 'Done', failed: 'Failed', timed_out: 'Timed out', rejected: action.dispatched_at ? 'Refused by the agent' : 'Not run' }[action.status] || 'Waiting'],
      ['Rollback', rollback ? (rolledBack ? 'Done' : 'Failed. A person must check the application') : ['resolved', 'rejected'].includes(inc.status) ? 'Not needed' : inc.failed ? 'Not reported' : 'None so far'],
    ];
    if (sending && sending.actionId === inc.actionId && inc.status === 'awaiting_approval') inc.sending = sending.choice;
    return inc;
  }

  // The agent logs one line per health check per round: "Health check auth passed with HTTP 200; latency 4ms".
  // A service can have several checks. One bar is one round: the slowest answer, or a failure if any check failed.
  function readChecks(logs) {
    const bySource = {}, found = {};
    for (const l of logs) {
      if (!l.message.startsWith('Health check ')) continue;
      const ms = l.message.match(/HTTP [1-4]\d\d; latency (\d+)ms/)?.[1];
      (bySource[l.source] ||= []).push({ ms: ms ? Number(ms) : null, at: clock(l.timestamp) });
    }
    for (const { service: id, source } of Object.values(KINDS)) {
      (bySource[source] || []).forEach((check, round) => { // round 0 is the newest
        const bar = ((found[id] ||= [])[round] ||= { ...check });
        bar.ms = bar.ms === null || check.ms === null ? null : Math.max(bar.ms, check.ms);
      });
    }
    Object.values(found).forEach((rounds) => rounds.reverse());
    return found;
  }

  // "System metrics: cpu_percent=12.0 memory_percent=48.1", once per round
  const readMetrics = (logs) => logs.flatMap((l) => {
    const m = l.message.match(/cpu_percent=([\d.]+) memory_percent=([\d.]+)/);
    return m ? [{ cpu: Number(m[1]), memory: Number(m[2]), at: clock(l.timestamp) }] : [];
  }).reverse();

  // Detection time and whether a safeguard was tried are only in the reports, so read a few of those per round.
  async function learn(incidents) {
    const missing = incidents.slice(0, 20).filter((i) => known.get(i.incident_id)?.status !== i.status).slice(0, 5);
    await Promise.all(missing.map(async (i) => {
      const r = await optional(`/incidents/${i.incident_id}/report`);
      if (r) known.set(i.incident_id, { status: i.status, detect: r.metrics.detection_seconds, tried: r.actions.some((a) => ['succeeded', 'failed', 'timed_out'].includes(a.status)), rejected: detailed(r).status === 'rejected' });
    }));
  }

  // The backend answers 404 when this application is not the sandbox, and 503 when there is no sandbox at all.
  const readSandbox = (path) => api(path).then((box) => { boxed = true; return box; }).catch((e) => {
    if (!e.status || e.status === 401) throw e;
    if (e.status === 404 || /not configured/.test(e.message)) boxed = false;
    return null;
  });

  // A backend without a sandbox still works, so only a lost connection or session counts as an error here.
  const optional = (path) => api(path).catch((e) => { if (!e.status || e.status === 401) throw e; return null; });

  // ---- Keeping up with the backend
  async function analyse(id) {
    tried.add(id);
    problems.delete(id);
    poke();
    try { await api(`/incidents/${id}/analyze`, {}, 240_000); }
    catch (e) { if (e.status !== 409) problems.set(id, e.status ? e.message : 'The backend did not answer.'); }
    poke();
  }

  async function refresh() {
    if (!app) {
      const applications = await api('/applications');
      if (!session) return;
      state.fleet.apps = applications;
      const preferred = sessionStorage.getItem(APP_KEY);
      app = applications.find((item) => item.application_id === preferred) || applications[0];
      const selector = $('live-application');
      selector.replaceChildren(...applications.map((item) => new Option(item.name, item.application_id)));
      selector.hidden = !applications.length;
      if (app) selector.value = app.application_id;
    }
    if (!app) { loaded = true; return; }
    const base = `/applications/${app.application_id}`;
    const [agents, incidents, box, logs] = await Promise.all([
      api(`${base}/agents`), api(`/incidents?application_id=${app.application_id}&limit=200`), readSandbox(`${base}/sandbox/status`), optional(`${base}/logs?${state.metric === 'response' ? 'limit=200' : 'source=system&limit=60'}`),
    ]);
    if (!session) return;
    Object.assign(state.fleet, { agents, app });
    const seen = (a) => Date.parse(a.last_seen_at || 0);
    agent = agents.filter((a) => !a.revoked_at).sort((a, b) => seen(b) - seen(a))[0];
    [list, sandbox, samples] = [agent ? incidents.filter((i) => i.agent_id === agent.agent_id) : [], box?.scenarios || null, { ...samples, host: readMetrics(logs || []), ...(state.metric === 'response' && readChecks(logs || [])) }];
    state.agent = {
      online: !!agent && (agent.connection_status ? agent.connection_status === 'online' : agent.status !== 'offline' && Date.now() - seen(agent) < OFFLINE_AFTER),
      lastSeen: agent?.last_seen_at ? clock(agent.last_seen_at) : null,
    };

    // Show what is being handled now, then the one we were following, then whatever still needs a person.
    const working = list.find((i) => !['resolved', 'escalated'].includes(i.status));
    // Broken in the sandbox, but not reported by the agent yet
    pending = Object.keys(KINDS).filter((k) => sandbox?.[k]?.failing && !sandbox[k].mitigated && !openOf(k));
    const before = shownId;
    shownId = (working || (pending.length ? null : list.find((i) => i.incident_id === shownId) || list.find((i) => i.status === 'escalated')))?.incident_id;
    const focus = pending[0] || (shownId !== before && list.find((i) => i.incident_id === shownId)?.scenario);
    if (focus && focus !== focused) state.selected = KINDS[focus].service;
    focused = focus || focused;
    const inIncidents = currentView() === 'incidents';
    openId ||= shownId || incidents[0]?.incident_id;
    if (inIncidents) await learn(incidents);
    const report = shownId && await api(`/incidents/${shownId}/report`);
    const openReport = !inIncidents || !openId ? null : openId === shownId ? report : await api(`/incidents/${openId}/report`);
    if (!session) return;

    state.last = report ? detailed(report) : null;
    if (sending && !state.last?.sending) sending = null;
    SERVICES.forEach((s) => { state.status[s.id] = 'ok'; });
    list.filter((i) => i.status !== 'resolved').forEach((i) => { state.status[KINDS[i.scenario].service] = i.status === 'verifying' ? 'guard' : 'down'; });
    pending.forEach((k) => { state.status[KINDS[k].service] = 'down'; });
    if (state.last?.applied && state.last.status !== 'resolved') state.status[state.last.scenario.service] = 'guard';
    state.history = incidents.map(summary);
    if (openReport) state.open = detailed(openReport);
    loaded = true;

    // The two steps the backend leaves to its client
    const inc = state.last, action = report?.actions.at(-1);
    if (!app.autopilot && inc?.status === 'detected' && !report.analysis_runs.length && !tried.has(inc.id)) analyse(inc.id);
    if (!app.autopilot && inc?.status === 'analyzing' && action?.status === 'proposed') { await api(`/actions/${action.action_id}/validate`, {}); again = true; }
  }

  async function poke() {
    if (busy) { again = true; return; }
    if (!session) return;
    clearTimeout(timer);
    busy = true;
    try {
      do { again = false; await refresh(); } while (again && session);
      lost = false;
      lastUpdate = time();
    } catch (e) {
      if (e.status === 401) signOut('Your session has ended. Sign in again.');
      else lost = true;
    }
    busy = false;
    if (session) timer = setTimeout(() => (document.hidden ? idle() : poke()), POLL);
    draw();
  }
  const idle = () => { timer = null; }; // a hidden tab stops asking; visibilitychange starts it again

  const openOf = (kind) => list.find((i) => i.scenario === kind && i.status !== 'resolved');
  let focused = null; // the failure the chart last jumped to, so that it does not undo the visitor's own choice

  function renderSandbox() {
    const working = list.some((i) => !['resolved', 'escalated'].includes(i.status));
    const ready = loaded && !lost && !!sandbox;
    document.querySelectorAll('[data-trigger]').forEach((b) => {
      const kind = b.dataset.trigger, open = openOf(kind), broken = pending.includes(kind);
      b.disabled = !ready || !state.agent.online || !!acting || !!open || broken;
      b.textContent = acting === kind ? 'Sending' : KINDS[kind].button;
      showState(b.parentElement, !ready ? 'Unknown' : broken ? 'Failing' : open ? (open.status === 'escalated' ? 'Needs a person' : 'Being handled') : sandbox[kind]?.mitigated ? 'Safeguard on' : 'Healthy',
        !ready ? '' : broken ? 'The agent has not reported it yet.' : open?.status === 'escalated' ? 'A new one cannot start until the earlier incident is closed.' : '');
    });
    $('live-reset').disabled = !ready || !!acting || working || !Object.values(sandbox).some((s) => s.failing);
    $('live-reset').textContent = acting === 'reset' ? 'Resetting' : 'Reset sandbox';
    const text = note || (!loaded || lost ? '' : !sandbox ? (boxed === false ? 'This is a real application, so nothing can be broken from here. Its incidents are in Overview and Incidents.' : 'The sandbox is not answering.') : !state.agent.online ? 'The agent is offline, so a failure would not be noticed.' : working ? 'Reset is off while an incident is being handled.' : '');
    if ($('sandbox-note').textContent !== text) $('sandbox-note').textContent = text;
  }

  // kind: a scenario to break, or 'reset'
  async function control(kind) {
    if (acting || !app) return;
    acting = kind;
    note = '';
    renderSandbox();
    try {
      await api(`/applications/${app.application_id}/sandbox/${kind === 'reset' ? 'reset' : 'trigger'}`, kind === 'reset' ? {} : { scenario: kind }, 15_000);
      if (kind !== 'reset') { location.hash = 'overview'; focused = null; }
    } catch (e) { note = e.status ? e.message : 'The backend did not answer.'; }
    acting = '';
    poke();
  }

  function chart() {
    if (state.metric !== 'response') {
      const rows = samples.host || [], bars = Array.from({ length: 60 }, (_, i) => rows[rows.length - 60 + i]);
      hostChart(bars.map((r) => r && { v: r[state.metric] }), rows.length ? `last ${Math.min(60, rows.length)} readings` : '', (i) => bars[i].at);
      return;
    }
    const s = service(state.selected), data = samples[s.id] || [];
    const top = Math.max(1, ...data.map((d) => d.ms || 0));
    const bars = Array.from({ length: 60 }, (_, i) => data[data.length - 60 + i]);
    bars.forEach((d, i) => {
      const bar = $('chart').children[i];
      bar.className = d && d.ms === null ? 'out' : '';
      bar.style.height = !d ? '0' : d.ms === null ? '100%' : `${Math.max(4, (d.ms / top) * 70)}%`;
    });
    const shown = bars[state.hover ?? 59], name = `${s.name} response`;
    $('chart-name').textContent = data.length ? `${name}, last ${Math.min(60, data.length)} checks` : name;
    $('chart-now').className = shown?.ms === null ? 'bad' : '';
    $('chart-now').textContent = shown ? `${shown.ms === null ? 'Failed' : `${shown.ms} ms`} at ${shown.at}` : data.length ? '' : 'No health checks';
    $('chart').setAttribute('aria-label', `${s.name}: ${$('chart-now').textContent}`);
  }

  function draw() {
    render();
    if (session) renderSandbox();
    $('mode').textContent = boxed === null ? 'Live' : boxed ? 'Live, sandbox' : 'Live, real application';
  }

  async function decide(choice) {
    const inc = state.last;
    if (!inc?.actionId || sending) return;
    sending = { actionId: inc.actionId, choice };
    inc.sending = choice;
    problems.delete(inc.id);
    render();
    try { await api(`/actions/${inc.actionId}/${choice}`, { reason: null }); }
    catch (e) { sending = null; problems.set(inc.id, e.status ? e.message : 'The backend did not answer.'); }
    poke();
  }

  function signOut(message = '') {
    session = null;
    sessionStorage.removeItem(KEY);
    sessionStorage.removeItem(APP_KEY);
    $('live-application').hidden = true;
    clearTimeout(timer);
    app = agent = shownId = openId = sending = sandbox = focused = null;
    [list, pending, samples, note] = [[], [], {}, ''];
    loaded = lost = false;
    boxed = null;
    $('mode').textContent = 'Live';
    known.clear();
    state.fleet = { apps: [], agents: [], app: null };
    tried.clear();
    problems.clear();
    Object.assign(state, { last: null, open: null, history: [], agent: { online: false, lastSeen: null } });
    SERVICES.forEach((s) => { state.status[s.id] = 'ok'; });
    $('signin-error').textContent = message;
    route();
  }

  function headline() {
    if (!loaded) return lost ? ['No connection.', 'The backend is not answering. Trying again.'] : ['Connecting.', 'Loading your incidents.'];
    if (lost) return ['Reconnecting.', `The backend is not answering. What you see here is from ${lastUpdate}.`];
    if (!app) return ['No application yet.', 'Register an application on the Agents page, then connect an agent to it.'];
    if (!agent) return ['No agent yet.', `Register an agent for ${app.name} on the Agents page to start watching it.`];
    const inc = state.last, { online, lastSeen } = state.agent;
    const away = online ? '' : lastSeen ? ` The agent is offline, last seen at ${lastSeen}.` : ' The agent has not connected yet.';
    if (pending.length && !inc) return [KINDS[pending[0]].down, `The sandbox broke it. The agent reports a failure after three failed checks, usually within a minute.${away}`];
    if (!inc) return online ? ['All clear.', `${app.name} has no open incident and the agent is watching.`] : ['Agent offline.', away.trim()];
    const problem = problems.get(inc.id);
    if (inc.status === 'escalated') return ['Needs a person.', inc.why + away];
    if (inc.status === 'resolved') return ['Resolved.', `The safeguard for ${service(inc.scenario.service).name} works. ${inc.passed} of ${inc.scenario.checks.length} checks passed.${away}`];
    return [inc.scenario.down, (inc.stalled ? problem || 'The analysis did not finish.' : {
      detected: 'The agent reported it. The analysis is starting.',
      analyzing: inc.analysed ? 'The cause is known. The policy is being checked.' : 'The AI is reading the logs to find the cause.',
      awaiting_approval: app?.autopilot ? 'Autopilot is authorizing the safeguard.' : problem ? `Your decision was not saved. ${problem}` : 'The AI suggests a safeguard. It needs your approval.',
      repairing: inc.sent ? 'The agent is applying the safeguard.' : 'The safeguard is authorized. Waiting for the agent to pick it up.',
      verifying: 'The safeguard is on. The agent is testing it.',
      rejected: `${inc.why} It needs a person.`,
    }[inc.status]) + away];
  }

  function caption() {
    const inc = state.last;
    if (!loaded || lost || !state.agent.online) return 'No live data';
    if (!inc) return pending.length ? 'Waiting for the agent' : 'Each arm is one service';
    return { detected: `${service(inc.scenario.service).name} broke away`, analyzing: 'Searching the logs', awaiting_approval: 'Your decision', repairing: 'Applying the safeguard',
      verifying: 'Testing the safeguard', resolved: 'Each arm is one service', rejected: 'Needs a person', escalated: 'Needs a person' }[inc.status];
  }

  function shape() {
    const inc = state.last;
    if (inc?.status === 'escalated') return inc.applied ? 'lock' : 'solid';
    return { analyzing: 'search', awaiting_approval: 'ask', repairing: 'lock', verifying: 'x' }[inc?.status] || 'solid';
  }

  function signUp(on) {
    signingUp = on;
    VIEWS.signin = on ? ['Create an account.', 'Then register your first application and its agent.'] : ['Sign in.', 'Use your SentinelX account to see live incidents.'];
    $('signin-submit').textContent = on ? 'Create account' : 'Sign in';
    $('signin-switch').textContent = on ? 'I have an account' : 'Create an account';
    $('password').autocomplete = on ? 'new-password' : 'current-password';
    $('password').minLength = on ? 8 : 0;
    $('signin-error').textContent = '';
  }

  // The link in the confirmation email comes back with a session in the address. Remove it and ask for a normal sign-in.
  function fromEmail() {
    const back = new URLSearchParams(location.hash.slice(1));
    if (!back.has('access_token') && !back.has('error_description')) return;
    history.replaceState(null, '', location.pathname + location.search);
    $('signin-error').textContent = back.get('error_description') || 'Your email is confirmed. Sign in.';
  }

  const inApp = (path) => `/applications/${app.application_id}/agents${path}`;
  const choose = (id) => { sessionStorage.setItem(APP_KEY, id); location.reload(); };
  const fleet = {
    choose,
    addApp: async (name) => choose((await api('/applications', { name })).application_id),
    addAgent: async () => api(inApp(''), {}),
    rotate: async (id) => api(inApp(`/${id}/rotate`), {}),
    revoke: async (id) => { await api(inApp(`/${id}/revoke`), {}); },
  };

  function start() {
    state.agent = { online: false, lastSeen: null };
    document.body.classList.add('is-live');
    $('mode').textContent = 'Live';
    const selector = document.createElement('select');
    selector.id = 'live-application';
    selector.setAttribute('aria-label', 'Monitored application');
    selector.hidden = true;
    selector.onchange = () => {
      if (!page.issued) { choose(selector.value); return; }
      selector.value = app.application_id; // the page would reload and lose a token nobody has saved
      change('choose');
      location.hash = 'agents';
    };
    $('mode').before(selector);
    $('agent').removeAttribute('href');
    $('proof').textContent = 'Proof that it works';
    $('approval').querySelector('p').textContent = 'The policy lets this run only after you approve it. Nothing is changed until then.';
    const rows = Object.values(KINDS), kinds = Object.keys(KINDS);
    document.querySelector('.controls').innerHTML = `<div><h2>Start over</h2><p class="soft">Makes every service in the sandbox healthy again. Open incidents stay open.</p><button class="btn" id="live-reset">Reset sandbox</button></div>`;
    document.querySelector('.controls').insertAdjacentHTML('afterend', '<p class="soft" id="sandbox-note" data-view="sandbox" role="status"></p>');
    $('live-reset').onclick = () => control('reset');
    $('idle').querySelector('h2').textContent = 'Watching for';
    $('quick').innerHTML = onePerService(rows).map((k) => `<div>${flatX({ [k.service]: 0.8 })}<span><b>${k.name}</b><small>${k.signs}</small></span></div>`).join('') + ALL_EIGHT;
    $('scenarios').innerHTML = rows.map((k, i) => `<div class="scenario">${flatX({ [k.service]: 0.8 })}<div><b class="state"></b><h2>${k.name}</h2><p>${k.signs}</p><p class="soft">Safeguard: ${ACTIONS[k.action].toLowerCase().replace('api', 'API')}.</p><p class="reason"></p></div>
      <button class="btn" data-trigger="${kinds[i]}">${k.button}</button></div>`).join('');
    $('scenarios').onclick = (e) => { const b = e.target.closest('[data-trigger]'); if (b) control(b.dataset.trigger); };
    renderSandbox();
    $('approve').onclick = () => decide('approve');
    $('reject').onclick = () => decide('reject');
    $('run-main').onclick = () => { if (state.last?.stalled) analyse(state.last.id); };
    $('signout').hidden = false;
    $('signout').onclick = () => signOut();
    $('signin-switch').onclick = () => { signUp(!signingUp); route(); };
    fromEmail();
    $('signin').onsubmit = async (e) => {
      e.preventDefault();
      const button = e.submitter || e.target.querySelector('button');
      button.disabled = true;
      $('signin-error').textContent = '';
      try {
        const entered = await auth(signingUp ? 'signup' : 'token?grant_type=password', { email: $('email').value.trim(), password: $('password').value });
        e.target.reset();
        if (!entered) signUp(false);
        $('signin-error').textContent = entered ? '' : 'Account created. Open the link in your email, then sign in.';
        route();
      } catch (error) {
        $('signin-error').textContent = signingUp && error.status < 500 ? error.message : error.status === 401 ? 'The email or password is not right.' : 'The sign-in service is not answering. Try again.';
      }
      button.disabled = false;
    };
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !timer) poke(); });
  }

  return {
    fleet, start, headline, caption, shape, poke, chart, rules: RULES_LIVE,
    steps: ['Detect', 'Diagnose', 'Approve', 'Protect', 'Verify'],
    get signedIn() { return !!session; },
    get agentLabel() { return !session ? '' : !loaded ? 'Connecting' : lost ? 'Reconnecting' : !agent ? 'No agent' : state.agent.online ? 'Agent online' : 'Agent offline'; },
    get fresh() { return loaded && !lost && state.agent.online; },
    get autopilot() { return !!app?.autopilot; },
    get canDecide() { return loaded && !lost && !app?.autopilot; },
    open(inc) { openId = inc.id; state.open = inc; poke(); },
  };
})() : null;
