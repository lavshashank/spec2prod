import type { Metadata, Viewport } from "next";
import { Poppins } from "next/font/google";
import { ABOUT, SHARE, SITE, TITLE } from "./site";
import "./globals.css";

const poppins = Poppins({ variable: "--font", subsets: ["latin"], weight: ["400", "500", "600"] });

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: TITLE,
  description: ABOUT,
  applicationName: "Spec2Prod",
  openGraph: { ...SHARE, title: TITLE, description: ABOUT },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = { themeColor: "#0b0b0c" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={poppins.variable}>
      <body>{children}</body>
    </html>
  );
}
