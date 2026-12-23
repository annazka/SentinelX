(() => {
  if (!live) return;
  const dialog = $('onboarding');
  const form = $('onboarding-form');
  const status = $('onboarding-status');
  const install = $('onboarding-install');
  const finish = $('onboarding-finish');
  let application, registration, healthCheck, timer;
  let checking = false;

  const setup = [
    '& {',
    'if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Install Git dulu." }',
    'if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw "Install Python 3.12 dan Python Launcher dulu." }',
    'Add-Type -AssemblyName System.Windows.Forms',
    '$picker = New-Object System.Windows.Forms.OpenFileDialog',
    '$picker.Title = "Pilih konfigurasi SentinelX yang diunduh"',
    '$picker.Filter = "SentinelX (sentinelx-*.env)|sentinelx-*.env"',
    'if ($picker.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { return }',
    '$file = $picker.FileName',
    'if ($picker.FileName -notmatch "sentinelx-([a-f0-9-]{36})[.]env$") { throw "Pilih file konfigurasi SentinelX." }',
    '$folder = Join-Path $env:LOCALAPPDATA ("SentinelX\\" + $Matches[1])',
    'New-Item -ItemType Directory -Path (Split-Path -Parent $folder) -Force | Out-Null',
    'if (-not (Test-Path -LiteralPath $folder)) { git clone --depth 1 https://github.com/annazka/SentinelX.git $folder; if ($LASTEXITCODE -ne 0) { throw "Gagal mengambil SentinelX dari GitHub." } }',
    'Push-Location -LiteralPath (Join-Path $folder "agent")',
    'try {',
    'if (-not (Test-Path -LiteralPath ".venv\\Scripts\\python.exe")) { py -3.12 -m venv .venv; if ($LASTEXITCODE -ne 0) { throw "Gagal membuat virtual environment." } }',
    '& ".venv\\Scripts\\python.exe" -m pip install -r requirements.txt',
    'if ($LASTEXITCODE -ne 0) { throw "Gagal memasang dependensi agent." }',
    'Copy-Item -LiteralPath $file -Destination ".env"',
    '& ".venv\\Scripts\\python.exe" -m sentinelx_agent.main',
    '} finally { Pop-Location }',
    '}',
  ].join('\n');

  async function checkAgent() {
    if (!dialog.open || !registration || checking) return;
    checking = true;
    try {
      const agents = await live.onboarding.readAgents(application.application_id);
      if (!dialog.open) return;
      const agent = agents.find((item) => item.agent_id === registration.agent_id);
      const online = agent?.connection_status === 'online';
      status.textContent = online ? 'Agent online. Dashboard akan menampilkan data saat health check pertama masuk.'
        : 'Menunggu heartbeat dari agent. Jalankan perintah setup dan biarkan terminal tetap terbuka.';
      finish.hidden = !online;
    } catch {
      if (dialog.open) status.textContent = 'Status agent belum bisa dimuat. SentinelX akan mencoba lagi.';
    } finally {
      checking = false;
      if (dialog.open) timer = setTimeout(checkAgent, 4000);
    }
  }

  function open() {
    if (!live.signedIn || dialog.open) return;
    dialog.showModal();
    if (registration) checkAgent();
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.submitter || form.querySelector('button[type="submit"]');
    if (button.disabled || registration) return;
    const fields = new FormData(form);
    const name = fields.get('name').trim();
    let url;
    try {
      url = new URL(fields.get('url'));
      if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || url.hash || url.href.includes('${')) throw new Error();
      if (!name) throw new Error();
    } catch {
      status.textContent = 'Isi nama dan URL HTTP(S) health check tanpa kredensial atau fragmen.';
      return;
    }
    const source = fields.get('source');
    healthCheck = { name: 'Website health', url: url.href, source };
    button.disabled = true;
    $('close-onboarding').disabled = true;
    status.textContent = 'Mendaftarkan aplikasi dan agent…';
    try {
      application ||= await live.onboarding.createApplication(name);
      registration = await live.onboarding.registerAgent(application.application_id);
      form.hidden = true;
      install.hidden = false;
      status.textContent = 'Agent terdaftar. Unduh konfigurasi untuk memulai.';
      checkAgent();
    } catch (error) {
      if (application) form.elements.name.readOnly = true;
      status.textContent = `Pendaftaran belum selesai. ${error.status ? error.message : 'Coba lagi setelah backend dapat dijangkau.'}`;
    } finally {
      button.disabled = false;
      $('close-onboarding').disabled = false;
    }
  });

  $('onboarding-download').onclick = () => {
    const values = {
      SENTINELX_BACKEND_URL: CONFIG.apiUrl,
      SENTINELX_APPLICATION_ID: application.application_id,
      SENTINELX_AGENT_ID: registration.agent_id,
      SENTINELX_AGENT_TOKEN: registration.token,
      SENTINELX_HEALTH_CHECKS_JSON: JSON.stringify([healthCheck]),
    };
    const env = Object.entries(values).map(([name, value]) => `${name}=${JSON.stringify(value)}`).join('\n') + '\n';
    const href = URL.createObjectURL(new Blob([env], { type: 'application/octet-stream' }));
    const link = document.createElement('a');
    link.href = href;
    link.download = `sentinelx-${registration.agent_id}.env`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  };
  $('copy-agent-setup').onclick = async () => {
    try {
      await navigator.clipboard.writeText(setup);
      status.textContent = 'Perintah tersalin. Tempel ke PowerShell dan pilih file konfigurasi.';
    } catch {
      const command = $('onboarding-command');
      command.value = setup;
      command.hidden = false;
      command.focus();
      command.select();
    }
  };
  $('onboarding-check').onclick = () => { clearTimeout(timer); checkAgent(); };
  finish.onclick = () => live.onboarding.openOverview(application.application_id, healthCheck.source);
  $('open-onboarding').onclick = open;
  $('close-onboarding').onclick = () => dialog.close();
  dialog.addEventListener('cancel', (event) => {
    if ($('close-onboarding').disabled) event.preventDefault();
  });
  dialog.addEventListener('close', () => clearTimeout(timer));

  const request = new URL(location.href);
  if (request.searchParams.get('setup') === '1' && live.signedIn) {
    request.searchParams.delete('setup');
    history.replaceState(null, '', request.pathname + request.search + request.hash);
    open();
  }
})();
