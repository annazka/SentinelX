import Access from "./access";
import XPreview from "./x-preview";

const demo = "/dashboard/index.html?demo#sandbox";

const workflow = [
  ["Deteksi gangguan", "Agent memantau log dan health check. Sinyal yang cocok dengan aturan deteksi dicatat sebagai insiden."],
  ["Jalankan mitigasi", "Autopilot menganalisis bukti dan mengotorisasi aksi yang diizinkan policy untuk aplikasi yang mengaktifkannya."],
  ["Verifikasi hasil", "Agent memeriksa fungsi dan keamanan setelah aksi. Hasilnya tercatat di timeline insiden."],
];

const scenarios = [
  "Login failure", "Database failure", "External API failure", "Resource exhaustion",
  "Sensitive error exposure", "Transaction corruption", "Race condition", "Unhandled exception",
];

export default function LandingPage() {
  return (
    <>
      <header className="site-header shell">
        <a className="brand" href="#top">Sentinel<b>X</b></a>
        <nav aria-label="Navigasi utama">
          <a href="#alur">Cara kerja</a>
          <a href="#sandbox">Sandbox</a>
        </nav>
        <a className="button outline small" href="/dashboard/index.html">Dashboard <span aria-hidden="true">↗</span></a>
      </header>
      <main id="top">
        <section className="hero shell" aria-labelledby="headline">
          <div className="hero-copy">
            <p className="eyebrow"><span /> Pemulihan insiden aplikasi</p>
            <h1 id="headline">Deteksi insiden.<br /><em>Pulihkan layanan.</em></h1>
            <p className="intro">SentinelX memantau kesehatan aplikasi, menjalankan mitigasi yang diizinkan lewat Autopilot, dan memeriksa apakah layanan sudah pulih.</p>
            <div className="actions">
              <a className="button primary" href="/dashboard/index.html">Buka dashboard <span aria-hidden="true">↗</span></a>
              <a className="button outline" href={demo}>Coba simulasi <span aria-hidden="true">→</span></a>
            </div>
          </div>
          <XPreview />
        </section>
        <section className="section shell" id="alur">
          <h2>Dari deteksi sampai verifikasi</h2>
          <div className="workflow">
            {workflow.map(([title, description]) => (
              <article key={title}><h3>{title}</h3><p>{description}</p></article>
            ))}
          </div>
        </section>
        <section className="section sandbox shell" id="sandbox">
          <div><h2>Delapan skenario sandbox</h2><p>Kedelapannya sudah lulus uji Autopilot tanpa approval manual. Aplikasi nyata memerlukan konfigurasi agent serta integrasi mitigasi dan verifikasi.</p></div>
          <ul>{scenarios.map((scenario) => <li key={scenario}>{scenario}</li>)}</ul>
        </section>
        <Access />
      </main>
      <footer className="footer shell">
        <a className="brand" href="#top">Sentinel<b>X</b></a>
        <a href="https://github.com/annazka/SentinelX">GitHub <span aria-hidden="true">↗</span></a>
      </footer>
    </>
  );
}
