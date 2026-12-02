import type { Metadata } from "next";
import "./globals.css";
import { S } from "@/strings";

export const metadata: Metadata = { title: S.appName };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ru">
      <body className="min-h-screen bg-gray-50 text-gray-900 antialiased">{children}</body>
    </html>
  );
}
