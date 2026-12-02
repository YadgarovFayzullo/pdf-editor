import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    // Из-за src/middleware.ts Next копирует тело КАЖДОГО запроса (и /api/* вне matcher)
    // и по умолчанию обрывает его на 10 МБ — загрузка больше зависала. 60 МБ = предел
    // файла организации по умолчанию (50 МБ) + запас на multipart. Это же потолок для
    // max_file_mb любой организации (см. DEPLOY.md).
    middlewareClientMaxBodySize: "60mb",
    // По умолчанию прокси rewrites отдаёт 500 на ответ дольше 30 с; бэкенд сам
    // обрывает задачи PDF по PDF_TASK_TIMEOUT_SECONDS (90 с).
    proxyTimeout: 120_000,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.BACKEND_URL ?? "http://localhost:8000"}/:path*`,
      },
    ];
  },
};

export default nextConfig;
