import Image from "next/image";
import Closing from "./closing";
import Install from "./install";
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
  ["payments", "External API failure", "Local gateway or Next.js connector: return HTTP 503 on the protected route when the circuit breaker is open."],
  ["web", "Resource exhaustion", "Custom integration: apply limits within the application or its infrastructure."],
  ["web", "Sensitive error exposure", "Custom integration: activate an application-owned safe error handler."],
  ["db", "Transaction corruption", "Custom integration: compensate for a failed transaction using application rules."],
  ["db", "Race condition", "Custom integration: enforce idempotency for the affected operation."],
  ["web", "Unhandled exception", "Custom integration: enable application-specific validation."],
];

const screens = [
  ["overview", "Overview", "Health and response time, incident status and the latest safeguard."],
  ["incidents", "Incidents", "The cause, log evidence and test results of every incident."],
  ["agents", "Agents", "Agent connection status and last heartbeat."],
];

const questions = [
  ["Where does the dashboard run?", "The CLI opens the dashboard on 127.0.0.1 and reuses your saved CLI sign-in. Run sentinelx login if you need to refresh that session."],
  ["Can the AI run any command it wants?", "No. The agent accepts only eight safeguards, with no free parameters. Every AI proposal must also pass a policy check first."],
  ["Does everything run automatically?", "Autopilot can authorize a policy-checked safeguard you enabled for the application. With Autopilot off, you approve the action in the dashboard."],
  ["What if a check fails?", "The agent tries to roll the change back, and the incident is flagged for a person. The outcome is recorded in the timeline."],
  ["What can I do with only a URL?", "Monitor availability and response time. To monitor login, a database or an external API, point the agent at a health endpoint that actually checks that dependency."],
  ["What does automatic mitigation need?", "For an app you control, use the local gateway for login or external API failure, or install the Next.js circuit breaker on a server-side route. Other safeguards need their own execution, verification and rollback integration."],
  ["Are my logs sent as they are?", "The agent redacts recognized sensitive values before sending logs to the configured backend. The backend can send selected, redacted incident evidence to Gemini. Avoid collecting logs with secrets or personal data."],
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
          <h1 id="headline">Detect failures.<br />Contain the impact.</h1>
          <p>Check website availability by URL. Connect an application you control to apply policy-checked safeguards, verify their effect and roll back if verification fails.</p>
          <div className="actions"><Go href="#install">Install SentinelX</Go><a className="text-link" href="#how">See how it works</a></div>
        </Hero>

        <section className="light facts" aria-labelledby="facts-title">
          <h2 id="facts-title">Health checks and application logs.</h2>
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
          <h2 id="how-title">From detection to verification.</h2>
          <Steps />
        </section>

        <section className="screens" id="dashboard" aria-labelledby="screens-title">
          <div className="screens-copy">
            <h2 id="screens-title">Monitor from your local dashboard.</h2>
            <p>Inspect health checks, incident evidence, proposed actions and verification results. The screenshots show sample data.</p>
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
            <li><h3>Hosted Next.js circuit breaker</h3><p>Install the connector inside a server-side route you control. It stores breaker state in Supabase and blocks new calls to the guarded external API while open. The local agent sends authorized actions to the app’s HTTPS endpoints.</p></li>
            <li><h3>Application-specific recovery</h3><p>Database changes, resource limits and other application-specific actions require an integration you own. Provide the execution and rollback endpoints plus independent verification. The bundled gateway listens on loopback and supports ordinary HTTP traffic. It cannot restart containers, modify third-party sites or handle WebSocket upgrades.</p></li>
          </ul>
          <p className="scope-note">The dashboard runs on localhost. Detection and Autopilot use the configured SentinelX backend, which receives health telemetry and any logs you opt to send. Keep the agent running on a machine that can reach the application.</p>
        </section>

        <section className="light" id="validation" aria-labelledby="validation-title">
          <h2 id="validation-title">Tested on LaporKuy.</h2>
          <p className="scope-note">In local staging, the agent detected a simulated external API outage and Gemini analyzed the incident. Autopilot opened the circuit breaker with zero manual approvals. A deliberately failed verification check triggered automatic rollback.</p>
          <dl className="validation-results">
            <div><dt>Before containment</dt><dd>POST /api/analyze returned HTTP 200 with a successful Gemini call.</dd></div>
            <div><dt>While the breaker was open</dt><dd>HTTP 503 with zero new Gemini calls.</dd></div>
            <div><dt>After automatic rollback</dt><dd>HTTP 200 with a new successful Gemini call.</dd></div>
          </dl>
          <p className="scope-note">The full flow was verified locally with Supabase and test data. The same end-to-end test on a public Vercel deployment is still pending.</p>
        </section>

        <section className="light" id="failures" aria-labelledby="failures-title">
          <h2 id="failures-title">Eight monitored failure categories.</h2>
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
          <h2 id="questions-title">Common questions.</h2>
          <div>{questions.map(([q, a]) => <details key={q} name="questions"><summary>{q}</summary><p>{a}</p></details>)}</div>
        </section>

        <Install repo={repo} />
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
