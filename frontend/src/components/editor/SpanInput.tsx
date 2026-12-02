"use client";

import { useEffect, useRef, useState } from "react";
import type { SpanInfo } from "@/lib/api";
import type { ScreenRect } from "@/lib/geometry";
import { S } from "@/strings";

type Props = {
  span: SpanInfo;
  rect: ScreenRect;
  fontSize: number;
  /** null — успех (поле закроет владелец), строка — ошибка под полем. */
  onSubmit: (text: string) => Promise<string | null>;
  onCancel: () => void;
  /** Есть несохранённый текст или идёт запрос — панель инструментов ждёт. */
  onDirty: (dirty: boolean) => void;
  /** Enter не отправляет (идёт отмена/повтор или конфликт); текст остаётся в поле. */
  submitDisabled?: boolean;
};

// Флаги шрифта PyMuPDF: 2 — курсив, 4 — с засечками, 16 — жирный.
function fontStyle(span: SpanInfo) {
  const serif = span.flags & 4 || (/serif|times|roman|georgia|garamond|cambria/i.test(span.font) && !/sans/i.test(span.font));
  // Имя из PDF — первым: если такой шрифт есть в системе, поле совпадёт с картинкой.
  // Префикс подмножества «ABCDEF+» и начертание после «-» отбрасываем.
  const own = span.font.replace(/^[A-Z]{6}\+/, "").split(/[-,]/)[0].replace(/["\\]/g, "");
  const fallback = serif ? '"Noto Serif", "PT Serif", Cambria, "Times New Roman", serif' : 'Arial, "Noto Sans", sans-serif';
  return {
    fontFamily: own ? `"${own}", ${fallback}` : fallback,
    fontWeight: span.flags & 16 || /bold/i.test(span.font) ? 700 : 400,
    fontStyle: span.flags & 2 || /italic|oblique/i.test(span.font) ? "italic" : "normal",
    color: `#${span.color.toString(16).padStart(6, "0")}`,
  } as const;
}

const PAD_X = 3; // поле чуть шире фрагмента, текст остаётся на своём месте

export function SpanInput({ span, rect, fontSize, onSubmit, onCancel, onDirty, submitDisabled }: Props) {
  const initial = span.readable ? span.text : "";
  const [value, setValue] = useState(initial);
  const [busy, setBusy] = useState(false);
  // Правка принята сервером; поле (заблокированное) ждёт новую картинку страницы.
  const [committed, setCommitted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLInputElement>(null);
  const changed = value !== initial;
  const dirty = !committed && (busy || changed);

  useEffect(() => {
    onDirty(dirty);
    return () => onDirty(false);
  }, [dirty, onDirty]);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.focus();
    el.select();
  }, []);

  async function submit() {
    if (busy || submitDisabled) return;
    if (!changed) return onCancel();
    setBusy(true);
    setError(null);
    const err = await onSubmit(value);
    if (!err) setCommitted(true);
    else {
      setError(err);
      setBusy(false);
      requestAnimationFrame(() => ref.current?.focus());
    }
  }

  return (
    <div className="absolute z-10" style={{ left: rect.left - PAD_X, top: rect.top }}>
      <input
        ref={ref}
        value={value}
        readOnly={busy || submitDisabled}
        aria-busy={busy}
        aria-invalid={!!error}
        aria-label={S.editHint}
        spellCheck={false}
        onChange={(e) => {
          setValue(e.target.value);
          if (error) setError(null);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            submit();
          } else if (e.key === "Escape") {
            e.preventDefault();
            if (!busy) onCancel();
          }
        }}
        // Изменённый текст по потере фокуса не теряем (Alt+Tab за текстом, клик мимо):
        // отменяет только Esc, применяет Enter.
        onBlur={() => {
          if (!busy && !changed) onCancel();
        }}
        className={`block rounded-[3px] bg-white leading-none shadow-[0_1px_3px_rgba(0,0,0,0.12)] outline-none ring-2 transition-shadow ${
          error ? "ring-red-400/70" : "ring-blue-500/45"
        } ${busy ? "cursor-progress opacity-60" : ""}`}
        style={{
          ...fontStyle(span),
          fontSize,
          height: rect.height,
          minWidth: rect.width + PAD_X * 2,
          maxWidth: "min(90vw, 60rem)",
          padding: `0 ${PAD_X}px`,
          fieldSizing: "content",
        } as React.CSSProperties}
      />
      <div className="mt-1.5 whitespace-nowrap text-xs" aria-live="polite">
        {error ? (
          <span className="rounded bg-red-50 px-1.5 py-0.5 text-red-700 ring-1 ring-red-200">{error}</span>
        ) : (
          <span className="rounded bg-white/90 px-1.5 py-0.5 text-gray-500 shadow-sm">
            {busy ? S.saving : S.editHint}
          </span>
        )}
      </div>
    </div>
  );
}
