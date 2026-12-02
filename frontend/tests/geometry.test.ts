import { expect, test } from "vitest";
import { displayFontSize, imageScale, pdfRectToScreen } from "@/lib/geometry";

test("pdfRectToScreen scales", () => {
  expect(pdfRectToScreen([100, 50, 300, 70], 600, 900)).toEqual({ left: 150, top: 75, width: 300, height: 30 });
});
test("displayFontSize scales", () => expect(displayFontSize(12, 600, 900)).toBe(18));

test("imageScale учитывает devicePixelRatio и округляет до 0.25 вверх (браузер уменьшает — чётко)", () => {
  expect(imageScale(595, 800, 1)).toBe(1.5); // 1.344 → 1.5
  expect(imageScale(595, 800, 2)).toBe(2.75); // 2.689 → 2.75
  expect(imageScale(600, 900, 1)).toBe(1.5); // ровно 1.5 не уходит в 1.75 из-за погрешности
  expect(imageScale(612, 816, 1)).toBe(1.5); // 4/3 → 1.5
});
test("imageScale не выходит за пределы, которые принимает сервер", () => {
  expect(imageScale(600, 3000, 2)).toBe(4);
  expect(imageScale(6000, 100, 1)).toBe(0.25);
});
