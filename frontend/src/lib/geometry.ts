// Перевод координат страницы PDF (пункты, начало — левый верхний угол) в экранные пиксели.

export type ScreenRect = { left: number; top: number; width: number; height: number };

export function pdfRectToScreen(
  bbox: [number, number, number, number],
  pageWidth: number,
  displayWidth: number,
): ScreenRect {
  const k = displayWidth / pageWidth;
  const [x0, y0, x1, y1] = bbox;
  return { left: x0 * k, top: y0 * k, width: (x1 - x0) * k, height: (y1 - y0) * k };
}

export function displayFontSize(size: number, pageWidth: number, displayWidth: number): number {
  return (size * displayWidth) / pageWidth;
}

/** Масштаб картинки страницы: чётко на экране с любым devicePixelRatio.
 * Шаг 0.25 — соседние ширины окна попадают в один кэш; округление вверх — браузер
 * картинку только уменьшает (увеличение мылит текст). Сервер принимает 0.1..4. */
export function imageScale(pageWidth: number, displayWidth: number, dpr: number): number {
  const raw = (displayWidth / pageWidth) * dpr;
  const rounded = Math.ceil(raw * 4 - 1e-6) / 4;
  return Math.min(4, Math.max(0.25, rounded));
}
