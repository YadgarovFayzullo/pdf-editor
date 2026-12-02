import Link from "next/link";
import { S } from "@/strings";

export const ZOOMS = [1, 1.5, 2] as const;
export type Zoom = (typeof ZOOMS)[number];

type Props = {
  filename: string;
  canUndo: boolean;
  canRedo: boolean;
  zoom: Zoom;
  downloadHref: string;
  /** Идёт правка или отмена/повтор: история и скачивание недоступны. */
  locked: boolean;
  /** Подсказка, почему недоступны (если есть). */
  lockHint?: string;
  onUndo: () => void;
  onRedo: () => void;
  onZoom: (z: Zoom) => void;
};

const btn =
  "inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-sm text-gray-700 hover:bg-gray-100 " +
  "disabled:cursor-default disabled:text-gray-300 disabled:hover:bg-transparent " +
  "focus-visible:outline-2 focus-visible:outline-blue-500";

function Arrow({ flip }: { flip?: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden className={flip ? "-scale-x-100" : undefined}>
      <path d="M6 4 2.5 7.5 6 11M3 7.5h6.5a3.5 3.5 0 0 1 0 7H8" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Toolbar(p: Props) {
  return (
    <header className="sticky top-0 z-20 border-b border-gray-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex h-12 max-w-screen-2xl items-center gap-3 px-4">
        <Link href="/" className="shrink-0 text-sm text-gray-500 hover:text-gray-900" title={S.back}>
          ← <span className="hidden sm:inline">{S.back}</span>
        </Link>
        <span className="h-5 w-px shrink-0 bg-gray-200" />
        <h1 className="min-w-0 flex-1 truncate text-sm font-medium text-gray-900" title={p.filename}>
          {p.filename}
        </h1>
        <div className="flex shrink-0 items-center gap-1">
          <button className={btn} onClick={p.onUndo} disabled={p.locked || !p.canUndo} title={(p.locked && p.lockHint) || S.undoHint}>
            <Arrow />
            <span className="hidden md:inline">{S.undo}</span>
          </button>
          <button className={btn} onClick={p.onRedo} disabled={p.locked || !p.canRedo} title={(p.locked && p.lockHint) || S.redoHint}>
            <Arrow flip />
            <span className="hidden md:inline">{S.redo}</span>
          </button>
        </div>
        <div role="group" aria-label={S.zoom} className="flex shrink-0 rounded-md bg-gray-100 p-0.5">
          {ZOOMS.map((z) => (
            <button
              key={z}
              onClick={() => p.onZoom(z)}
              // Смена масштаба пересоздаёт оверлей страницы — открытое поле с текстом пропало бы
              disabled={p.locked}
              title={p.locked ? p.lockHint : undefined}
              aria-pressed={p.zoom === z}
              className={`h-7 rounded px-2 text-xs tabular-nums disabled:cursor-default ${
                p.zoom === z
                  ? "bg-white text-gray-900 shadow-sm disabled:text-gray-400"
                  : "text-gray-500 hover:text-gray-900 disabled:text-gray-300 disabled:hover:text-gray-300"
              }`}
            >
              {z * 100}%
            </button>
          ))}
        </div>
        {p.locked ? (
          // Скачивание без ещё не применённой правки молча отдало бы старый файл
          <a
            role="link"
            aria-disabled="true"
            title={p.lockHint}
            className="inline-flex h-8 shrink-0 cursor-default items-center rounded-md bg-gray-200 px-3 text-sm font-medium text-gray-400"
          >
            {S.download}
          </a>
        ) : (
          <a
            href={p.downloadHref}
            download
            className="inline-flex h-8 shrink-0 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700"
          >
            {S.download}
          </a>
        )}
      </div>
    </header>
  );
}
