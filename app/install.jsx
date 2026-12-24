import Command from "./command";

export default function Install({ repo }) {
  const connector = `${repo}/tree/main/connectors/nextjs`;
  return (
    <section className="install" id="install" aria-labelledby="install-title">
      <div className="install-copy">
        <h2 id="install-title">Install and connect.</h2>
        <p>Start with URL monitoring. Add a gateway or connector when you are ready to test automatic mitigation on an application you control.</p>
        <nav className="install-links" aria-label="Setup paths">
          <a href="#monitor">URL monitoring</a>
          <a href="#gateway">Local gateway</a>
          <a href="#nextjs">Hosted Next.js connector</a>
        </nav>
        <a className="text-link" href={`${repo}/tree/main/agent`}>Full agent guide</a>
      </div>
      <ol>
        <li id="monitor">
          <h3>1. Install the SentinelX CLI</h3>
          <p>Use a computer that can reach your target. You need Git, Python 3.10 or later, and pipx. On Windows, open PowerShell and check both prerequisites.</p>
          <Command>{"git --version\npy --version"}</Command>
          <p>Install pipx. If <code>py</code> fails but <code>python --version</code> works, use <code>python</code> in both commands.</p>
          <Command>{"py -m pip install --user pipx\npy -m pipx ensurepath"}</Command>
          <p>On macOS or Linux, install pipx with your package manager and run <code>pipx ensurepath</code>. Reopen your terminal, then install SentinelX from GitHub.</p>
          <Command>{'pipx install "git+https://github.com/annazka/SentinelX.git#subdirectory=agent"\nsentinelx --help'}</Command>
          <p>Already installed? Run <code>pipx upgrade sentinelx-agent</code> to update the CLI.</p>
        </li>
        <li>
          <h3>2. Register your app and select a health check</h3>
          <p>Run setup in your app folder or a dedicated monitoring folder. Use the same folder for the remaining commands. If signup asks you to verify your email, confirm it and resume with <code>sentinelx init</code>.</p>
          <Command>sentinelx init --signup</Command>
          <p>If you already have a SentinelX account, use:</p>
          <Command>sentinelx init</Command>
          <dl className="setup-fields">
            <div><dt>Account and application name</dt><dd>Enter your SentinelX email and password, then a recognizable name for the target. Password input is hidden.</dd></div>
            <div><dt>Website or health-check URL</dt><dd>Enter a full URL. Use your public homepage for uptime or a dependency health endpoint for a specific service. For a local app, use a URL such as <code>http://127.0.0.1:8000/health</code>.</dd></div>
            <div><dt>Source</dt><dd>Use <code>application</code> for a homepage, <code>external_api</code> for an external dependency, <code>auth</code> for login health or <code>database</code> for database health. Choose the source that matches what your endpoint checks.</dd></div>
            <div><dt>Optional log file</dt><dd>Use a file readable by the machine running the agent. Leave blank for URL-only monitoring. Keep credentials and the saved session in <code>.sentinelx/</code> out of Git.</dd></div>
          </dl>
        </li>
        <li>
          <h3>3. Start the agent and open your dashboard</h3>
          <p>Keep the agent running in its terminal. Closing it stops monitoring.</p>
          <Command>sentinelx start</Command>
          <p>Open a second terminal in the same folder. Check the backend and target HTTP responses, then open the dashboard.</p>
          <Command>{"sentinelx status\nsentinelx dashboard"}</Command>
          <p>The dashboard opens at <code>http://127.0.0.1:3000</code> and reuses the CLI sign-in. Check the heartbeat in <strong>Agents</strong> and response times in <strong>Overview</strong>. If the session expired, run <code>sentinelx login</code> and reopen the dashboard. If the port is busy, use <code>sentinelx dashboard --port 3001</code>.</p>
        </li>
        <li id="gateway">
          <h3>4A. Add the local gateway</h3>
          <p>Use this path for a running HTTP app you control, such as Next.js, FastAPI, Express or a Docker-hosted app. Publish a Docker app’s HTTP port to the host running the agent. Keep your app running and stop the agent with Ctrl+C before configuring it.</p>
          <Command>sentinelx integrate</Command>
          <p>Enter the app origin, a dependency health path, an unaffected public path returning HTTP 200 and the route prefix to protect. For example, customize these paths for a FastAPI app with an external API dependency:</p>
          <Command>sentinelx integrate --framework fastapi --upstream http://127.0.0.1:8000 --source external_api --health-path /health/upstream --public-path / --protected-path /api/checkout</Command>
          <p>Restart the agent with <code>sentinelx start</code> and send test traffic through <code>http://127.0.0.1:8088</code>. Protection applies to requests routed through this loopback gateway. Requests to the original app port go directly to the app.</p>
        </li>
        <li id="nextjs">
          <h3>4B. Connect a hosted Next.js app</h3>
          <p>Use this path for an app you can edit and redeploy. Start with a staging deployment and a separate staging Supabase database. The agent and dashboard stay on your computer.</p>
          <dl className="setup-fields">
            <div><dt>Monitor the real dependency</dt><dd>In Step 2, use the staging app’s HTTPS dependency health URL with source <code>external_api</code>. It should return a failure status when the dependency is unavailable.</dd></div>
            <div><dt>Install the server-side connector</dt><dd>Apply the SQL from the <a href={connector}>Next.js connector guide</a> in staging Supabase. Wrap the external API call in the guard after your app’s authorization check, and add authenticated apply and rollback routes.</dd></div>
            <div><dt>Configure staging secrets</dt><dd>Set the staging Supabase URL and secret key on the server. Use the app and agent IDs from <code>.sentinelx/.env</code> and a dedicated control token of at least 32 characters. Use the same control token at the CLI prompt. Keep secrets out of browser variables and Git.</dd></div>
            <div><dt>Set the verification contract</dt><dd>Copy <a href={`${repo}/blob/main/connectors/nextjs/application.integration.example.json`}>the sample JSON</a>. Enter the app ID and reachable HTTPS staging origin, plus the apply and rollback paths. Configure an independent public check and a guarded check expecting HTTP 503 with <code>sentinelx_safeguard_active</code>. If needed, use a separate low-privilege verification token.</dd></div>
          </dl>
          <p>Stop any running agent, then register your configured contract and start it again.</p>
          <Command>{"sentinelx integrate application.integration.json\nsentinelx start"}</Command>
        </li>
        <li>
          <h3>5. Enable Autopilot and verify in staging</h3>
          <p>After validating the integration in staging, run this from a separate terminal in the same folder. Your configured SentinelX backend must support application-level Autopilot.</p>
          <Command>sentinelx autopilot on</Command>
          <p>Trigger a controlled dependency outage. In the dashboard, check that the incident was detected, the configured action was authorized automatically, and both verification checks ran. To test rollback, deliberately fail one verification check and confirm the incident escalates and the guarded route reopens.</p>
          <p>After a successful gateway containment, wait until the upstream recovers, then run <code>sentinelx restore</code>. For the hosted connector, use its authenticated rollback endpoint with the recorded action ID. Run <code>sentinelx autopilot off</code> to stop new automatic authorizations.</p>
          <Command>sentinelx autopilot off</Command>
        </li>
      </ol>
    </section>
  );
}
