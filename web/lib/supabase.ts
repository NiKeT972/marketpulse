"use client";
// Supabase Auth in the browser. Only the publishable key is used here; it is safe in the client.
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { authBaseUrl } from "./authurl";

let client: SupabaseClient | null = null;

export function supabase(): SupabaseClient | null {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return null;
  // Implicit flow: the magic link works even when opened in a different browser than the one
  // that asked for it (common on phones, where the mail app opens its own browser).
  // Requests go through this site's /sb rewrite (see lib/authurl.ts), so they work on networks
  // that cannot resolve supabase.co.
  const origin = typeof window === "undefined" ? null : window.location.origin;
  const base = authBaseUrl(origin, url, process.env.NEXT_PUBLIC_SUPABASE_PROXY);
  client ??= createClient(base, key, { auth: { flowType: "implicit", persistSession: true, detectSessionInUrl: true } });
  return client;
}

export async function accessToken(): Promise<string | null> {
  const sb = supabase();
  if (!sb) return null;
  const { data } = await sb.auth.getSession();
  return data.session?.access_token ?? null;
}
