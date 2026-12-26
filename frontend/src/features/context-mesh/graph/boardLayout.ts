import type { Edge, Node } from "@xyflow/react";

import type { Mode } from "../../../api/types";
import { asMode } from "../../../lib/experts";
import { expertDisplayLabel, formatDate, modelDisplayLabel } from "../../../lib/format";
import { NOTE_KINDS, noteCount, noteSource } from "../../../lib/memory";
import { wasPickedByUser } from "../../../lib/routing";
import type { ContextMeshData, MeshMemoryHistory, MeshMemoryItem, MeshMessage } from "../api/types";

/** Everything the inspector says about a row. */
export interface RowDetail {
  label: string;
  text: string;
  facts: Array<[label: string, value: string]>;
  sourceMessageId?: number | null;
  /** Set on rows the user may correct: a stored note, or the goal. */
  editable?: { noteId: string } | "goal";
}

export interface MeshRow {
  id: string;
  kind: "message" | "gap" | "note" | "replaced" | "goal" | "topics" | "summary" | "sent" | "answer";
  /** A short bold line above the text. */
  title?: string;
  text: string;
  /** Shown at the end of the row, such as "#13". */
  tag?: string;
  expert?: Mode;
  /** How many lines of text the row has room for. */
  lines: number;
  /** Went along with the latest question. */
  sent?: boolean;
  match?: boolean;
  detail: RowDetail;
}

export interface MeshSection { label?: string; rows: MeshRow[]; }

export type CardId = "conversation" | "summary" | "memory" | "sent" | "answer";

export interface MeshCardData extends Record<string, unknown> {
  id: CardId;
  title: string;
  note?: string;
  expert?: Mode;
  sections: MeshSection[];
  /** Shown instead of rows. */
  empty: string;
}

export type MeshCard = Node<MeshCardData, "card">;

/** `quiet` links only show while one of their ends is selected: drawn all the time they would hide the rest. */
export type MeshLink = Edge<{ from: string; to: string; quiet: boolean }>;

export interface BoardOptions {
  /** Width of the visible area; the columns share it, so the text keeps its normal size. */
  width: number;
  search: string;
  matchesOnly: boolean;
  showReplaced: boolean;
  allMessages: boolean;
}

export interface Board {
  cards: MeshCard[];
  links: MeshLink[];
  rows: Map<string, MeshRow>;
  height: number;
  /** One column below the other, as on a phone. */
  stacked: boolean;
  matches: number;
}

// The stylesheet uses the same measures, so a card is exactly as high as the layout believes.
export const HEAD_HEIGHT = 56;
export const SECTION_HEIGHT = 28;
export const CARD_PADDING = 8;
const EMPTY_HEIGHT = 78;
const LINE_HEIGHT = 18;
const ROW_PADDING = 10;
const MARGIN = 24;
const COLUMN_GAP = 76;
const CARD_GAP = 28;
const STACK_BELOW = 760;
const LATEST_MESSAGES = 8;

export function rowHeight(row: Pick<MeshRow, "lines">): number {
  return ROW_PADDING + row.lines * LINE_HEIGHT;
}

export function cardHeight(card: MeshCardData): number {
  if (card.sections.length === 0) return HEAD_HEIGHT + EMPTY_HEIGHT;
  return HEAD_HEIGHT + CARD_PADDING + card.sections.reduce((height, section) => height + (section.label ? SECTION_HEIGHT : 0) + section.rows.reduce((sum, row) => sum + rowHeight(row), 0), 0);
}

/** Where a row sits on the board, for scrolling to it. */
export function rowPosition(board: Board, rowId: string): { x: number; y: number } | null {
  for (const card of board.cards) {
    let y = card.position.y + HEAD_HEIGHT;
    for (const section of card.data.sections) {
      if (section.label) y += SECTION_HEIGHT;
      for (const row of section.rows) {
        if (row.id === rowId) return { x: card.position.x + (card.width ?? 0) / 2, y: y + rowHeight(row) / 2 };
        y += rowHeight(row);
      }
    }
  }
  return null;
}

export function buildMeshBoard(data: ContextMeshData, options: BoardOptions): Board {
  const query = options.search.trim().toLowerCase();
  const cards = [conversationCard(data, options, query), summaryCard(data), memoryCard(data, options), sentCard(data), answerCard(data)];

  let matches = 0;
  const rows = new Map<string, MeshRow>();
  const shown: MeshCardData[] = [];
  for (const card of cards) {
    const sections: MeshSection[] = [];
    for (const section of card.sections) {
      const kept: MeshRow[] = [];
      for (const row of section.rows) {
        const match = query !== "" && row.kind !== "gap" && rowText(row).includes(query);
        if (match) matches += 1;
        if (query && options.matchesOnly && !match) continue;
        const next = match ? { ...row, match } : row;
        kept.push(next);
        rows.set(row.id, next);
      }
      if (kept.length > 0) sections.push({ ...section, rows: kept });
    }
    if (sections.length > 0 || !(query && options.matchesOnly)) shown.push({ ...card, sections });
  }

  const stacked = options.width < STACK_BELOW;
  const { cards: placed, height } = placeCards(shown, options.width, stacked);
  return { cards: placed, links: stacked ? [] : linkRows(data, rows), rows, height, stacked, matches };
}

// ---- Cards ----------------------------------------------------------------------------------

function conversationCard(data: ContextMeshData, options: BoardOptions, query: string): MeshCardData {
  const sent = data.latest_context_package;
  const sentIds = new Set(sent ? [...sent.recent_message_ids, sent.current_message_id] : []);
  const sources = new Set<number | null>([
    ...NOTE_KINDS.flatMap(({ kind }) => data.memory[kind].map((item) => item.source_message_id)),
    ...(options.showReplaced ? data.memory_history.map((item) => item.source_message_id) : []),
  ]);
  const total = data.storage.tables.find((table) => table.name === "messages")?.row_count ?? data.messages.length;

  const rows: MeshRow[] = [];
  let hidden: MeshMessage[] = [];
  const closeGap = () => {
    if (hidden.length === 0) return;
    const [first, last] = [hidden[0]!, hidden[hidden.length - 1]!];
    // One message takes no more room than the row that would stand for it.
    rows.push(hidden.length === 1 ? messageRow(first, sentIds.has(first.id)) : {
      id: `gap-${first.id}-${last.id}`, kind: "gap", text: `${hidden.length} more messages`, tag: `#${first.id}–${last.id}`, lines: 1, sent: hidden.some((message) => sentIds.has(message.id)),
      detail: { label: "Messages", text: "", facts: [] },
    });
    hidden = [];
  };
  data.messages.forEach((message, index) => {
    const latest = index >= data.messages.length - LATEST_MESSAGES;
    const found = query !== "" && message.content_preview.toLowerCase().includes(query);
    if (options.allMessages || latest || found || sources.has(message.id)) {
      closeGap();
      rows.push(messageRow(message, sentIds.has(message.id)));
    } else hidden.push(message);
  });
  closeGap();
  return {
    id: "conversation", title: "Conversation", note: total === 1 ? "1 message" : `${total} messages`,
    sections: rows.length > 0 ? [{ rows }] : [], empty: "Nothing has been said yet.",
  };
}

function messageRow(message: MeshMessage, sent: boolean): MeshRow {
  const byUser = message.role === "user";
  const facts: RowDetail["facts"] = [["Sent", formatDate(message.created_at)]];
  if (!byUser) {
    facts.push(["Model", modelDisplayLabel(message.model) ?? "Not recorded"]);
    if (message.route_confidence != null && !wasPickedByUser(message)) facts.push(["Router", `${Math.round(message.route_confidence * 100)}% sure`]);
  }
  facts.push(["Length", `${message.content_length.toLocaleString()} characters`], ["With the last question", sent ? "Yes" : "No"]);
  return {
    id: `message-${message.id}`, kind: "message", text: plainText(message.content_preview), tag: `#${message.id}`, lines: 2, sent,
    expert: byUser ? undefined : asMode(message.route),
    detail: { label: byUser ? `Your message #${message.id}` : `${expertDisplayLabel(message.route) ?? "Answer"}, message #${message.id}`, text: message.content_preview, facts },
  };
}

function summaryCard(data: ContextMeshData): MeshCardData {
  const { summary } = data;
  return {
    id: "summary", title: "Summary", note: summary.text ? `Covers the chat up to #${summary.through_message_id ?? "?"}` : undefined,
    empty: "Written once the chat no longer fits in the recent messages.",
    sections: !summary.text ? [] : [{ rows: [{
      id: "summary", kind: "summary", text: plainText(summary.text), lines: 4, sent: data.latest_context_package?.summary_included,
      detail: {
        label: "Summary of older messages", text: summary.text,
        facts: [["Covers", `${summary.message_count} messages`], ["Written by", modelDisplayLabel(summary.model) ?? "Not recorded"], ...(summary.updated_at ? [["Updated", formatDate(summary.updated_at)] as [string, string]] : [])],
        sourceMessageId: summary.through_message_id,
      },
    }] }],
  };
}

function memoryCard(data: ContextMeshData, options: BoardOptions): MeshCardData {
  const { memory } = data;
  const sent = data.latest_context_package;
  const sentIds = new Set(sent?.memory_items.map((item) => item.id));
  const replaced = options.showReplaced ? data.memory_history : [];
  const kept = new Set(NOTE_KINDS.flatMap(({ kind }) => memory[kind].map((item) => item.id)));
  const sections: MeshSection[] = [];
  if (memory.current_goal) sections.push({ label: "Goal", rows: [{
    id: "goal", kind: "goal", text: memory.current_goal, lines: 2, sent: Boolean(sent?.current_goal),
    detail: { label: "Goal", text: memory.current_goal, facts: [["With the last question", sent?.current_goal ? "Yes" : "No"]], editable: "goal" },
  }] });
  for (const { kind, label, one } of NOTE_KINDS) {
    const rows = memory[kind].flatMap((item) => [
      noteRow(item, one, sentIds.has(item.id)),
      ...replaced.filter((old) => old.memory_id === item.id).map((old) => replacedRow(old, one)),
    ]);
    if (rows.length > 0) sections.push({ label, rows });
  }
  const forgotten = replaced.filter((old) => !kept.has(old.memory_id));
  if (forgotten.length > 0) sections.push({ label: "No longer kept", rows: forgotten.map((old) => replacedRow(old, NOTE_KINDS.find(({ kind }) => kind === old.category)?.one ?? "Topic")) });
  if (memory.topics.length > 0) {
    const text = memory.topics.join(", ");
    sections.push({ label: "Topics", rows: [{ id: "topics", kind: "topics", text, lines: 2, detail: { label: "Topics", text, facts: [] } }] });
  }
  const count = noteCount(memory);
  return { id: "memory", title: "Memory", note: count === 1 ? "1 note" : `${count} notes`, sections, empty: "Facts, decisions, limits and goals from your messages are kept here." };
}

function noteRow(item: MeshMemoryItem, label: string, sent: boolean): MeshRow {
  return {
    id: `memory-${item.id}`, kind: "note", text: item.text, tag: item.source_message_id == null ? "yours" : `#${item.source_message_id}`, lines: 2, sent,
    detail: {
      label, text: item.text, sourceMessageId: item.source_message_id, editable: { noteId: item.id },
      facts: [["Source", noteSource(item)], ["Updated", formatDate(item.updated_at)], ...(item.topic ? [["Topic", item.topic] as [string, string]] : []), ["With the last question", sent ? "Yes" : "No"]],
    },
  };
}

function replacedRow(old: MeshMemoryHistory, label: string): MeshRow {
  return {
    id: `replaced-${old.event_id}`, kind: "replaced", text: old.text, lines: 1,
    detail: { label: `${label}, ${old.replaced_by_id ? "before it changed" : "no longer kept"}`, text: old.text, facts: [[old.replaced_by_id ? "Changed" : "Removed", formatDate(old.created_at)]], sourceMessageId: old.source_message_id },
  };
}

function sentCard(data: ContextMeshData): MeshCardData {
  const sent = data.latest_context_package;
  const card = { id: "sent" as const, title: "Sent to the model", empty: "Ask something, and what the model was given appears here." };
  if (!sent) return { ...card, sections: [] };
  const row = (id: string, title: string, text: string, facts: RowDetail["facts"] = [], full = text): MeshRow => ({ id: `sent-${id}`, kind: "sent", title, text, lines: 2, detail: { label: title, text: full, facts } });
  const rows = [row("question", "The question", sent.current_prompt || "Not recorded", sent.current_message_id ? [["Message", `#${sent.current_message_id}`]] : [])];
  if (sent.summary_included) rows.push(row("summary", "The summary", sent.summary_through_message_id ? `Up to message #${sent.summary_through_message_id}` : "Of the older messages", [], sent.summary_text));
  if (sent.current_goal) rows.push(row("goal", "The goal", sent.current_goal));
  if (sent.memory_items.length > 0) rows.push(row("notes", sent.memory_items.length === 1 ? "1 note" : `${sent.memory_items.length} notes`, sent.memory_items.map((item) => item.text).join(" "), [], sent.memory_items.map((item) => `• ${item.text}`).join("\n")));
  const recent = sent.recent_message_ids;
  if (recent.length > 0) rows.push(row("messages", recent.length === 1 ? "1 recent message" : `${recent.length} recent messages`, recent.length === 1 ? `#${recent[0]}` : `#${recent[0]} to #${recent[recent.length - 1]}`, [], sent.recent_messages.map((message) => `#${message.id} ${message.role === "user" ? "You" : "Answer"}: ${message.content}`).join("\n\n")));
  return { ...card, note: `${sent.approx_context_size.toLocaleString()} characters`, sections: [{ rows }] };
}

function answerCard(data: ContextMeshData): MeshCardData {
  const sent = data.latest_context_package;
  const answer = data.messages.find((message) => message.id === sent?.response_message_id);
  if (!sent) return { id: "answer", title: "Answer", sections: [], empty: "The expert and the model that answered appear here." };
  const byRouter = !answer || !wasPickedByUser(answer);
  const sure = byRouter && answer?.route_confidence != null ? `${Math.round(answer.route_confidence * 100)}% sure` : "";
  const rows: MeshRow[] = [{
    id: "choice", kind: "answer", title: byRouter ? "Picked by the router" : "Picked by you", lines: 2,
    text: byRouter ? [modelDisplayLabel(sent.router_model), sure].filter(Boolean).join(", ") : "The router was not asked",
    detail: { label: "Who picked the expert", text: byRouter ? `The router chose the ${sent.expert_name}.` : `You chose the ${sent.expert_name}.`, facts: [...(byRouter ? [["Router model", modelDisplayLabel(sent.router_model) ?? "Not recorded"] as [string, string]] : []), ...(sure ? [["Confidence", sure] as [string, string]] : [])] },
  }];
  if (answer) rows.push({ ...messageRow(answer, false), id: "answer", kind: "answer", expert: undefined, lines: 4 });
  return { id: "answer", title: sent.expert_name, note: modelDisplayLabel(sent.model) ?? undefined, expert: asMode(sent.expert), sections: [{ rows }], empty: "" };
}

// ---- Links and layout -----------------------------------------------------------------------

function linkRows(data: ContextMeshData, rows: Map<string, MeshRow>): MeshLink[] {
  const links: MeshLink[] = [];
  const cardOf = (rowId: string): CardId => {
    const kind = rows.get(rowId)!.kind;
    return kind === "message" || kind === "gap" ? "conversation" : kind === "summary" ? "summary" : kind === "sent" ? "sent" : kind === "answer" ? "answer" : "memory";
  };
  const link = (from: string | undefined, to: string, quiet = false) => {
    if (!from || !rows.has(from) || !rows.has(to)) return;
    links.push({ id: `${from}>${to}`, source: cardOf(from), sourceHandle: from, target: cardOf(to), targetHandle: to, data: { from, to, quiet } });
  };
  /** The row that shows a message: its own, or the one standing for the messages around it. */
  const messageRowId = (id: number | null | undefined): string | undefined => {
    if (id == null) return undefined;
    if (rows.has(`message-${id}`)) return `message-${id}`;
    return [...rows.keys()].find((key) => { const gap = /^gap-(\d+)-(\d+)$/.exec(key); return gap !== null && Number(gap[1]) <= id && id <= Number(gap[2]); });
  };

  link(messageRowId(data.summary.through_message_id), "summary");
  for (const { kind } of NOTE_KINDS) for (const item of data.memory[kind]) link(messageRowId(item.source_message_id), `memory-${item.id}`);

  const sent = data.latest_context_package;
  if (sent) {
    link("summary", "sent-summary");
    link("goal", "sent-goal");
    for (const item of sent.memory_items) link(`memory-${item.id}`, "sent-notes");
    for (const id of sent.recent_message_ids) link(messageRowId(id), "sent-messages", true);
    link(messageRowId(sent.current_message_id), "sent-question", true);
    const onBoard = new Set([...rows.values()].map((row) => row.kind));
    if (onBoard.has("sent") && onBoard.has("answer")) links.push({ id: "sent>answer", source: "sent", sourceHandle: "bottom", target: "answer", targetHandle: "top", data: { from: "sent", to: "answer", quiet: false } });
    link(messageRowId(sent.response_message_id), "answer", true);
  }
  // Several hidden messages can share one row; two links between the same rows are one link.
  return [...new Map(links.map((item) => [item.id, item])).values()];
}

/** Rows directly linked to `rowId`, itself included; for a note also the values it replaced. */
export function connectedRows(board: Board, data: ContextMeshData, rowId: string): Set<string> {
  const connected = new Set([rowId]);
  // A stacked board draws no links, but selecting still shows what belongs together.
  for (const { data: ends } of board.stacked ? linkRows(data, board.rows) : board.links) {
    if (ends?.from === rowId) connected.add(ends.to);
    if (ends?.to === rowId) connected.add(ends.from);
  }
  for (const old of data.memory_history) {
    const pair = [`memory-${old.memory_id}`, `replaced-${old.event_id}`];
    if (pair.includes(rowId)) pair.forEach((id) => connected.add(id));
  }
  return connected;
}

const COLUMN: Record<CardId, number> = { conversation: 0, summary: 1, memory: 1, sent: 2, answer: 2 };

function placeCards(cards: MeshCardData[], width: number, stacked: boolean): { cards: MeshCard[]; height: number } {
  const columns = stacked ? 1 : 3;
  const margin = stacked ? 12 : MARGIN;
  const columnWidth = Math.floor((width - 2 * margin - (columns - 1) * COLUMN_GAP) / columns);
  const nextY = [margin, margin, margin];
  const placed = cards.map((card): MeshCard => {
    const column = stacked ? 0 : COLUMN[card.id];
    const height = cardHeight(card);
    const position = { x: margin + column * (columnWidth + COLUMN_GAP), y: nextY[column]! };
    nextY[column]! += height + CARD_GAP;
    return { id: card.id, type: "card", position, width: columnWidth, height, data: card };
  });
  return { cards: placed, height: Math.max(...nextY) - CARD_GAP + margin };
}

/** A preview without the marks that only make sense once they are rendered. */
function plainText(markdown: string): string {
  return markdown.replace(/```\w*\s?/g, "").replace(/\*\*|`/g, "").replace(/(^|\s)#{1,6}\s/g, "$1").trim();
}

function rowText(row: MeshRow): string {
  return `${row.title ?? ""} ${row.text} ${row.tag ?? ""} ${row.detail.text} ${row.detail.facts.map(([, value]) => value).join(" ")}`.toLowerCase();
}
