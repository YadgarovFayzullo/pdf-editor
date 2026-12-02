"use client";

import { useEffect, useRef, useState } from "react";
import { getLayout, pageImageUrl, type PageKind, type PageLayout, type SpanInfo } from "@/lib/api";
import { imageScale } from "@/lib/geometry";
import { S } from "@/strings";
import { SpanOverlay } from "./SpanOverlay";

type Props = {
  docId: string;
  index: number;
  kind: PageKind;
  /** Текущая ревизия документа — для адресов картинок при загрузке. */
  docRev: number;
  /** Ревизия, на которой эта страница менялась последний раз: выросла — перезагрузить. */
  version: number;
  /** Экранных пикселей на пункт PDF. */
  pxPerPt: number;
  /** Размер до загрузки своего layout (из первой страницы) — чтобы не было скачков. */
  fallback: { width: number; height: number };
  initial?: PageLayout;
  /** Фрагменты не кликаются (идёт другая правка, отмена/повтор, конфликт). */
  disabled: boolean;
  /** Открытое поле не отправляет правку (идёт отмена/повтор, конфликт). */
  submitDisabled: boolean;
  onEdit: (page: number, span: SpanInfo, text: string) => Promise<string | null>;
  onDirty: (dirty: boolean) => void;
};

type Shown = { layout: PageLayout; src: string; version: number; displayWidth: number };

/** Загрузить картинку в кэш браузера; при отмене (signal) загрузка обрывается. */
function preload(src: string, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const abort = () => {
      img.onload = img.onerror = null;
      img.src = "";
      reject(new DOMException("aborted", "AbortError"));
    };
    if (signal.aborted) return abort();
    signal.addEventListener("abort", abort, { once: true });
    img.onload = () => {
      signal.removeEventListener("abort", abort);
      resolve();
    };
    img.onerror = () => {
      signal.removeEventListener("abort", abort);
      reject(new Error("image"));
    };
    img.src = src;
  });
}

// Страница считается «рядом», только если задержалась в зоне: при быстрой прокрутке
// пролетевшие страницы не грузятся.
const NEAR_DELAY_MS = 150;

export function PageView(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [shown, setShown] = useState<Shown | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const layoutCache = useRef<{ version: number; layout: PageLayout } | null>(
    p.initial ? { version: p.version, layout: p.initial } : null,
  );
  const docRev = useRef(p.docRev);
  useEffect(() => {
    docRev.current = p.docRev;
  }, [p.docRev]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const io = new IntersectionObserver(
      ([e]) => {
        clearTimeout(timer);
        if (e.isIntersecting) timer = setTimeout(() => setNear(true), NEAR_DELAY_MS);
        else setNear(false);
      },
      { rootMargin: "100% 0px" },
    );
    io.observe(el);
    return () => {
      clearTimeout(timer);
      io.disconnect();
    };
  }, []);

  const size = shown?.layout ?? layoutCache.current?.layout ?? p.fallback;
  const displayWidth = Math.round(size.width * p.pxPerPt);
  const displayHeight = Math.round(size.height * p.pxPerPt);

  useEffect(() => {
    if (!near) return;
    if (shown && shown.version >= p.version && shown.displayWidth === displayWidth) return;
    const ctrl = new AbortController();
    (async () => {
      try {
        let cached = layoutCache.current;
        if (!cached || cached.version < p.version) {
          const fresh = await getLayout(p.docId, p.index, ctrl.signal);
          if (ctrl.signal.aborted) return;
          cached = { version: p.version, layout: fresh };
          layoutCache.current = cached;
        }
        const layout = cached.layout;
        const width = Math.round(layout.width * p.pxPerPt);
        const scale = imageScale(layout.width, width, window.devicePixelRatio || 1);
        const src = pageImageUrl(p.docId, p.index, scale, docRev.current);
        await preload(src, ctrl.signal);
        if (!ctrl.signal.aborted) {
          setFailed(false);
          setShown({ layout, src, version: p.version, displayWidth: width });
        }
      } catch {
        if (!ctrl.signal.aborted) setFailed(true);
      }
    })();
    return () => ctrl.abort();
    // shown нарочно не в зависимостях: его смена — результат этого же эффекта
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [near, p.version, displayWidth, p.docId, p.index, p.pxPerPt, attempt]);

  const kind = shown?.layout.kind ?? p.kind;
  const banner = kind === "scan" ? S.scan : kind === "empty" ? S.emptyPage : null;

  return (
    <div
      ref={box}
      aria-label={S.pageLabel(p.index + 1)}
      className="relative mx-auto bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06),0_2px_8px_rgba(0,0,0,0.06)] ring-1 ring-black/5"
      style={{ width: displayWidth, height: displayHeight }}
    >
      {near && shown && (
        // Картинка уже в кэше браузера (preload), поэтому появляется сразу
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={shown.src}
          alt=""
          draggable={false}
          className="absolute inset-0 h-full w-full select-none"
        />
      )}
      {shown && kind === "text" && (
        <SpanOverlay
          key={`${shown.src}|${failed}`}
          layout={shown.layout}
          displayWidth={displayWidth}
          disabled={p.disabled}
          submitDisabled={p.submitDisabled}
          onEdit={(span, text) => p.onEdit(p.index, span, text)}
          onDirty={p.onDirty}
        />
      )}
      {banner && shown && (
        <div className="pointer-events-none absolute inset-x-0 top-3 flex justify-center">
          <span className="rounded-full bg-white/95 px-3 py-1 text-sm text-gray-600 shadow-sm ring-1 ring-gray-200">
            {banner}
          </span>
        </div>
      )}
      {failed && shown && (
        <div className="absolute inset-x-0 top-3 flex justify-center">
          <span className="flex items-center gap-2 rounded-full bg-white px-3 py-1 text-sm text-gray-600 shadow-sm ring-1 ring-gray-200">
            {S.pageLoadFailed}
            <button className="text-blue-700 hover:underline" onClick={() => setAttempt((a) => a + 1)}>
              {S.retry}
            </button>
          </span>
        </div>
      )}
      {failed && !shown && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-sm text-gray-500">
          <span>{S.pageLoadFailed}</span>
          <button className="text-blue-700 hover:underline" onClick={() => setAttempt((a) => a + 1)}>
            {S.retry}
          </button>
        </div>
      )}
    </div>
  );
}
