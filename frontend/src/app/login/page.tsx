"use client";

import { useState } from "react";
import { login } from "@/lib/api";
import { ApiError } from "@/lib/api";
import { errorMessage, S } from "@/strings";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      window.location.href = "/";
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? S.loginFailed : errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto mt-24 w-full max-w-sm px-4">
      <h1 className="mb-6 text-2xl font-semibold">{S.loginTitle}</h1>
      <form onSubmit={submit} className="space-y-4">
        <input
          type="email"
          required
          autoComplete="username"
          placeholder={S.email}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="w-full rounded border border-gray-300 bg-white px-3 py-2"
        />
        <input
          type="password"
          required
          autoComplete="current-password"
          placeholder={S.password}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full rounded border border-gray-300 bg-white px-3 py-2"
        />
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded bg-blue-600 px-3 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {S.loginButton}
        </button>
      </form>
    </main>
  );
}
