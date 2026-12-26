import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ api: { listSessions: vi.fn(), getSession: vi.fn(), createSession: vi.fn(), listModels: vi.fn(), getSessionContext: vi.fn(), system: vi.fn(), health: vi.fn() }, streamChat: vi.fn() }));

vi.mock("./api/client", () => mocks);
vi.mock("./features/context-mesh/hooks/useContextMesh", () => ({ useContextMesh: () => ({ data: null, loading: false, error: null, refresh: vi.fn() }) }));
vi.mock("./components/app-shell/Sidebar", () => ({ Sidebar: ({ sessions, onSelect, onNew }: any) => <aside>{sessions.map((session: any) => <button key={session.id} onClick={() => onSelect(session.id)}>{session.title}</button>)}<button onClick={onNew}>New chat</button></aside> }));
vi.mock("./components/app-shell/Header", () => ({ Header: ({ title, status, themePreference, onThemeChange }: any) => <><h1>{title}</h1><b data-testid="status">{status.label}</b><i data-testid="preference">{themePreference}</i><button onClick={() => onThemeChange("dark")}>Dark</button><button onClick={() => onThemeChange("system")}>System</button></> }));
vi.mock("./components/chat/ChatView", () => ({ ChatView: ({ phase, sessionId, messages, input, onInput, onSend, onStop, isStreaming, onRegenerate, hasEarlierMessages, loadingEarlier, onLoadEarlier, error }: any) => <main data-session-id={sessionId ?? ""}><output>{messages.map((message: any) => message.content).join("|")}</output>{error && <div role="alert">{error}</div>}<input aria-label="Message" value={input} onChange={(event) => onInput(event.target.value)} /><button onClick={onSend}>Send</button><button onClick={onStop}>Stop</button><button onClick={onRegenerate}>Resend</button>{hasEarlierMessages && <button onClick={onLoadEarlier} disabled={loadingEarlier}>Load earlier messages</button>}<span>{isStreaming ? "streaming" : "idle"}</span>{isStreaming && phase && <p role="status">{phase}</p>}</main> }));
vi.mock("./components/telemetry/TelemetryDrawer", () => ({ TelemetryDrawer: () => null }));
vi.mock("./features/context-mesh/ContextMeshOverlay", () => ({ ContextMeshOverlay: () => null }));

import App from "./App";
import type { StreamEvent } from "./api/types";

const sessions = [
  { id: "one", title: "First chat", created_at: "", updated_at: "", preferred_mode: "auto" },
  { id: "two", title: "Second chat", created_at: "", updated_at: "", preferred_mode: "auto" },
];
const detail = (id: string) => ({ ...sessions.find((session) => session.id === id)!, messages: [], has_more: true, next_before_created_at: "2026-10-25T12:30:00Z", next_before_id: 101 });
let streams: Array<{ signal: AbortSignal; onEvent: (event: StreamEvent) => void; resolve: () => void }>;

describe("App stream ownership", () => {
  beforeEach(() => {
    streams = [];
    mocks.api.listSessions.mockResolvedValue(sessions);
    mocks.api.getSession.mockImplementation(async (id: string, cursor?: { beforeCreatedAt: string; beforeId: number }) => cursor ? { ...detail(id), messages: [{ id: cursor.beforeId - 1, role: "user", content: "older history" }], has_more: false, next_before_created_at: null, next_before_id: null } : detail(id));
    mocks.api.createSession.mockResolvedValue({ id: "new", title: "New chat", created_at: "", updated_at: "", preferred_mode: "auto" });
    mocks.api.listModels.mockResolvedValue({ assignments: { router: "", conversation: "", stem: "", coding: "" } });
    mocks.api.getSessionContext.mockResolvedValue(null);
    mocks.api.health.mockResolvedValue({ status: "ok", backend: "up", ollama: "up", database: "up", models: [] });
    mocks.streamChat.mockImplementation((_input: unknown, signal: AbortSignal, onEvent: (event: StreamEvent) => void) => new Promise<void>((resolve) => { streams.push({ signal, onEvent, resolve }); }));
  });

  it("shows the title of the chat on screen", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByRole("heading")).toHaveTextContent("First chat"));
    fireEvent.click(screen.getByRole("button", { name: "Second chat" }));
    await waitFor(() => expect(screen.getByRole("heading")).toHaveTextContent("Second chat"));
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    expect(screen.getByRole("heading")).toHaveTextContent("New chat");
  });

  it("aborts and ignores events from the prior session after switching chats", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));

    fireEvent.click(screen.getByRole("button", { name: "Second chat" }));
    await waitFor(() => expect(mocks.api.getSession).toHaveBeenCalledWith("two"));
    streams[0]!.onEvent({ type: "token", data: { text: "wrong chat" } });
    expect(screen.getByRole("main")).not.toHaveTextContent("wrong chat");
    expect(streams[0]!.signal.aborted).toBe(true);
  });

  it("shows the current phase while streaming and swaps the answer when it is automatically repaired", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    expect(screen.getByText(/Routing your request/)).toBeInTheDocument();

    act(() => streams[0]!.onEvent({ type: "route", data: { expert: "coding" } }));
    act(() => streams[0]!.onEvent({ type: "status", data: { state: "generating" } }));
    expect(screen.getByText("Generating…")).toBeInTheDocument();
    act(() => streams[0]!.onEvent({ type: "token", data: { text: "broken code" } }));
    expect(screen.getByRole("main")).toHaveTextContent("broken code");

    act(() => streams[0]!.onEvent({ type: "status", data: { state: "repairing" } }));
    expect(screen.getByText(/fixing it/)).toBeInTheDocument();
    act(() => streams[0]!.onEvent({ type: "replace", data: { text: "fixed code" } }));
    expect(screen.getByRole("main")).toHaveTextContent("fixed code");
    expect(screen.getByRole("main")).not.toHaveTextContent("broken code");
  });

  it("ignores heartbeat events and explains a busy session", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));

    act(() => streams[0]!.onEvent({ type: "heartbeat", data: {} }));
    expect(screen.getByText("streaming")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    act(() => streams[0]!.onEvent({ type: "error", data: { code: "SESSION_BUSY", message: "raw" } }));
    expect(screen.getByRole("alert")).toHaveTextContent("still answering");
  });

  it("loads an earlier bounded page and prepends it to the current chat", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.click(await screen.findByRole("button", { name: "Load earlier messages" }));
    await waitFor(() => expect(mocks.api.getSession).toHaveBeenCalledWith("one", { beforeCreatedAt: "2026-10-25T12:30:00Z", beforeId: 101 }));
    await waitFor(() => expect(screen.getByRole("main")).toHaveTextContent("older history"));
  });

  it("does not let an old stopped stream clear the newer resend state", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    fireEvent.click(screen.getByRole("button", { name: "Resend" }));
    await waitFor(() => expect(streams).toHaveLength(2));
    streams[0]!.resolve();
    await waitFor(() => expect(screen.getByText("streaming")).toBeInTheDocument());
    expect(streams[1]!.signal.aborted).toBe(false);
  });

  const history = (id: string) => ({ ...detail(id), has_more: false, messages: [
    { id: 1, role: "user", content: `prompt in ${id}` },
    { id: 2, role: "assistant", content: `answer in ${id}`, route: "conversation", model: "m" },
  ] });

  it("regenerates the prompt of the chat on screen, not the last prompt sent elsewhere", async () => {
    mocks.api.getSession.mockImplementation(async (id: string) => history(id));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("main")).toHaveTextContent("answer in one"));
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "sent in chat one" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Second chat" }));
    await waitFor(() => expect(screen.getByRole("main")).toHaveTextContent("answer in two"));

    fireEvent.click(screen.getByRole("button", { name: "Resend" }));

    await waitFor(() => expect(streams).toHaveLength(2));
    expect(mocks.streamChat.mock.lastCall![0]).toMatchObject({ message: "prompt in two", sessionId: "two", regenerate: true });
    expect(screen.getByRole("main")).not.toHaveTextContent("answer in two");
  });

  it("regenerates after a page reload and puts the old answer back when the retry fails", async () => {
    mocks.api.getSession.mockImplementation(async (id: string) => history(id));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("main")).toHaveTextContent("answer in one"));
    fireEvent.click(screen.getByRole("button", { name: "Resend" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    act(() => streams[0]!.onEvent({ type: "token", data: { text: "half of a new" } }));
    expect(screen.getByRole("main")).not.toHaveTextContent("answer in one");

    act(() => streams[0]!.onEvent({ type: "error", data: { code: "GENERATION_TIMEOUT", message: "raw" } }));

    expect(screen.getByRole("main")).toHaveTextContent("answer in one");
    expect(screen.getByRole("main")).not.toHaveTextContent("half of a new");
  });

  it("shows a burst of tokens completely and in order when the answer ends", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    act(() => {
      for (let index = 0; index < 50; index += 1) streams[0]!.onEvent({ type: "token", data: { text: `${index},` } });
      streams[0]!.onEvent({ type: "done", data: {} });
    });
    expect(screen.getByRole("main")).toHaveTextContent(Array.from({ length: 50 }, (_, index) => `${index},`).join(""));
  });

  it("reports an answer whose connection closed early instead of treating it as complete", async () => {
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(streams).toHaveLength(1));
    act(() => streams[0]!.onEvent({ type: "token", data: { text: "partial text" } }));
    await act(async () => streams[0]!.resolve());

    expect(screen.getByRole("alert")).toHaveTextContent("closed before the answer was finished");
    expect(screen.getByRole("main")).toHaveTextContent("partial text");
    expect(screen.getByText("idle")).toBeInTheDocument();
  });

  it("clears only the failed request and shows its error", async () => {
    mocks.streamChat.mockImplementationOnce(() => Promise.reject(new Error("network failed")));
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.getByRole("main")).toHaveTextContent("idle"));
    expect(screen.getByRole("main")).toHaveTextContent("network failed");
  });

  it("uses the OS theme until a day or night choice is saved", async () => {
    const storage = new Map<string, string>();
    Object.defineProperty(window, "localStorage", { configurable: true, value: { getItem: (key: string) => storage.get(key) ?? null, setItem: (key: string, value: string) => storage.set(key, value), removeItem: (key: string) => storage.delete(key), clear: () => storage.clear() } });
    let onMediaChange: (() => void) | undefined;
    const media = { matches: true, addEventListener: (_: string, listener: () => void) => { onMediaChange = listener; }, removeEventListener: vi.fn() };
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue(media));
    const first = render(<App />);
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    media.matches = false;
    act(() => onMediaChange?.());
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
    fireEvent.click(screen.getByRole("button", { name: "Dark" }));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    expect(localStorage.getItem("codemesh-theme-preference")).toBe("dark");
    expect(screen.getByTestId("preference")).toHaveTextContent("dark");
    fireEvent.click(screen.getByRole("button", { name: "System" }));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
    expect(localStorage.getItem("codemesh-theme-preference")).toBeNull();
    media.matches = true;
    act(() => onMediaChange?.());
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    first.unmount();
    render(<App />);
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    vi.unstubAllGlobals();
  });

  it("releases the composer and shows a retryable error when the first session fails to load", async () => {
    mocks.api.getSession.mockRejectedValueOnce(new Error("offline"));
    render(<App />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Select it again to retry"));
    // Retrying by selecting the same conversation recovers.
    fireEvent.click(screen.getByRole("button", { name: "First chat" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });

  it("does not claim to be ready while Ollama is down, even though chats load", async () => {
    mocks.api.health.mockResolvedValue({ status: "ok", backend: "up", ollama: "down", database: "up", models: [] });
    render(<App />);
    await screen.findByRole("button", { name: "First chat" });
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("Ollama offline"));
  });

  it("loads the chats when a backend that was not running at start comes up", async () => {
    mocks.api.health.mockRejectedValue(new TypeError("Failed to fetch"));
    mocks.api.listSessions.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<App />);
    await waitFor(() => expect(screen.getByTestId("status")).toHaveTextContent("Backend offline"));
    expect(screen.queryByRole("button", { name: "First chat" })).not.toBeInTheDocument();

    mocks.api.health.mockResolvedValue({ status: "ok", backend: "up", ollama: "up", database: "up", models: [] });
    act(() => { window.dispatchEvent(new Event("focus")); });

    expect(await screen.findByRole("button", { name: "First chat" })).toBeInTheDocument();
    expect(screen.getByTestId("status")).toHaveTextContent("Ready");
  });

  it("keeps New Chat selected when the initial session list resolves later", async () => {
    let resolveList!: (value: typeof sessions) => void;
    const sessionReadsBefore = mocks.api.getSession.mock.calls.length;
    mocks.api.listSessions.mockImplementationOnce(() => new Promise((resolve) => { resolveList = resolve; }));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    await act(async () => { resolveList(sessions); });
    await waitFor(() => expect(screen.getByRole("button", { name: "First chat" })).toBeInTheDocument());
    expect(screen.getByRole("main")).toHaveAttribute("data-session-id", "");
    expect(mocks.api.getSession).toHaveBeenCalledTimes(sessionReadsBefore);
  });
});
