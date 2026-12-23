import { Geologica } from "next/font/google";
import "./globals.css";

const geologica = Geologica({ subsets: ["latin"], weight: ["300", "400", "500", "600"] });

export const metadata = {
  title: "SentinelX: detect incidents, restore services",
  description: "Monitor your application, contain incidents with approved safeguards, and verify the recovery from one dashboard.",
};

export const viewport = { themeColor: "#070708" };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body className={geologica.className}>{children}</body>
    </html>
  );
}
