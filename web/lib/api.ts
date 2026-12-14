"use client";
// The one place the dashboard talks to the backend. In demo mode it reads static JSON instead.
import { DEMO_ME, demoFile, filterAlerts } from "./demo";
import { accessToken } from "./supabase";

export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
const BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function demoGet<T>(path: string): Promise<T> {
  const file = demoFile(path);
  if (file === DEMO_ME) return { email: "demo", role: "reader" } as T;
  if (!file) throw new ApiError(404, "Not in the demo");
  const res = await fetch(file);
  if (!res.ok) throw new ApiError(res.status, "Not in the demo");
  const data = (await res.json()) as T;
  return (path.startsWith("/alerts") ? filterAlerts(data as never, path) : data) as T;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (DEMO) {
    if (method !== "GET") throw new ApiError(403, "The demo is read-only");
    return demoGet<T>(path);
  }
  if (!BASE) throw new ApiError(0, "NEXT_PUBLIC_API_BASE_URL is not set");
  const token = await accessToken();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Could not reach the API");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      if (typeof j?.detail === "string") detail = j.detail;
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => call<T>("GET", path),
  post: <T>(path: string, body: unknown) => call<T>("POST", path, body),
  put: <T>(path: string, body: unknown) => call<T>("PUT", path, body),
};
