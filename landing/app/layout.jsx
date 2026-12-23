import "./globals.css";

export const metadata = {
  title: "SentinelX — Deteksi insiden dan pemulihan aplikasi",
  description: "Pantau kesehatan aplikasi, tangani insiden dengan Autopilot, dan verifikasi pemulihan dari satu dashboard.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="id">
      <body>{children}</body>
    </html>
  );
}
