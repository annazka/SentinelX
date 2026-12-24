"use client";

import { useEffect, useState } from "react";
import AsciiX from "./ascii-x";

const services = ["web", "auth", "payments", "db"];

// A random arm comes loose, half closes, then heals. Never the same arm twice in a row.
export default function Hero({ children }) {
  const [gaps, setGaps] = useState({});

  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let timer, last;
    const after = (ms, next) => { timer = setTimeout(next, ms); };
    function cut() {
      const others = services.filter((id) => id !== last);
      last = others[Math.floor(Math.random() * others.length)];
      setGaps({ [last]: 1 });
      after(1700, () => {
        setGaps({ [last]: 0.45 });
        after(1200, () => { setGaps({}); after(1400, cut); });
      });
    }
    after(2200, cut);
    return () => clearTimeout(timer);
  }, []);

  return (
    <section className="hero" aria-labelledby="headline">
      <AsciiX className="hero-x" gaps={gaps} />
      <div className="hero-copy">{children}</div>
    </section>
  );
}
