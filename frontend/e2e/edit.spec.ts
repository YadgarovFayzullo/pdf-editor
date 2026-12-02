import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const PY = path.resolve(__dirname, "../../backend/.venv/bin/python");
const OLD = "от 01.03.2026";
const NEW = "от 02.03.2026";

async function downloadText(page: Page): Promise<string> {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Скачать" }).click(),
  ]);
  const file = path.join(mkdtempSync(path.join(tmpdir(), "e2e-")), "out.pdf");
  await download.saveAs(file);
  return execFileSync(PY, [path.resolve(__dirname, "pdf_text.py"), file], { encoding: "utf8" });
}

const pageImage = (page: Page) => page.locator("main img").first();

test("правка фрагмента, скачивание и отмена", async ({ page }) => {
  // вход
  await page.goto("/login");
  await page.getByPlaceholder("Электронная почта").fill("admin@e2e.test");
  await page.getByPlaceholder("Пароль").fill("e2e-password-1");
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL("**/");

  // загрузка
  await page.locator('input[type="file"]').setInputFiles(path.resolve(__dirname, "fixtures/contract.pdf"));
  await page.waitForURL("**/d/*");
  await expect(pageImage(page)).toBeVisible();

  // правка
  const oldSrc = await pageImage(page).getAttribute("src");
  await page.getByRole("button", { name: OLD }).click();
  const field = page.getByRole("textbox");
  await field.fill(NEW);

  // клик мимо: изменённое поле остаётся, «Скачать» недоступно
  await page.locator("main").click({ position: { x: 5, y: 5 } });
  await expect(field).toHaveValue(NEW);
  await expect(page.getByRole("link", { name: "Скачать" })).toHaveAttribute("aria-disabled", "true");

  // применяем
  await field.focus();
  await field.press("Enter");
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(pageImage(page)).not.toHaveAttribute("src", oldSrc!);
  await expect(page.getByRole("button", { name: NEW })).toBeVisible();

  let text = await downloadText(page);
  expect(text).toContain(NEW);
  expect(text).not.toContain(OLD);

  // Ctrl+Z возвращает старый текст
  await page.locator("body").click({ position: { x: 5, y: 200 } });
  await page.keyboard.press("Control+z");
  await expect(page.getByRole("button", { name: OLD })).toBeVisible();

  text = await downloadText(page);
  expect(text).toContain(OLD);
  expect(text).not.toContain(NEW);
});
