"use client";

import Script from "next/script";
import { useEffect, useState } from "react";

const sessionKey = "sentinelx-session";
const dashboardPath = "/dashboard/index.html";

export default function Access() {
  const [signup, setSignup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [signedIn, setSignedIn] = useState(false);
  const [configuration, setConfiguration] = useState(null);

  useEffect(() => {
    setSignedIn(Boolean(sessionStorage.getItem(sessionKey)));
    const confirmation = new URLSearchParams(location.hash.slice(1));
    if (confirmation.has("access_token") || confirmation.has("error_description")) {
      history.replaceState(null, "", "/#masuk");
      setMessage(confirmation.get("error_description") || "Email confirmed. You can sign in now.");
      document.getElementById("masuk")?.scrollIntoView();
    }
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (!configuration || busy) return;
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setMessage("");
    try {
      const endpoint = new URL(signup ? "/auth/v1/signup" : "/auth/v1/token", configuration.supabaseUrl);
      if (signup) endpoint.searchParams.set("redirect_to", new URL("/", location.origin));
      else endpoint.searchParams.set("grant_type", "password");
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { apikey: configuration.supabaseKey, "Content-Type": "application/json" },
        body: JSON.stringify({ email: fields.get("email").trim(), password: fields.get("password") }),
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) {
        setMessage(response.status >= 500 ? "Sign-in is unavailable right now. Try again later." : signup ? "Could not create the account. Check your email and password." : "Wrong email or password.");
        return;
      }
      const session = await response.json();
      if (!session.access_token) {
        setSignup(false);
        setMessage("Open the confirmation link in your email, then sign in.");
        return;
      }
      sessionStorage.setItem(sessionKey, JSON.stringify({
        token: session.access_token, refresh: session.refresh_token, until: Date.now() + session.expires_in * 1000,
      }));
      location.assign(`${dashboardPath}?setup=1`);
    } catch {
      setMessage("Could not reach the sign-in service. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="access" id="masuk" aria-labelledby="masuk-title">
      <Script src="/dashboard/config.js" onReady={() => {
        if (typeof CONFIG !== "undefined" && CONFIG.supabaseUrl && CONFIG.supabaseKey && CONFIG.apiUrl) setConfiguration(CONFIG);
        else setMessage("The live dashboard is not configured yet.");
      }} onError={() => setMessage("Could not load the dashboard configuration.")} />
      <h2 id="masuk-title">{signup ? "Create your account" : "Sign in to the dashboard"}</h2>
      <div>
      {signedIn ? <a className="btn primary" href={dashboardPath}>Continue to the dashboard</a> : (
        <form onSubmit={submit}>
          <label>Email<input name="email" type="email" autoComplete="username" required /></label>
          <label>Password<input name="password" type="password" autoComplete={signup ? "new-password" : "current-password"} minLength={signup ? 8 : undefined} required /></label>
          <div className="actions">
            <button className="btn primary" type="submit" disabled={busy || !configuration}>{busy ? "Working…" : signup ? "Create account" : "Sign in"}</button>
            <button className="btn" type="button" disabled={busy} onClick={() => { setSignup(!signup); setMessage(""); }}>{signup ? "I have an account" : "Create an account"}</button>
          </div>
        </form>
      )}
      <p className="feedback" role="status">{message}</p>
      </div>
    </section>
  );
}
