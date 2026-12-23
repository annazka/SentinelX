"use client";

import Script from "next/script";
import { useEffect, useRef, useState } from "react";

const services = [["web", "Web"], ["auth", "Login"], ["payments", "Payment API"], ["db", "Database"]];

export default function XPreview() {
  const [service, select] = useState("auth");
  const [modelReady, setModelReady] = useState(false);
  const stage = useRef(null);

  useEffect(() => {
    stage.current?.dispatchEvent(new Event("previewchange"));
  }, [service]);

  return (
    <div className="x-preview">
      <Script src="/dashboard/data.js" onReady={() => setModelReady(true)} />
      {modelReady && <Script src="/dashboard/x3d.js" />}
      <div className="x-stage" ref={stage} data-service={service}>
        <canvas id="x3d" aria-hidden="true" />
        <svg className="x-fallback" viewBox="0 0 256 256" aria-hidden="true">
          <path data-arm="web" d="M24 32H96L174.3 142.6L157.1 154.9Z" />
          <path data-arm="auth" d="M232 32L173 115.3L160.6 97.9Z" />
          <path data-arm="payments" d="M24 224H96L141 160.4L117 138.2Z" />
          <path data-arm="db" d="M174.3 142.6L232 224L157.1 154.9Z" />
        </svg>
      </div>
      <div className="x-controls" role="group" aria-label="Pilih layanan untuk simulasi gangguan">
        {services.map(([id, label]) => <button type="button" key={id} aria-pressed={service === id} onClick={() => select(service === id ? "" : id)}>{label}</button>)}
      </div>
      <p className="x-note" role="status">{service ? `Simulasi gangguan ${services.find(([id]) => id === service)[1]}` : "Simulasi saat semua layanan sehat"}</p>
    </div>
  );
}
