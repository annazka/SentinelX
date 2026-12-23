"use client";

import { useState } from "react";

export default function Command({ children }) {
  const [label, setLabel] = useState("Copy");

  async function copy() {
    try {
      await navigator.clipboard.writeText(children);
      setLabel("Copied");
    } catch {
      setLabel("Select to copy");
    }
    setTimeout(() => setLabel("Copy"), 2000);
  }

  return (
    <div className="command">
      <pre tabIndex={0}><code>{children}</code></pre>
      <button type="button" onClick={copy}><span role="status">{label}</span></button>
    </div>
  );
}
