"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { DEMO } from "@/lib/api";
import { supabase } from "@/lib/supabase";

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [usePassword, setUsePassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const sb = supabase();

  useEffect(() => {
    if (!sb) return;
    // Arriving from a magic link: the client reads the session from the URL, then we go home.
    const { data } = sb.auth.onAuthStateChange((_e, session) => { if (session) router.replace("/"); });
    sb.auth.getSession().then(({ data: d }) => { if (d.session) router.replace("/"); });
    return () => data.subscription.unsubscribe();
  }, [sb, router]);

  if (DEMO) return <div className="card text-sm">The demo needs no sign-in.</div>;
  if (!sb) return <div className="card text-sm">Sign-in is not configured (Supabase URL and key are missing).</div>;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    if (usePassword) {
      const { error } = await sb.auth.signInWithPassword({ email, password });
      if (error) setMsg("Sign-in failed. Check the email and password.");
    } else {
      const { error } = await sb.auth.signInWithOtp({
        email, options: { emailRedirectTo: `${location.origin}/login`, shouldCreateUser: false },
      });
      // Same message whether or not the address has an account, so the form does not reveal who does.
      setMsg(error && error.status !== 400 && error.status !== 422 ? "Could not send the link. Try again in a minute." : "If this address has access, a sign-in link is on its way. Open it on this device.");
    }
    setBusy(false);
  };

  return (
    <div className="mx-auto max-w-sm space-y-4">
      <h1>Sign in</h1>
      <form onSubmit={submit} className="card space-y-3">
        <label className="block text-sm">
          <span className="text-mute">Email</span>
          <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded-lg border border-rule bg-surface px-3 py-2.5 focus:border-pine focus:outline-none" />
        </label>
        {usePassword && (
          <label className="block text-sm">
            <span className="text-mute">Password</span>
            <input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-rule bg-surface px-3 py-2.5 focus:border-pine focus:outline-none" />
          </label>
        )}
        <button className="btn-primary w-full" disabled={busy}>{busy ? "…" : usePassword ? "Sign in" : "Email me a sign-in link"}</button>
        <button type="button" className="w-full text-center text-xs text-mute underline" onClick={() => setUsePassword((v) => !v)}>
          {usePassword ? "Use an emailed link instead" : "Use a password instead"}
        </button>
        {msg && <p className="text-sm text-ink-2">{msg}</p>}
      </form>
      <p className="muted">Access is by invitation. Readers can view; only the owner approves alerts and edits the watchlist.</p>
    </div>
  );
}
