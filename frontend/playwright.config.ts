import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://localhost:3100", acceptDownloads: true },
  webServer: [
    {
      command: "sh e2e/start-backend.sh",
      url: "http://localhost:8100/auth/me",
      // /auth/me отвечает 401 — сервер жив
      ignoreHTTPSErrors: true,
      timeout: 60_000,
      reuseExistingServer: false,
    },
    {
      command: "BACKEND_URL=http://localhost:8100 npx next dev --port 3100",
      url: "http://localhost:3100/login",
      timeout: 120_000,
      reuseExistingServer: false,
    },
  ],
});
