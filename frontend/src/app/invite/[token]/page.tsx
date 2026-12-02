"use client";

import { use, useEffect, useState } from "react";
import { acceptInvite, ApiError, checkInvite } from "@/lib/api";
import { errorMessage, S } from "@/strings";

export default function InvitePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [valid, setValid] = useState<boolean | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [rateLimited, setRateLimited] = useState(false);

  useEffect(() => {
    checkInvite(token).then(setValid, (err) => {
      setRateLimited(err instanceof ApiError && err.status === 429);
      setValid(false);
    });
  }, [token]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await acceptInvite(token, email, password);
      window.location.href = "/";
    } catch (err) {
      if (err instanceof ApiError && err.status === 410) setValid(false);
      else if (err instanceof ApiError && err.status === 409) setError(S.inviteEmailTaken);
      else if (err instanceof ApiError && err.status === 422) setError(S.inviteBadInput);
      else setError(errorMessage(err));
      setBusy(false);
    }
  }

  if (valid === null) return <main className="mx-auto mt-24 max-w-sm px-4">{S.loading}</main>;
  if (!valid) {
    return <main className="mx-auto mt-24 max-w-sm px-4 text-red-600">
        {rateLimited ? S.errors.rate_limited : S.inviteInvalid}
      </main>;
  }
  return (
    <main className="mx-auto mt-24 w-full max-w-sm px-4">
      <h1 className="mb-6 text-2xl font-medium">{S.inviteTitle}</h1>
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
          minLength={8}
          autoComplete="new-password"
          placeholder={S.passwordNew}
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
          {S.inviteButton}
        </button>
      </form>
    </main>
  );
}
