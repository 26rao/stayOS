import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import "./globals.css";

import { AuthProvider } from "@/lib/auth";

export const metadata: Metadata = {
  title: "StayOS — Intelligent Hospitality & Operations",
  description:
    "Modern hospitality SaaS unifying guest experience, property intelligence, and department operations.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={GeistSans.variable}>
      <body className="min-h-screen bg-ivory font-sans text-ink antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
