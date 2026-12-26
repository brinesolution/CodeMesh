import { AlertTriangle, RefreshCw, Search, X } from "lucide-react";
import { useCallback, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { api } from "../../api/client";
import { useModalFocus } from "../../lib/useModalFocus";
import type { ContextMeshData, MeshView } from "./api/types";
import { LastAnswerView } from "./context/LastAnswerView";
import { MeshBoard } from "./graph/MeshBoard";
import { buildMeshBoard, type MeshRow } from "./graph/boardLayout";
import { RowInspector } from "./inspector/RowInspector";
import { StorageExplorer } from "./storage/StorageExplorer";
import { ContextTimeline } from "./timeline/ContextTimeline";
import "./mesh.css";

interface Props {
  data: ContextMeshData | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onRefresh: () => Promise<unknown>;
}

const VIEWS: ReadonlyArray<{ id: MeshView; label: string }> = [
  { id: "map", label: "Map" },
  { id: "answer", label: "Last answer" },
  { id: "timeline", label: "Timeline" },
  { id: "storage", label: "Storage" },
];

export function ContextMeshOverlay({ data, loading, error, onClose, onRefresh }: Props) {
  const [view, setView] = useState<MeshView>("map");
  const [search, setSearch] = useState("");
  const [matchesOnly, setMatchesOnly] = useState(false);
  const [showReplaced, setShowReplaced] = useState(true);
  const [allMessages, setAllMessages] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [reveal, setReveal] = useState(0);
  const [width, setWidth] = useState(1080); // until the board has been measured
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  useModalFocus(dialogRef, onClose, { initialFocusRef: closeButtonRef });

  const board = useMemo(() => data && buildMeshBoard(data, { width, search, matchesOnly, showReplaced, allMessages }), [allMessages, data, matchesOnly, search, showReplaced, width]);
  const row = selected ? board?.rows.get(selected) ?? null : null;

  const select = useCallback((next: MeshRow | null) => { setSelected(next?.id ?? null); setSaveError(null); }, []);
  const showAllMessages = useCallback(() => setAllMessages(true), []);
  const showMessage = (id: number) => {
    // The message may be folded away or filtered out.
    if (!board?.rows.has(`message-${id}`)) { setAllMessages(true); setMatchesOnly(false); }
    setView("map");
    setSelected(`message-${id}`);
    setSaveError(null);
    setReveal((count) => count + 1);
  };

  const change = async (action: () => Promise<unknown>) => {
    setSaving(true);
    setSaveError(null);
    try {
      await action();
      await onRefresh();
      return true;
    } catch (caught) {
      setSaveError(caught instanceof Error ? caught.message : "The change could not be saved.");
      return false;
    } finally {
      setSaving(false);
    }
  };
  const editable = row?.detail.editable;
  const sessionId = data?.session.id ?? "";
  const editRow = (text: string) => change(() => (editable === "goal" ? api.setGoal(sessionId, text) : api.editNote(sessionId, editable!.noteId, text)));
  const forgetRow = async () => {
    if (await change(() => (editable === "goal" ? api.setGoal(sessionId, null) : api.deleteNote(sessionId, editable!.noteId)))) setSelected(null);
  };

  const onTabKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = VIEWS[(VIEWS.findIndex(({ id }) => id === view) + step + VIEWS.length) % VIEWS.length]!;
    setView(next.id);
    document.getElementById(`mesh-tab-${next.id}`)?.focus();
  };

  return (
    <div className="mesh-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} className="mesh-overlay" role="dialog" aria-modal="true" aria-label="Context Mesh" tabIndex={-1}>
        <header className="mesh-head">
          <div><h2>Context Mesh</h2><p>{data?.session.title ?? "New chat"}</p></div>
          <button type="button" className="icon-button" onClick={() => void onRefresh()} disabled={loading} aria-label="Refresh Context Mesh" title="Refresh"><RefreshCw size={16} className={loading ? "spin" : ""} /></button>
          <button ref={closeButtonRef} type="button" className="icon-button" onClick={onClose} aria-label="Close Context Mesh"><X size={18} /></button>
        </header>
        <div className="mesh-bar">
          <div className="tabs" role="tablist" aria-label="Context Mesh views" onKeyDown={onTabKeyDown}>
            {VIEWS.map(({ id, label }) => <button key={id} id={`mesh-tab-${id}`} type="button" role="tab" aria-selected={view === id} aria-controls="mesh-panel" tabIndex={view === id ? 0 : -1} onClick={() => setView(id)}>{label}</button>)}
          </div>
          {view === "map" && data && <div className="mesh-tools">
            <label className="mesh-check"><input type="checkbox" checked={showReplaced} onChange={(event) => setShowReplaced(event.target.checked)} />Replaced notes</label>
            <label className="mesh-check"><input type="checkbox" checked={matchesOnly} disabled={!search.trim()} onChange={(event) => setMatchesOnly(event.target.checked)} />Matches only</label>
            <div className="chat-filter"><Search size={14} aria-hidden="true" /><input className="field" type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search" aria-label="Search Context Mesh" /></div>
            {search.trim() && <span className="mesh-matches" role="status">{board?.matches === 1 ? "1 match" : `${board?.matches ?? 0} matches`}</span>}
          </div>}
        </div>
        <div id="mesh-panel" className="mesh-body" role="tabpanel" aria-labelledby={`mesh-tab-${view}`}>
          {error && !data ? <div className="mesh-empty"><h3>The Context Mesh could not be loaded</h3><p role="alert">{error}</p><button type="button" className="button" onClick={() => void onRefresh()}>Try again</button></div>
            : !data ? <div className="mesh-empty"><h3>{loading ? "Loading…" : "Nothing to show yet"}</h3>{!loading && <p>Send a first message. This map then shows what the chat remembers and what each model was given.</p>}</div>
            : view === "map" ? <>
              <MeshBoard board={board!} data={data} empty={`Nothing matches “${search.trim()}”.`} selected={row ? selected : null} reveal={reveal} onWidth={setWidth} onSelect={select} onShowAllMessages={showAllMessages} />
              <RowInspector row={row} busy={saving} error={saveError} onEdit={editRow} onForget={() => void forgetRow()} onShowSource={showMessage} onClose={() => select(null)} />
            </>
            : view === "answer" ? <LastAnswerView sent={data.latest_context_package} maintenance={data.latest_maintenance} />
            : view === "timeline" ? <ContextTimeline events={data.timeline} onShowMessage={showMessage} />
            : <StorageExplorer storage={data.storage} />}
          {error && data && <div className="notice error mesh-stale" role="alert"><AlertTriangle size={15} aria-hidden="true" /><span>This may be out of date: {error}</span></div>}
        </div>
      </section>
    </div>
  );
}
