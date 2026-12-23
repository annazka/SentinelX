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
  ["auth", "Login failure", "Private data stays closed until login works again."],
  ["db", "Database failure", "The application switches to a limited database mode."],
  ["payments", "External API failure", "Calls to that API are paused."],
  ["web", "Resource exhaustion", "Resource use is limited."],
  ["web", "Sensitive error exposure", "Visitors only see a safe error message."],
  ["db", "Transaction corruption", "The failed transaction is rolled back."],
  ["db", "Race condition", "The same operation cannot run twice."],
  ["web", "Unhandled exception", "Validation is turned on for the failing requests."],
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
  ["What does my application need?", "For monitoring, a health check or a log file the agent can read. For safeguards, your application must provide endpoints that apply and roll back each action."],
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
          <a href="#questions">Questions</a>
        </nav>
        <Go href="#install">Install</Go>
      </header>
      <main id="top">
        <Hero>
          <h1 id="headline">Detect incidents.<br />Restore services.</h1>
          <p>SentinelX reads your application logs, protects the part that fails, then tests whether the service has recovered.</p>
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
            <p className="rise"><b>8</b>Kinds of failure, each with its own safeguard</p>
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
              <p>If you do not have pipx on Windows yet, install it first, then open a new terminal.</p>
              <Command>{"py -m pip install --user pipx\npy -m pipx ensurepath"}</Command>
              <p>Then install SentinelX. This works on Windows, Linux and macOS.</p>
              <Command>{'pipx install "git+https://github.com/annazka/SentinelX.git#subdirectory=agent"'}</Command>
            </li>
            <li>
              <h3>Connect your application</h3>
              <p>Go to the folder of your application. If you need an account, create one and confirm your email.</p>
              <Command>sentinelx init --signup</Command>
              <p>Once you have an account, register the application. The tool asks for its name, its health check URL, what to monitor and an optional log file.</p>
              <Command>sentinelx init</Command>
            </li>
            <li>
              <h3>Start monitoring</h3>
              <p>Keep this terminal open while the agent runs.</p>
              <Command>sentinelx start</Command>
              <p>In a second terminal, in the same folder, check the connection and open the dashboard.</p>
              <Command>{"sentinelx status\nsentinelx dashboard"}</Command>
            </li>
            <li>
              <h3>Turn on safeguards</h3>
              <p>Your application needs endpoints that apply, roll back and verify each action. Describe them in a file based on the <a href={`${repo}/blob/main/agent/application.integration.example.json`}>example configuration</a>.</p>
              <Command>sentinelx integrate application.integration.json</Command>
              <p>Test the endpoints in staging, then restart the agent. Autopilot is turned on separately for each application in the SentinelX backend.</p>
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
