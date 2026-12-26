import { X } from "lucide-react";
import { useState } from "react";

import type { MeshStorage } from "../api/types";

const show = (value: unknown): string => (value == null ? "" : typeof value === "string" ? value : JSON.stringify(value));

/** The rows this chat has in the local database. Read only. */
export function StorageExplorer({ storage }: { storage: MeshStorage }) {
  const [tableName, setTableName] = useState("messages");
  const [rowId, setRowId] = useState<string | null>(null);
  const table = storage.tables.find((item) => item.name === tableName) ?? storage.tables[0];
  if (!table) return <div className="mesh-empty"><h3>Nothing is stored yet</h3></div>;
  const row = table.rows.find((item) => item.id === rowId);
  // Every row belongs to this chat, so its id would only repeat.
  const columns = Object.keys(table.rows[0]?.values ?? {}).filter((column) => column !== "session_id");
  return (
    <div className="mesh-storage">
      <div className="mesh-storage-main">
        <div className="mesh-storage-tables" role="group" aria-label={`Tables in ${storage.database_name}`}>
          {storage.tables.map((item) => <button key={item.name} type="button" className="button" aria-pressed={item === table} onClick={() => { setTableName(item.name); setRowId(null); }}>{item.name}<small>{item.row_count}</small></button>)}
        </div>
        <p className="panel-note">This chat's rows in {storage.database_name}, read only.{table.truncated ? ` Showing ${table.rows.length} of ${table.row_count}.` : ""}</p>
        {table.rows.length === 0 ? <p className="mesh-none">This chat has no rows here.</p> : (
          <div className="table-scroll">
            <table>
              <thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
              <tbody>{table.rows.map((item) => (
                <tr key={item.id} className={item === row ? "selected" : ""} onClick={() => setRowId(item.id)}>
                  {columns.map((column, index) => <td key={column}>{index === 0 ? <button type="button" onClick={() => setRowId(item.id)} aria-label={`Open row ${item.id}`}>{show(item.values[column])}</button> : show(item.values[column])}</td>)}
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </div>
      {row && <aside className="mesh-inspector open" aria-label="Row details">
        <div className="mesh-inspector-head"><h3>{table.name} #{row.id.slice(0, 8)}</h3><button type="button" className="icon-button small" onClick={() => setRowId(null)} aria-label="Close row"><X size={15} /></button></div>
        <dl className="mesh-record">{Object.entries(row.values).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{show(value) || "empty"}</dd></div>)}</dl>
      </aside>}
    </div>
  );
}
