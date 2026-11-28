"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export interface AsyncState<T> {
  data: T | undefined;
  error: Error | undefined;
  loading: boolean;
  /** Refetch now (and restart the polling cycle from this point). */
  reload: () => Promise<void>;
}

type Interval<T> = number | ((data: T | undefined) => number | null | undefined);

/**
 * Fetch data on mount / when `key` changes. If `interval` (ms) is set — or returns a number when
 * given the latest data — the fetch repeats on that cadence; return 0/null to pause polling until
 * the next `reload()`.
 */
export function useApi<T>(fetcher: () => Promise<T>, key: unknown[], interval?: Interval<T>): AsyncState<T> {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<Error | undefined>(undefined);
  const [settled, setSettled] = useState(false);
  const fetcherRef = useRef(fetcher);
  const intervalRef = useRef(interval);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const genRef = useRef(0);

  useEffect(() => {
    fetcherRef.current = fetcher;
    intervalRef.current = interval;
  });

  const run = useCallback((gen: number) => {
    const step = async () => {
      let latest: T | undefined;
      let ok = false;
      try {
        latest = await fetcherRef.current();
        ok = true;
      } catch (e) {
        if (gen === genRef.current) setError(e instanceof Error ? e : new Error(String(e)));
      }
      if (gen !== genRef.current) return; // superseded by a newer cycle (key change / reload)
      if (ok) {
        setData(latest);
        setError(undefined);
      }
      setSettled(true);
      const iv = intervalRef.current;
      const ms = typeof iv === "function" ? iv(latest) : iv;
      if (ok && ms && ms > 0) timerRef.current = setTimeout(step, ms);
      else if (!ok && iv) timerRef.current = setTimeout(step, 5000); // back off on errors
    };
    return step();
  }, []);

  const stop = useCallback(() => {
    genRef.current++;
    clearTimeout(timerRef.current);
  }, []);

  const reload = useCallback(() => {
    clearTimeout(timerRef.current);
    const gen = ++genRef.current;
    return run(gen);
  }, [run]);

  const keyStr = JSON.stringify(key);

  useEffect(() => {
    reload();
    return stop;
  }, [keyStr, reload, stop]);

  return { data, error, loading: !settled, reload };
}

/** Load an API image (with workspace header) as an object URL. */
export function useBlobUrl(url: string | null): { src: string | null; error: Error | null } {
  const [state, setState] = useState<{ url: string | null; src: string | null; error: Error | null }>({
    url: null,
    src: null,
    error: null,
  });

  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    api
      .blob(url)
      .then((b) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(b);
        setState({ url, src: objectUrl, error: null });
      })
      .catch((e) => {
        if (!cancelled) setState({ url, src: null, error: e instanceof Error ? e : new Error(String(e)) });
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);

  if (!url || state.url !== url) return { src: null, error: null };
  return { src: state.src, error: state.error };
}
