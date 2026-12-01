"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/**
 * Minimal data-fetching hook: data / error / loading / reload, with optional polling.
 * `loading` is derived: true until a response for the current `deps` has arrived.
 */
export function useQuery<T>(fn: () => Promise<T>, deps: unknown[] = [], opts: { pollMs?: number; enabled?: boolean } = {}) {
  const enabled = opts.enabled ?? true;
  const key = JSON.stringify(deps);
  const [state, setState] = useState<{ key: string | null; data?: T; error: string | null }>({ key: null, error: null });
  const fnRef = useRef(fn);
  useLayoutEffect(() => {
    fnRef.current = fn;
  });

  const load = useCallback(async (forKey: string) => {
    try {
      const data = await fnRef.current();
      setState({ key: forKey, data, error: null });
    } catch (e) {
      setState((prev) => ({ ...prev, key: forKey, error: e instanceof Error ? e.message : String(e) }));
    }
  }, []);

  useEffect(() => {
    if (enabled) load(key);
  }, [key, enabled, load]);

  useEffect(() => {
    if (!opts.pollMs || !enabled) return;
    const id = setInterval(() => load(key), opts.pollMs);
    return () => clearInterval(id);
  }, [opts.pollMs, enabled, load, key]);

  const reload = useCallback(() => load(key), [load, key]);
  return { data: state.data, error: state.error, loading: enabled && state.key !== key, reload };
}
