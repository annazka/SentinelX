import XPreview from "./x-preview";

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
        </nav>
        <a className="button outline small" href="#instalasi">Instalasi <span aria-hidden="true">↓</span></a>
      </header>
      <main id="top">
        <section className="hero shell" aria-labelledby="headline">
          <div className="hero-copy">
            <p className="eyebrow"><span /> Pemulihan insiden aplikasi</p>
            <h1 id="headline">Deteksi insiden.<br /><em>Pulihkan layanan.</em></h1>
            <p className="intro">SentinelX memantau kesehatan aplikasi, menjalankan mitigasi yang diizinkan lewat Autopilot, dan memeriksa apakah layanan sudah pulih.</p>
            <div className="actions">
              <a className="button primary" href="#instalasi">Mulai instalasi <span aria-hidden="true">↓</span></a>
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
        <section className="section conditions shell" id="kondisi">
          <div><h2>Kondisi yang dipantau</h2><p>Hubungkan agent ke aplikasi untuk membaca health check dan log. Mitigasi otomatis memerlukan integrasi aplikasi serta pemeriksaan fungsi dan keamanan.</p></div>
          <ul>{scenarios.map((scenario) => <li key={scenario}>{scenario}</li>)}</ul>
        </section>
        <section className="section installation shell" id="instalasi">
          <h2>Instalasi & integrasi</h2>
          <p>Siapkan Git, Python 3.10 atau lebih baru, dan pipx di mesin yang dapat mengakses aplikasi. Untuk Windows, gunakan PowerShell.</p>
          <h3>1. Pasang CLI</h3>
          <pre><code>{'py -m pip install --user pipx\npy -m pipx ensurepath'}</code></pre>
          <p>Buka terminal baru, kemudian jalankan perintah berikut (Windows, Linux, atau macOS dengan pipx terpasang).</p>
          <pre><code>pipx install &quot;git+https://github.com/annazka/SentinelX.git#subdirectory=agent&quot;</code></pre>
          <h3>2. Hubungkan aplikasi</h3>
          <p>Masuk ke direktori proyek aplikasi. Buat akun jika belum punya, atau langsung inisialisasi dengan akun SentinelX yang sudah ada.</p>
          <pre><code>{'sentinelx init --signup\n# Setelah konfirmasi email, atau jika sudah punya akun:\nsentinelx init'}</code></pre>
          <p>Masukkan email, nama aplikasi, URL website atau health check yang nyata, jenis layanan, dan lokasi log jika tersedia. CLI membuat konfigurasi agent di direktori <code>.sentinelx</code>.</p>
          <h3>3. Mulai monitoring</h3>
          <pre><code>sentinelx start</code></pre>
          <p>Biarkan terminal agent berjalan. Buka terminal kedua di direktori aplikasi yang sama.</p>
          <pre><code>{'sentinelx status\nsentinelx dashboard'}</code></pre>
          <p>Dashboard terbuka di <code>http://127.0.0.1:3000</code>. Login dengan akun SentinelX yang sama dan lihat heartbeat agent serta hasil health check.</p>
          <h3>4. Hubungkan tindakan pemulihan</h3>
          <p>Untuk mitigasi otomatis, implementasikan endpoint apply, rollback, serta verifikasi fungsi dan keamanan di aplikasi target. Sesuaikan <a href="https://github.com/annazka/SentinelX/blob/main/agent/application.integration.example.json">contoh konfigurasi integrasi</a> dengan implementasi tersebut.</p>
          <pre><code>sentinelx integrate application.integration.json</code></pre>
          <p>CLI memeriksa struktur konfigurasi dan meminta token kontrol. Restart agent setelah menguji endpoint di staging. Autopilot perlu diaktifkan untuk ID aplikasi di backend SentinelX.</p>
          <p><a href="https://github.com/annazka/SentinelX/tree/main/agent">Panduan lengkap integrasi agent ↗</a></p>
        </section>
      </main>
      <footer className="footer shell">
        <a className="brand" href="#top">Sentinel<b>X</b></a>
        <a href="https://github.com/annazka/SentinelX">GitHub <span aria-hidden="true">↗</span></a>
      </footer>
    </>
  );
}
