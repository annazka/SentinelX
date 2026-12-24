import { Geologica } from "next/font/google";
import "./globals.css";

const geologica = Geologica({ subsets: ["latin"], weight: ["300", "400", "500", "600"] });

export const metadata = {
  title: "SentinelX | Application monitoring and incident mitigation",
  description: "Monitor a website by URL or connect your application for policy-checked mitigation, verification and rollback. View live incidents in your local dashboard.",
};

export const viewport = { themeColor: "#070708" };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body className={geologica.className}>{children}</body>
    </html>
  );
}
