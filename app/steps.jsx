"use client";

import { useEffect, useRef, useState } from "react";
import AsciiX from "./ascii-x";

const steps = [
  ["Detect", "The agent reads logs and health checks. When they match a detection rule, an incident is opened.", { auth: 1 }],
  ["Diagnose", "Gemini analyzes selected incident evidence, reports a suspected cause and can propose a safeguard.", { auth: 0.8 }],
  ["Protect", "The policy checks the proposal. Autopilot can authorize a permitted action you configured for the application.", { auth: 0.4 }],
  ["Verify", "The agent checks that an unaffected route still works and that containment took effect. If verification fails, it attempts rollback and escalates the incident.", {}],
];

export default function Steps() {
  const [active, setActive] = useState(0);
  const list = useRef(null);

  useEffect(() => {
    const items = [...list.current.children];
    const line = matchMedia("(max-width: 860px)").matches ? 74 : 55; // where the text sits below the pinned X
    const watch = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) setActive(items.indexOf(entry.target));
    }, { rootMargin: `-${line}% 0px -${99 - line}% 0px` });
    items.forEach((item) => watch.observe(item));
    return () => watch.disconnect();
  }, []);

  return (
    <div className="steps">
      <ol ref={list}>
        {steps.map(([title, text], i) => <li key={title} className={i === active ? "now" : ""}><h3>{title}</h3><p>{text}</p></li>)}
      </ol>
      <div className="steps-x"><AsciiX tone="steel" size={0.35} gaps={steps[active][2]} /></div>
    </div>
  );
}
