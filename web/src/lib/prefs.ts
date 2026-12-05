"use client";

import { useEffect, useRef, useState } from "react";

type Setter = (patch: Record<string, string | number | null>) => void;

/**
 * Remembers a page's filters in this browser. Opening the page with no filters
 * in the URL brings back the last ones you used; a shared link (with filters)
 * always wins. Returns false until any restore has been applied, so the page
 * can hold its first search instead of running one with the defaults.
 */
export function useRememberedFilters(page: string, params: URLSearchParams, set: Setter, keys: string[]): boolean {
  const storageKey = `findaroom:filters:${page}`;
  const [ready, setReady] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    let saved: Record<string, string> | null = null;
    try {
      saved = JSON.parse(localStorage.getItem(storageKey) ?? "null");
    } catch {}
    const restore = saved && !keys.some((k) => params.has(k)) ? Object.entries(saved).filter(([k]) => keys.includes(k)) : [];
    if (restore.length) set(Object.fromEntries(restore));
    setReady(true);
    // Runs once on mount by design.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const snapshot = keys
    .filter((k) => params.has(k))
    .map((k) => [k, params.get(k)!] as const);
  const serial = JSON.stringify(snapshot);
  useEffect(() => {
    if (!ready) return;
    try {
      localStorage.setItem(storageKey, JSON.stringify(Object.fromEntries(JSON.parse(serial))));
    } catch {}
  }, [ready, serial, storageKey]);

  return ready;
}
