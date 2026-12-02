import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const PY = path.resolve(__dirname, "../../backend/.venv/bin/python");

// Next с middleware по умолчанию обрезает тело запроса на 10 МБ (middlewareClientMaxBodySize),
// даже для /api/*, не попадающего в matcher: загрузка зависала. Проверяем через настоящий прокси.
test("PDF больше 10 МБ доходит до бэкенда через прокси", async ({ page }) => {
  const file = path.join(mkdtempSync(path.join(tmpdir(), "e2e-big-")), "big.pdf");
  const size = Number(execFileSync(PY, [path.resolve(__dirname, "make_big_pdf.py"), file, "15"], { encoding: "utf8" }));
  expect(size).toBeGreaterThan(15 * 1024 * 1024);

  await page.goto("/login");
  await page.getByPlaceholder("Электронная почта").fill("admin@e2e.test");
  await page.getByPlaceholder("Пароль").fill("e2e-password-1");
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL("**/");

  const res = await page.request.post("/api/documents", {
    multipart: { file: { name: "big.pdf", mimeType: "application/pdf", buffer: readFileSync(file) } },
    timeout: 60_000,
  });
  expect(res.status()).toBe(201);
  expect((await res.json()).page_count).toBe(1);
});
