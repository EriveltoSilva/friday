import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Jarvis",
  description: "O assistente virtual da organização",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="pt" className="dark h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
