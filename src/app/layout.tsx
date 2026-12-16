import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Enterprise Data-Quality & Context Readiness Profiler",
  description:
    "Audit enterprise dataset schemas, PII guardrails, and business metric definitions before connecting MCP or A2A agents.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
