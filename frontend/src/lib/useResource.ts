import { useCallback, useEffect, useRef, useState } from "react";

export interface Resource<T> {
  data: T | null;
  error: string | null;
  /** A load or a change is running. */
  busy: boolean;
  refresh: () => Promise<boolean>;
  /** Run a change whose answer is the new data. Resolves to whether it worked; a failure keeps the old data. */
  run: (action: () => Promise<T>) => Promise<boolean>;
}

/** Something the backend owns: loaded while `active`, changed by requests that answer with the new state. */
export function useResource<T>(load: () => Promise<T>, active = true): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const loadRef = useRef(load);
  loadRef.current = load;
  // Only the newest request may write; an older one that answers late is ignored.
  const sequence = useRef(0);

  const run = useCallback(async (action: () => Promise<T>) => {
    const id = ++sequence.current;
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      if (id === sequence.current) setData(next);
      return true;
    } catch (caught) {
      if (id === sequence.current) setError(caught instanceof TypeError || !(caught instanceof Error) ? "The CodeMesh backend did not answer." : caught.message);
      return false;
    } finally {
      if (id === sequence.current) setBusy(false);
    }
  }, []);

  const refresh = useCallback(() => run(() => loadRef.current()), [run]);

  useEffect(() => {
    if (!active) return;
    void refresh();
    return () => { sequence.current += 1; setBusy(false); };
  }, [active, refresh]);

  return { data, error, busy, refresh, run };
}
