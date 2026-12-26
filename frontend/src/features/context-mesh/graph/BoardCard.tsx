import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { Brain, ChevronsUpDown, MessagesSquare, ScrollText, Send, User } from "lucide-react";
import { createContext, useContext, useEffect } from "react";

import { EXPERTS } from "../../../lib/experts";
import { CARD_PADDING, HEAD_HEIGHT, rowHeight, SECTION_HEIGHT, type CardId, type MeshCard, type MeshRow } from "./boardLayout";

export interface BoardSelection {
  selected: string | null;
  /** Rows that belong to the selected one; null when nothing is selected. */
  connected: Set<string> | null;
  onSelect: (row: MeshRow) => void;
}

export const SelectionContext = createContext<BoardSelection>({ selected: null, connected: null, onSelect: () => undefined });

const ICONS: Record<Exclude<CardId, "answer">, typeof Brain> = { conversation: MessagesSquare, summary: ScrollText, memory: Brain, sent: Send };

export function BoardCard({ id, data }: NodeProps<MeshCard>) {
  const updateNodeInternals = useUpdateNodeInternals();
  // Links end at rows, so their ends have to be measured again when the rows change.
  useEffect(() => { updateNodeInternals(id); }, [data.sections, id, updateNodeInternals]);
  const Icon = data.id === "answer" ? EXPERTS[data.expert ?? "auto"].icon : ICONS[data.id];
  return (
    <section className={`mesh-card ${data.id}`} data-expert={data.expert} aria-label={data.title}>
      <Handle id="top" type="target" position={Position.Top} isConnectable={false} />
      <header style={{ height: HEAD_HEIGHT }}><Icon size={17} aria-hidden="true" /><h3>{data.title}</h3>{data.note && <span>{data.note}</span>}</header>
      {data.sections.length === 0 ? <p className="mesh-card-empty">{data.empty}</p> : (
        <div style={{ paddingBottom: CARD_PADDING }}>
          {data.sections.map((section, index) => (
            <div key={section.label ?? index}>
              {section.label && <h4 style={{ height: SECTION_HEIGHT }}>{section.label}</h4>}
              {section.rows.map((row) => <Row key={row.id} row={row} />)}
            </div>
          ))}
        </div>
      )}
      <Handle id="bottom" type="source" position={Position.Bottom} isConnectable={false} />
    </section>
  );
}

function Row({ row }: { row: MeshRow }) {
  const { selected, connected, onSelect } = useContext(SelectionContext);
  const Icon = row.kind === "gap" ? ChevronsUpDown : row.kind === "message" ? (row.expert ? EXPERTS[row.expert].icon : User) : null;
  const state = [row.sent && "sent", row.match && "match", connected && !connected.has(row.id) && "dimmed"].filter(Boolean).join(" ");
  return (
    <div className="mesh-row-slot" style={{ height: rowHeight(row) }}>
      <Handle id={row.id} type="target" position={Position.Left} isConnectable={false} />
      <button type="button" className={`mesh-row nodrag ${row.kind} ${state}`} data-row={row.id} data-expert={row.expert} aria-pressed={row.kind === "gap" ? undefined : selected === row.id} onClick={() => onSelect(row)}>
        {Icon && <Icon size={14} aria-hidden="true" />}
        <span className="mesh-row-text" style={{ WebkitLineClamp: row.lines }}>{row.title && <strong>{row.title}</strong>}{row.text}</span>
        {row.tag && <small>{row.tag}</small>}
      </button>
      <Handle id={row.id} type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}
