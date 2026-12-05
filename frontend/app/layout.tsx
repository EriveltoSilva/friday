import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Assistant",
  description: "Interface do assistente pessoal",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="pt" className="h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
