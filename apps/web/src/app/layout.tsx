import type { Metadata } from "next";
import "@fontsource-variable/geist/index.css";
import "./globals.css";
import { Providers } from "@/components/providers";
export const metadata: Metadata = {
  title: "CloudPilot | Cloud deployment workspace",
  description:
    "Explore a local workspace for tracking projects, preview environments and production releases.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
