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
      setMessage(confirmation.get("error_description") || "Email terkonfirmasi. Silakan masuk.");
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
        setMessage(response.status >= 500 ? "Layanan autentikasi sedang tidak tersedia." : signup ? "Pendaftaran gagal. Periksa email dan kata sandi." : "Email atau kata sandi tidak valid.");
        return;
      }
      const session = await response.json();
      if (!session.access_token) {
        setSignup(false);
        setMessage("Buka tautan konfirmasi di email, lalu masuk.");
        return;
      }
      sessionStorage.setItem(sessionKey, JSON.stringify({
        token: session.access_token, refresh: session.refresh_token, until: Date.now() + session.expires_in * 1000,
      }));
      location.assign(`${dashboardPath}?setup=1`);
    } catch {
      setMessage("Gagal terhubung ke layanan autentikasi. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="section access shell" id="masuk">
      <Script src="/dashboard/config.js" onReady={() => {
        if (typeof CONFIG !== "undefined" && CONFIG.supabaseUrl && CONFIG.supabaseKey && CONFIG.apiUrl) setConfiguration(CONFIG);
        else setMessage("Dashboard live belum dikonfigurasi.");
      }} onError={() => setMessage("Konfigurasi dashboard belum bisa dimuat.")} />
      <h2>{signup ? "Buat akun SentinelX" : "Masuk ke dashboard"}</h2>
      {signedIn ? <a className="button primary" href={dashboardPath}>Lanjut ke dashboard <span aria-hidden="true">↗</span></a> : (
        <form onSubmit={submit}>
          <label>Email<input name="email" type="email" autoComplete="username" required /></label>
          <label>Kata sandi<input name="password" type="password" autoComplete={signup ? "new-password" : "current-password"} minLength={signup ? 8 : undefined} required /></label>
          <div className="actions">
            <button className="button primary" type="submit" disabled={busy || !configuration}>{busy ? "Memproses…" : signup ? "Daftar" : "Masuk"}</button>
            <button className="button outline" type="button" disabled={busy} onClick={() => { setSignup(!signup); setMessage(""); }}>{signup ? "Sudah punya akun" : "Buat akun"}</button>
          </div>
        </form>
      )}
      <p className="feedback" role="status">{message}</p>
    </section>
  );
}
