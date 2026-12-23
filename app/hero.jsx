"use client";

import { useEffect, useRef, useState } from "react";
import AsciiX from "./ascii-x";

const services = [["web", "Web server"], ["auth", "Login"], ["payments", "Payment API"], ["db", "Database"]];

// Break one service: its arm comes loose, then closes again.
export default function Hero({ children }) {
  const [gaps, setGaps] = useState({});
  const [status, setStatus] = useState("");
  const timers = useRef([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  function cut(id, name) {
    timers.current.forEach(clearTimeout);
    setGaps({ [id]: 1 });
    setStatus(`${name} is down.`);
    timers.current = [
      setTimeout(() => { setGaps({ [id]: 0.45 }); setStatus("Applying the safeguard."); }, 1700),
      setTimeout(() => { setGaps({}); setStatus(`Checks passed. ${name} is back.`); }, 3200),
    ];
  }

  return (
    <section className="hero" aria-labelledby="headline">
      <AsciiX className="hero-x" gaps={gaps} />
      <div className="hero-copy">{children}</div>
      <div className="cut" role="group" aria-labelledby="cut-label">
        <p id="cut-label">Try breaking a service</p>
        <div>{services.map(([id, name]) => <button type="button" key={id} aria-pressed={Boolean(gaps[id])} onClick={() => cut(id, name)}>{name}</button>)}</div>
        <p className="cut-status" role="status">{status || "This is an illustration. No real application is affected."}</p>
      </div>
    </section>
  );
}
