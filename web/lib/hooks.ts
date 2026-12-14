"use client";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, DEMO } from "./api";
import { supabase } from "./supabase";
import type { Me } from "./types";

export interface Loaded<T> { data: T | null; error: ApiError | null; loading: boolean; slow: boolean; reload: () => void }

/** Fetches an API path. `slow` turns true after 4 s, which on Render's free plan means a cold start. */
export function useApi<T>(path: string | null): Loaded<T> {
  const [state, set] = useState<{ data: T | null; error: ApiError | null; loading: boolean }>({ data: null, error: null, loading: !!path });
  const [slow, setSlow] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    set((s) => ({ ...s, loading: true, error: null }));
    setSlow(false);
    const t = setTimeout(() => live && setSlow(true), 4000);
    api.get<T>(path)
      .then((data) => live && set({ data, error: null, loading: false }))
      .catch((e) => live && set({ data: null, error: e instanceof ApiError ? e : new ApiError(0, String(e)), loading: false }))
      .finally(() => clearTimeout(t));
    return () => { live = false; clearTimeout(t); };
  }, [path, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { ...state, slow, reload };
}

/** The signed-in user. In demo mode everyone is a reader and nobody signs in. */
export function useMe(): { me: Me | null; ready: boolean; signedIn: boolean } {
  const [signedIn, setSignedIn] = useState<boolean | null>(DEMO ? true : null);
  useEffect(() => {
    if (DEMO) return;
    const sb = supabase();
    if (!sb) { setSignedIn(false); return; }
    sb.auth.getSession().then(({ data }) => setSignedIn(!!data.session));
    const { data } = sb.auth.onAuthStateChange((_e, session) => setSignedIn(!!session));
    return () => data.subscription.unsubscribe();
  }, []);
  const res = useApi<Me>(signedIn ? "/me" : null);
  return { me: res.data, ready: signedIn === false || (signedIn === true && !res.loading), signedIn: !!signedIn };
}
