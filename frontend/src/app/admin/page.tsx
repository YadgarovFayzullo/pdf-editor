"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, createInvite, me } from "@/lib/api";
import { errorMessage, S } from "@/strings";

export default function AdminPage() {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [role, setRole] = useState<"user" | "admin">("user");
  const [url, setUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    me().then(
      (u) => setAllowed(u.role === "admin"),
      (e) => {
        if (e instanceof ApiError && e.status === 401) window.location.href = "/login";
        else {
          setError(errorMessage(e));
          setAllowed(false);
        }
      },
    );
  }, []);

  async function create() {
    setError(null);
    setCopied(false);
    try {
      setUrl((await createInvite(role)).url);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function copy() {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      // нет доступа к буферу — ссылку можно выделить и скопировать вручную
    }
  }

  if (allowed === null) return <main className="mx-auto max-w-3xl px-4 py-8">{S.loading}</main>;
  if (!allowed) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-8">
        <p className="text-red-600">{error ?? S.adminForbidden}</p>
        <Link href="/" className="text-blue-700 hover:underline">{S.back}</Link>
      </main>
    );
  }
  return (
    <main className="mx-auto max-w-3xl px-4 py-8">
      <Link href="/" className="text-sm text-blue-700 hover:underline">{S.back}</Link>
      <h1 className="mb-6 mt-2 text-2xl font-semibold">{S.adminTitle}</h1>
      <div className="mb-4 flex items-center gap-3">
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as "user" | "admin")}
          className="rounded border border-gray-300 bg-white px-3 py-2"
        >
          <option value="user">{S.adminRoleUser}</option>
          <option value="admin">{S.adminRoleAdmin}</option>
        </select>
        <button onClick={create} className="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700">
          {S.adminCreate}
        </button>
      </div>
      {error && <p role="alert" className="mb-4 text-sm text-red-600">{error}</p>}
      {url && (
        <div className="space-y-2">
          <label className="block text-sm text-gray-600">{S.adminLinkLabel}</label>
          <div className="flex gap-2">
            <input
              readOnly
              value={url}
              onFocus={(e) => e.currentTarget.select()}
              className="flex-1 rounded border border-gray-300 bg-white px-3 py-2"
            />
            <button onClick={copy} className="rounded border border-gray-300 bg-white px-4 py-2 hover:bg-gray-100">
              {copied ? S.adminCopied : S.adminCopy}
            </button>
          </div>
        </div>
      )}
    </main>
  );
}
