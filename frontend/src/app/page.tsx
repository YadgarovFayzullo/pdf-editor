"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  deleteDocument,
  listDocuments,
  logout,
  me,
  uploadDocument,
  type DocumentListItem,
  type Me,
} from "@/lib/api";
import { errorMessage, S } from "@/strings";

function isPdf(f: File) {
  return f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf");
}

export default function HomePage() {
  const [user, setUser] = useState<Me | null>(null);
  const [docs, setDocs] = useState<DocumentListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [pending, setPending] = useState<File | null>(null); // ждёт пароль
  const [filePassword, setFilePassword] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const toLogin = () => {
    window.location.href = "/login";
  };

  const load = useCallback(async () => {
    try {
      const [u, list] = await Promise.all([me(), listDocuments()]);
      setUser(u);
      setDocs(list);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) toLogin();
      else setError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function upload(file: File, password?: string) {
    if (!isPdf(file)) {
      setError(S.onlyPdf);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const doc = await uploadDocument(file, password);
      window.location.href = `/d/${doc.id}`;
    } catch (e) {
      if (e instanceof ApiError && e.code === "needs_password") {
        setPending(file);
        setFilePassword("");
      } else if (e instanceof ApiError && e.code === "wrong_password") {
        setPending(file);
        setError(S.errors.wrong_password);
      } else {
        setPending(null);
        setError(errorMessage(e));
      }
      setBusy(false);
    }
  }

  async function remove(d: DocumentListItem) {
    if (!window.confirm(S.deleteConfirm(d.filename))) return;
    try {
      await deleteDocument(d.id);
      setDocs((cur) => cur?.filter((x) => x.id !== d.id) ?? null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function signOut() {
    try {
      await logout();
    } finally {
      toLogin();
    }
  }

  return (
    <main
      className={`mx-auto min-h-screen max-w-3xl px-4 py-8 ${dragging ? "bg-blue-50" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const f = e.dataTransfer.files[0];
        if (f && !busy) upload(f);
      }}
    >
      <header className="mb-6 flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">{S.docsTitle}</h1>
        <div className="flex items-center gap-4 text-sm">
          {user?.role === "admin" && (
            <Link href="/admin" className="text-blue-700 hover:underline">
              {S.adminLink}
            </Link>
          )}
          <button onClick={signOut} className="text-gray-600 hover:underline">
            {S.logout}
          </button>
        </div>
      </header>

      <input
        ref={fileInput}
        type="file"
        accept="application/pdf,.pdf"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) upload(f);
        }}
      />
      <button
        onClick={() => fileInput.current?.click()}
        disabled={busy}
        className="mb-4 rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
      >
        {busy ? S.uploading : S.upload}
      </button>

      {dragging && <p className="mb-4 text-blue-700">{S.dropHere}</p>}
      {error && <p role="alert" className="mb-4 text-sm text-red-600">{error}</p>}

      {pending && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            upload(pending, filePassword);
          }}
          className="mb-4 space-y-2 rounded border border-amber-300 bg-amber-50 p-3"
        >
          <p className="text-sm">{S.passwordPrompt}</p>
          <div className="flex gap-2">
            <input
              type="password"
              autoFocus
              required
              placeholder={S.passwordLabel}
              value={filePassword}
              onChange={(e) => setFilePassword(e.target.value)}
              className="flex-1 rounded border border-gray-300 bg-white px-3 py-2"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {S.passwordRetry}
            </button>
          </div>
        </form>
      )}

      {docs === null ? (
        !error && <p className="text-gray-500">{S.loading}</p>
      ) : docs.length === 0 ? (
        <p className="rounded border-2 border-dashed border-gray-300 p-8 text-center text-gray-500">
          {S.docsEmpty}
        </p>
      ) : (
        <ul className="divide-y divide-gray-200 rounded border border-gray-200 bg-white">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-4 px-4 py-3">
              <Link href={`/d/${d.id}`} className="min-w-0 flex-1 truncate text-blue-700 hover:underline">
                {d.filename}
              </Link>
              <span className="shrink-0 text-sm text-gray-500">{S.docsPages(d.page_count)}</span>
              <button onClick={() => remove(d)} className="shrink-0 text-sm text-red-600 hover:underline">
                {S.delete}
              </button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
