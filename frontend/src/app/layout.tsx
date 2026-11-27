import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "PR Review Agent",
  description: "Reviews, HITL queue, trace spine, and agent economics",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", margin: 0, padding: "24px", background: "#fafafa", color: "#111" }}>
        {children}
      </body>
    </html>
  );
}
