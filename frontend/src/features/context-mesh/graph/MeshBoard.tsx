import { Background, Controls, ReactFlow, ReactFlowProvider, useReactFlow, type CoordinateExtent } from "@xyflow/react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import "@xyflow/react/dist/style.css";

import { useDocumentTheme } from "../../../theme";
import type { ContextMeshData } from "../api/types";
import { BoardCard, SelectionContext } from "./BoardCard";
import { connectedRows, rowPosition, type Board, type MeshRow } from "./boardLayout";

interface Props {
  board: Board;
  data: ContextMeshData;
  /** What to say when the board has no cards. */
  empty: string;
  selected: string | null;
  /** Changes when the selected row should also be brought into view, as after "Show source". */
  reveal: number;
  /** The board lays its columns out for this width. */
  onWidth: (width: number) => void;
  onSelect: (row: MeshRow | null) => void;
  onShowAllMessages: () => void;
}

const nodeTypes = { card: BoardCard };

export function MeshBoard(props: Props) {
  return <ReactFlowProvider><Canvas {...props} /></ReactFlowProvider>;
}

function Canvas({ board, data, empty, selected, reveal, onWidth, onSelect, onShowAllMessages }: Props) {
  const frameRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 600 });
  const theme = useDocumentTheme();
  const { setViewport, getViewport } = useReactFlow();

  useLayoutEffect(() => {
    const frame = frameRef.current;
    if (!frame) return;
    const measure = () => { if (frame.clientWidth === 0) return; setSize({ width: frame.clientWidth, height: frame.clientHeight }); onWidth(frame.clientWidth); };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(frame);
    return () => observer.disconnect();
  }, [onWidth]);

  const connected = useMemo(() => (selected && board.rows.has(selected) ? connectedRows(board, data, selected) : null), [board, data, selected]);
  const edges = useMemo(() => board.links.flatMap((link) => {
    const active = connected !== null && (link.data?.from === selected || link.data?.to === selected);
    if (link.data?.quiet && !active) return [];
    return [{ ...link, className: active ? "active" : connected ? "dimmed" : "" }];
  }), [board.links, connected, selected]);

  // Moves only when the row is out of sight, so a click never shifts the board.
  useEffect(() => {
    const target = selected && reveal > 0 ? rowPosition(board, selected) : null;
    if (!target) return;
    const { x, y, zoom } = getViewport();
    const onScreen = target.y * zoom + y;
    if (onScreen < 40 || onScreen > size.height - 40) void setViewport({ x, y: size.height / 2 - target.y * zoom, zoom }, { duration: 200 });
    frameRef.current?.querySelector<HTMLElement>(`[data-row="${CSS.escape(selected!)}"]`)?.focus({ preventScroll: true });
    // Only a new request moves the board, not every change of the data behind it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reveal]);

  const selection = useMemo(() => ({
    selected, connected,
    onSelect: (row: MeshRow) => { if (row.kind === "gap") onShowAllMessages(); else onSelect(row.id === selected ? null : row); },
  }), [connected, onSelect, onShowAllMessages, selected]);
  // Limits that are narrower than the canvas would push the board to its middle.
  const extent: CoordinateExtent | undefined = size.width > 0 ? [[0, 0], [size.width, Math.max(board.height, size.height)]] : undefined;

  return (
    <div ref={frameRef} className="mesh-board" aria-label="Map of this chat's context">
      <SelectionContext.Provider value={selection}>
        <ReactFlow
          nodes={board.cards} edges={edges} nodeTypes={nodeTypes} colorMode={theme}
          defaultViewport={{ x: 0, y: 0, zoom: 1 }} minZoom={0.5} maxZoom={1.5} translateExtent={extent}
          panOnScroll zoomOnDoubleClick={false} nodesDraggable={false} nodesConnectable={false} nodesFocusable={false} edgesFocusable={false} elementsSelectable={false}
          onPaneClick={() => onSelect(null)}
        >
          <Background gap={22} size={1.4} />
          <Controls showInteractive={false} position="bottom-right" />
        </ReactFlow>
      </SelectionContext.Provider>
      {board.cards.length === 0 && <p className="mesh-board-empty">{empty}</p>}
    </div>
  );
}
