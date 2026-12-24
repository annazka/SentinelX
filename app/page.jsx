import Image from "next/image";
import Closing from "./closing";
import Command from "./command";
import Hero from "./hero";
import Steps from "./steps";

const repo = "https://github.com/annazka/SentinelX";

const ARMS = {
  web: "M24 32H96L174.3 142.6 157.1 154.9Z",
  auth: "M232 32 173 115.3 160.6 97.9Z",
  payments: "M24 224H96L141 160.4 117 138.2Z",
  db: "M174.3 142.6 232 224 157.1 154.9Z",
};

const failures = [
  ["auth", "Login failure", "Gateway safeguard: close the configured route while authentication is unavailable."],
  ["db", "Database failure", "Custom integration: switch the application to a limited database mode."],
  ["payments", "External API failure", "Gateway safeguard: return HTTP 503 on the configured route while its dependency is unavailable."],
  ["web", "Resource exhaustion", "Custom integration: apply limits within the application or its infrastructure."],
  ["web", "Sensitive error exposure", "Custom integration: activate an application-owned safe error handler."],
  ["db", "Transaction corruption", "Custom integration: compensate for a failed transaction using application rules."],
  ["db", "Race condition", "Custom integration: enforce idempotency for the affected operation."],
  ["web", "Unhandled exception", "Custom integration: enable application-specific validation."],
];

const screens = [
  ["overview", "Overview", "The failing service, the proposed safeguard and your approval."],
  ["incidents", "Incidents", "The cause, log evidence and test results of every incident."],
  ["agents", "Agents", "The last heartbeat of each agent, and its token."],
];

const questions = [
  ["Where does the dashboard run?", "On your own computer. The dashboard command opens it at 127.0.0.1, and you sign in with your SentinelX account."],
  ["Can the AI run any command it wants?", "No. The agent accepts only eight safeguards, with no free parameters. Every AI proposal must also pass a policy check first."],
  ["Does everything run automatically?", "Only for applications with Autopilot turned on. For the others, a safeguard runs after you approve it in the dashboard."],
  ["What if a check fails?", "The agent tries to roll the change back, and the incident is flagged for a person. The outcome is recorded in the timeline."],
  ["What can I do with only a URL?", "Monitor availability and response time. To monitor login, a database or an external API, point the agent at a health endpoint that actually checks that dependency."],
  ["What does automatic mitigation need?", "Your application must be under your control. The gateway can contain two kinds of failure on routes that pass through it. Other safeguards need application-owned endpoints for execution, verification and rollback."],
  ["Are my logs sent as they are?", "The agent redacts the sensitive data it recognizes before it sends logs to the backend."],
];

function Logo() {
  return <>Sentinel<svg viewBox="24 32 208 192" aria-hidden="true"><path d="M24 32H96L232 224ZM24 224H96L141 160.4 117 138.2ZM232 32 173 115.3 160.6 97.9Z" /></svg></>;
}

function Go({ href, children }) {
  return <a className="go" href={href}><span>{children}</span><i aria-hidden="true"><svg viewBox="0 0 16 16"><path d="M4 12 12 4M5 4h7v7" /></svg></i></a>;
}

export default function LandingPage() {
  return (
    <>
      <header className="bar">
        <a className="logo" href="#top" aria-label="SentinelX, back to top"><Logo /></a>
        <nav aria-label="Main">
          <a href="#how">How it works</a>
          <a href="#dashboard">Dashboard</a>
          <a href="#scope">Scope</a>
          <a href="#questions">Questions</a>
        </nav>
        <Go href="#install">Install</Go>
      </header>
      <main id="top">
        <Hero>
          <h1 id="headline">Detect incidents.<br />Restore services.</h1>
          <p>Monitor a website by URL, or connect a staging application you control to contain failures and verify the result.</p>
          <div className="actions"><Go href="#install">Install SentinelX</Go><a className="text-link" href="#how">See how it works</a></div>
        </Hero>

        <section className="light facts" aria-labelledby="facts-title">
          <h2 id="facts-title">An agent that keeps reading.</h2>
          <div className="facts-row">
            <figure className="rise">
              <pre>{"Health check auth\npassed with HTTP 200\n\n"}<b>{"FATAL heap out\nof memory\n\nHealth check auth\nreturned HTTP 503"}</b></pre>
              <figcaption>Sample of the logs the agent reads</figcaption>
            </figure>
            <p className="rise"><b>15 s</b>Default interval between log and health check readings</p>
            <p className="rise"><b>8</b>Failure categories recognized from matching signals</p>
            <p className="rise"><b>2</b>Kinds of test after a safeguard: function and security</p>
          </div>
        </section>

        <section className="light" id="how" aria-labelledby="how-title">
          <h2 id="how-title">From a bad log to a recovery.</h2>
          <Steps />
        </section>

        <section className="screens" id="dashboard" aria-labelledby="screens-title">
          <div className="screens-copy">
            <h2 id="screens-title">See it all in the dashboard.</h2>
            <p>See what broke, what the agent did and the proof. These pictures use sample data.</p>
          </div>
          <div className="screens-list">
            {screens.map(([file, title, text]) => (
              <figure key={file} className="rise">
                <Image src={`/landing/${file}.webp`} width={2040} height={1275} sizes="(max-width: 860px) 100vw, 66vw" alt={`The ${title} page of the SentinelX dashboard`} />
                <figcaption><h3>{title}</h3><p>{text}</p></figcaption>
              </figure>
            ))}
          </div>
        </section>

        <section className="light" id="scope" aria-labelledby="scope-title">
          <h2 id="scope-title">Where SentinelX fits.</h2>
          <ul className="scope-list">
            <li><h3>Website monitoring</h3><p>Give the agent a reachable URL. It measures HTTP availability and response time from the machine running the agent. Local logs are optional. A homepage check covers the homepage; a dependency check needs its own endpoint.</p></li>
            <li><h3>Mitigation through the local gateway</h3><p>For a running Next.js, FastAPI, Express or Docker-hosted HTTP app you control, select a real dependency health route, a public route and a route to protect. The gateway can close that route for authentication failure or return HTTP 503 for an external API failure. Only requests sent through the gateway receive protection.</p></li>
            <li><h3>Application-specific recovery</h3><p>Database changes, resource limits and other application-specific actions require an integration you own. Provide the execution and rollback endpoints plus independent verification. The bundled gateway listens on loopback and supports ordinary HTTP traffic. It cannot restart containers, modify third-party sites or handle WebSocket upgrades.</p></li>
          </ul>
          <p className="scope-note">The dashboard runs on localhost. Detection and Autopilot use the configured SentinelX backend, which receives health telemetry and any logs you opt to send. Keep the agent running on a machine that can reach the application.</p>
        </section>

        <section className="light" id="failures" aria-labelledby="failures-title">
          <h2 id="failures-title">Eight failures it recognizes.</h2>
          <ul className="failures">
            {failures.map(([arm, title, text]) => (
              <li key={title} className="rise">
                <svg viewBox="24 32 208 192" aria-hidden="true">{Object.entries(ARMS).map(([id, d]) => <path key={id} d={d} className={id === arm ? "hit" : ""} />)}</svg>
                <div><h3>{title}</h3><p>{text}</p></div>
              </li>
            ))}
          </ul>
        </section>

        <section className="light questions" id="questions" aria-labelledby="questions-title">
          <h2 id="questions-title">Questions.</h2>
          <div>{questions.map(([q, a]) => <details key={q} name="questions"><summary>{q}</summary><p>{a}</p></details>)}</div>
        </section>

        <section className="install" id="install" aria-labelledby="install-title">
          <div className="install-copy">
            <h2 id="install-title">Install and connect.</h2>
            <p>You need Git, Python 3.10 or newer and pipx on a machine that can reach your application. On Windows, use PowerShell.</p>
            <a className="text-link" href={`${repo}/tree/main/agent`}>Read the full agent guide</a>
          </div>
          <ol>
            <li>
              <h3>Install the command line tool</h3>
              <p>Check that Git and Python are available. On Windows, try <code>python --version</code> if <code>py</code> does not start. Use the working launcher in both commands below.</p>
              <Command>{"py -m pip install --user pipx\npy -m pipx ensurepath"}</Command>
              <p>On Linux or macOS, install pipx with your system package manager. Reopen the terminal after adding pipx to PATH. Then install SentinelX on Windows, Linux or macOS.</p>
              <Command>{'pipx install "git+https://github.com/annazka/SentinelX.git#subdirectory=agent"'}</Command>
              <Command>sentinelx --help</Command>
              <p>Already installed? Run <code>pipx upgrade sentinelx-agent</code> to get the current CLI.</p>
            </li>
            <li>
              <h3>Connect your application</h3>
              <p>Use your application folder or create a dedicated monitoring folder. Run setup and later commands from that same folder. If you need an account, use signup. If prompted to confirm your email, confirm it and continue with <code>sentinelx init</code>. If signup finishes setup, continue to Start monitoring.</p>
              <Command>sentinelx init --signup</Command>
              <p>With an existing account, sign in using the normal initialization command.</p>
              <Command>sentinelx init</Command>
              <dl className="setup-fields">
                <div><dt>Account</dt><dd>Your SentinelX email and password. The terminal hides password input.</dd></div>
                <div><dt>Application name</dt><dd>A name you can recognize in the dashboard.</dd></div>
                <div><dt>Website or health-check URL</dt><dd>The full URL the agent should request. For an app running on the agent’s machine, an example is <code>http://127.0.0.1:8000/health</code>.</dd></div>
                <div><dt>Source</dt><dd>Leave <code>application</code> for generic availability. Choose <code>auth</code> or <code>external_api</code> when the endpoint checks that dependency.</dd></div>
                <div><dt>Local log file</dt><dd>Optional. Leave blank if the agent cannot read logs from the application host. Keep generated credentials in the local <code>.sentinelx/</code> folder.</dd></div>
              </dl>
            </li>
            <li>
              <h3>Start monitoring</h3>
              <p>Keep this terminal open while the agent runs.</p>
              <Command>sentinelx start</Command>
              <p>In a second terminal, in the same folder, check the connection and open the dashboard.</p>
              <Command>{"sentinelx status\nsentinelx dashboard"}</Command>
              <p>Open <code>http://127.0.0.1:3000</code> and sign in with the same account. In Agents, look for <strong>Online</strong>. In Overview, check the response chart. If port 3000 is busy, use <code>sentinelx dashboard --port 3001</code>.</p>
            </li>
            <li>
              <h3>Turn on safeguards</h3>
              <p>Use staging or a local app you control. Keep the app running, stop the monitoring agent with Ctrl+C if it is already running, then configure the gateway from the same folder. In Docker, publish the app’s HTTP port to the agent’s host.</p>
              <Command>sentinelx integrate</Command>
              <p>Enter the application origin, the dependency source, the real health path, a public route returning HTTP 200, and the specific route prefix to protect. If framework detection is ambiguous, add <code>--framework nextjs</code>, <code>fastapi</code>, <code>express</code> or <code>docker</code>. Supply paths from your own app.</p>
              <Command>sentinelx integrate --framework fastapi --upstream http://127.0.0.1:8000 --source auth --health-path /health/auth --public-path / --protected-path /api/private</Command>
              <p>Start the agent again. Use <code>http://127.0.0.1:8088</code> to reach the protected application. From another terminal in the same folder, enable Autopilot. This requires a backend deployment with owner-controlled Autopilot enabled.</p>
              <Command>sentinelx start</Command>
              <Command>sentinelx autopilot on</Command>
              <p>During a controlled dependency outage in staging, check that the public route through the gateway still returns HTTP 200 and the configured route returns HTTP 403 for auth or HTTP 503 for an external API. Confirm the action and the two verification results in the dashboard.</p>
              <p>After the underlying dependency recovers, run <code>sentinelx restore</code> to release containment. Use <code>sentinelx autopilot off</code> to stop new automatic authorizations. For other recovery actions, use <a href={`${repo}/blob/main/agent/application.integration.example.json`}>the custom integration template</a>.</p>
            </li>
          </ol>
        </section>
      </main>
      <footer>
        <Closing />
        <div className="footer-row">
          <p>Made for GenHacks.</p>
          <nav aria-label="Footer"><a href="#top">Back to top</a><a href="#install">Install</a><a href={repo}>GitHub</a></nav>
        </div>
        <p className="wordmark" aria-hidden="true"><Logo /></p>
      </footer>
    </>
  );
}
