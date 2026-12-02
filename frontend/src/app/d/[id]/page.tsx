"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  applyEdit,
  downloadUrl,
  getDocument,
  getLayout,
  redo,
  undo,
  type DocumentInfo,
  type HistoryState,
  type PageLayout,
  type SpanInfo,
} from "@/lib/api";
import { PageView } from "@/components/editor/PageView";
import { Toolbar, type Zoom } from "@/components/editor/Toolbar";
import { errorMessage, S } from "@/strings";

// 100 % — натуральный размер: 1 пункт PDF = 4/3 CSS-пикселя (96 / 72).
const PX_PER_PT = 4 / 3;

type Loaded = { doc: DocumentInfo; first: PageLayout };

export default function EditorPage() {
  const { id } = useParams<{ id: string }>();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [docRev, setDocRev] = useState(0);
  // Последняя известная ревизия для запросов (колбэки не пересоздаются на каждую правку).
  const docRevRef = useRef(0);
  useEffect(() => {
    docRevRef.current = docRev;
  }, [docRev]);
  // Отмена/повтор не говорят, какая страница изменилась, — перезагружаются все видимые.
  const [globalVersion, setGlobalVersion] = useState(0);
  const [pageVersions, setPageVersions] = useState<Record<number, number>>({});
  const [history, setHistory] = useState({ canUndo: false, canRedo: false });
  const [zoom, setZoom] = useState<Zoom>(1);
  const [conflict, setConflict] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  // Одна правка или одна отмена/повтор за раз: пока поле правки изменено (или ждёт
  // ответа) — история и скачивание недоступны; пока идёт отмена/повтор — недоступны правки.
  const [editDirty, setEditDirty] = useState(false);
  const [historyBusy, setHistoryBusy] = useState(false);
  const historyBusyRef = useRef(false);
  const locked = editDirty || historyBusy;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const doc = await getDocument(id);
        const first = await getLayout(id, 0);
        if (cancelled) return;
        setLoaded({ doc, first });
        setDocRev(doc.revision);
        setGlobalVersion(doc.revision);
        setHistory({ canUndo: !!doc.can_undo, canRedo: !!doc.can_redo });
      } catch (e) {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 401) window.location.href = "/login";
        else setFatal(e instanceof ApiError && e.status === 404 ? S.docNotFound : errorMessage(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(t);
  }, [toast]);

  const onEdit = useCallback(
    async (page: number, span: SpanInfo, text: string): Promise<string | null> => {
      try {
        const res = await applyEdit(id, page, span, text, docRevRef.current);
        setDocRev(res.revision);
        setPageVersions((v) => ({ ...v, [page]: res.revision }));
        setHistory({ canUndo: true, canRedo: false });
        if (res.font_replaced) setToast(S.fontReplaced);
        return null;
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) setConflict(true);
        return errorMessage(e);
      }
    },
    [id],
  );

  const step = useCallback(
    async (kind: "undo" | "redo") => {
      if (historyBusyRef.current || conflict) return;
      historyBusyRef.current = true;
      setHistoryBusy(true);
      try {
        const res: HistoryState = await (kind === "undo" ? undo(id, docRevRef.current) : redo(id, docRevRef.current));
        setDocRev(res.revision);
        setGlobalVersion(res.revision);
        setHistory({ canUndo: res.can_undo, canRedo: res.can_redo });
      } catch (e) {
        if (e instanceof ApiError && e.code === "conflict") setConflict(true);
        else setToast(errorMessage(e));
      } finally {
        historyBusyRef.current = false;
        setHistoryBusy(false);
      }
    },
    [id, conflict],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      // e.code, а не e.key: при русской раскладке key — «я»
      if (!(e.ctrlKey || e.metaKey) || e.code !== "KeyZ" || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      e.preventDefault();
      if (locked) return;
      if (e.shiftKey) {
        if (history.canRedo) step("redo");
      } else if (history.canUndo) step("undo");
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [history, step, locked]);

  if (fatal) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-8">
        <Link href="/" className="text-sm text-blue-700 hover:underline">
          ← {S.back}
        </Link>
        <p className="mt-4 text-gray-700">{fatal}</p>
      </main>
    );
  }
  if (!loaded) {
    return <p className="px-4 py-8 text-center text-sm text-gray-500">{S.loading}</p>;
  }

  const { doc, first } = loaded;
  const pxPerPt = PX_PER_PT * zoom;

  return (
    <div className="min-h-screen bg-gray-100">
      <Toolbar
        filename={doc.filename}
        canUndo={history.canUndo && !conflict}
        canRedo={history.canRedo && !conflict}
        zoom={zoom}
        downloadHref={downloadUrl(id)}
        locked={locked}
        lockHint={editDirty ? S.finishEditFirst : undefined}
        onUndo={() => step("undo")}
        onRedo={() => step("redo")}
        onZoom={setZoom}
      />
      {conflict && (
        <div role="alert" className="sticky top-12 z-20 border-b border-amber-200 bg-amber-50">
          <div className="mx-auto flex max-w-screen-2xl items-center justify-center gap-3 px-4 py-2 text-sm text-amber-900">
            {S.errors.conflict}
            <button
              onClick={() => window.location.reload()}
              className="rounded-md bg-white px-2.5 py-1 text-amber-900 ring-1 ring-amber-300 hover:bg-amber-100"
            >
              {S.reload}
            </button>
          </div>
        </div>
      )}
      <main className="overflow-x-auto px-4 py-6">
        <div className="flex w-max min-w-full flex-col gap-4">
          {doc.page_kinds.map((kind, i) => (
            <PageView
              key={i}
              docId={id}
              index={i}
              kind={kind}
              docRev={docRev}
              version={Math.max(globalVersion, pageVersions[i] ?? 0)}
              pxPerPt={pxPerPt}
              fallback={first}
              initial={i === 0 ? first : undefined}
              disabled={conflict || locked}
              submitDisabled={conflict || historyBusy}
              onEdit={onEdit}
              onDirty={setEditDirty}
            />
          ))}
        </div>
      </main>
      {toast && (
        <div
          role="status"
          className="fixed bottom-6 left-1/2 z-30 -translate-x-1/2 rounded-lg bg-gray-900 px-4 py-2 text-sm text-white shadow-lg"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
