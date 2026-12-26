import { useCallback, useEffect, useRef, useState } from "react";

import { getContextMesh } from "../api/contextMeshApi";
import type { ContextMeshData } from "../api/types";

export function useContextMesh(sessionId: string | null, open: boolean, refreshKey = 0) {
  const [data, setData] = useState<ContextMeshData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  // Monotonic ownership token: only the newest request (or a clear/close) may write state.
  const requestIdRef = useRef(0);

  const invalidate = useCallback(() => {
    requestIdRef.current += 1;
    requestRef.current?.abort();
    requestRef.current = null;
  }, []);

  const refresh = useCallback(async () => {
    invalidate();
    if (!sessionId) {
      setData(null);
      setError(null);
      setLoading(false);
      return null;
    }
    const requestId = requestIdRef.current;
    const controller = new AbortController();
    requestRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const next = await getContextMesh(sessionId, controller.signal);
      if (requestIdRef.current !== requestId) return null;
      setData(next);
      return next;
    } catch (caught) {
      if (requestIdRef.current !== requestId || (caught as Error).name === "AbortError") return null;
      setError(caught instanceof Error ? caught.message : "Context Mesh could not be loaded.");
      return null;
    } finally {
      if (requestIdRef.current === requestId) {
        requestRef.current = null;
        setLoading(false);
      }
    }
  }, [sessionId, invalidate]);

  useEffect(() => {
    if (!open) return;
    void refresh();
    return invalidate;
  }, [open, refresh, refreshKey, invalidate]);

  return { data, loading, error, refresh };
}
