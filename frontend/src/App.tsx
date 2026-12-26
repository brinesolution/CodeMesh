import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";

import { api, streamChat } from "./api/client";
import type { ChatMessage, ContextIntelligenceSettings, ContextSettingsResponse, MetricsData, Mode, ModelConfiguration, ModelRole, RouteData, SessionContext, SessionDetail, SessionHistoryCursor, SessionSummary, StreamEvent, SystemSnapshot, ValidationData } from "./api/types";
import { Sidebar } from "./components/app-shell/Sidebar";
import { Header } from "./components/app-shell/Header";
import { ChatView } from "./components/chat/ChatView";
import { TelemetryDrawer, type DrawerTab } from "./components/telemetry/TelemetryDrawer";
const ContextMeshOverlay = lazy(() => import("./features/context-mesh/ContextMeshOverlay").then((module) => ({ default: module.ContextMeshOverlay })));
import { useContextMesh } from "./features/context-mesh/hooks/useContextMesh";
import { latestAssistantMessage, latestUserMessage, metricsDataFromMessage, routeDataFromMessage, validationDataFromMessage } from "./lib/routing";
import { useRuntimeStatus } from "./lib/useRuntimeStatus";
import { applyTheme, readSystemTheme, readThemePreference, THEME_STORAGE_KEY, type EffectiveTheme, type ThemePreference } from "./theme";

function errorMessage(code: string | undefined, fallback: string): string {
  return ({
    OLLAMA_UNAVAILABLE: "Local model service is not running. Start Ollama and retry.",
    MODEL_NOT_INSTALLED: "The selected local model is missing. Run scripts\\pull-models.ps1 and retry.",
    GENERATION_TIMEOUT: "The model took too long to respond. Retry or switch expert.",
    SESSION_BUSY: "This conversation is still answering. Wait for it to finish or press Stop.",
    EMPTY_RESPONSE: "The model returned an empty response. Try again or choose another specialist.",
  } as Record<string, string>)[code ?? ""] ?? fallback;
}

const STREAM_PHASE_LABELS: Record<string, string> = {
  model_loading: "Loading the specialist model…",
  thinking: "Thinking it through…",
  generating: "Generating…",
  repairing: "Checking the answer and fixing it…",
};

interface ActiveRequest {
  id: number;
  sessionId: string | null;
  controller: AbortController | null;
  /** Answers taken off screen by Regenerate; put back if the new answer does not finish. */
  replaced: ChatMessage[];
  finished: boolean;
  /** Text received since the last screen update. Tokens are shown in batches, not one by one. */
  pendingText: string;
  flushTimer: number | undefined;
}

const TOKEN_FLUSH_MS = 40;
const CONTINUE_PROMPT = "Continue exactly where your last answer stopped. Do not repeat what you already wrote.";

/** Merge fields into the answer currently being written. */
function patchAnswer(messages: ChatMessage[], patch: (answer: ChatMessage) => Partial<ChatMessage>): ChatMessage[] {
  const last = messages[messages.length - 1];
  return last?.role === "assistant" ? [...messages.slice(0, -1), { ...last, ...patch(last) }] : messages;
}

/** Close a turn that did not complete: restore a replaced answer, keep partial text, or drop an empty bubble. */
function closeUnfinishedTurn(messages: ChatMessage[], request: ActiveRequest): ChatMessage[] {
  const last = messages[messages.length - 1];
  if (last?.role !== "assistant" || !last.transient) return messages;
  const kept = messages.slice(0, -1);
  if (request.replaced.length > 0) return [...kept, ...request.replaced];
  return last.content ? [...kept, { ...last, transient: false, validation_status: "interrupted" }] : kept;
}

export default function App() {
  const [themePreference, setThemePreference] = useState<ThemePreference>(readThemePreference);
  const [systemPrefersDark, setSystemPrefersDark] = useState(() => readSystemTheme() === "dark");
  const theme: EffectiveTheme = themePreference === "system" ? (systemPrefersDark ? "dark" : "light") : themePreference;
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [historyHasMore, setHistoryHasMore] = useState(false);
  const [historyCursor, setHistoryCursor] = useState<SessionHistoryCursor | null>(null);
  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<Mode>("auto");
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamPhase, setStreamPhase] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [telemetryOpen, setTelemetryOpen] = useState(false);
  const [contextMeshOpen, setContextMeshOpen] = useState(false);
  const [contextMeshRefreshKey, setContextMeshRefreshKey] = useState(0);
  const [telemetryTab, setTelemetryTab] = useState<DrawerTab>("overview");
  const [system, setSystem] = useState<SystemSnapshot | null>(null);
  const [modelConfiguration, setModelConfiguration] = useState<ModelConfiguration | null>(null);
  const [modelError, setModelError] = useState<string | null>(null);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [savingModelRole, setSavingModelRole] = useState<ModelRole | null>(null);
  const [resettingModels, setResettingModels] = useState(false);
  const [contextSettings, setContextSettings] = useState<ContextSettingsResponse | null>(null);
  const [contextSettingsError, setContextSettingsError] = useState<string | null>(null);
  const [contextSettingsLoading, setContextSettingsLoading] = useState(false);
  const [savingContextKey, setSavingContextKey] = useState<keyof ContextIntelligenceSettings | null>(null);
  const [resettingContext, setResettingContext] = useState(false);
  const [sessionContext, setSessionContext] = useState<SessionContext | null>(null);
  const [contextError, setContextError] = useState<string | null>(null);
  const [contextLoading, setContextLoading] = useState(false);
  const [route, setRoute] = useState<RouteData | undefined>();
  const [validation, setValidation] = useState<ValidationData | undefined>();
  const [metrics, setMetrics] = useState<MetricsData | undefined>();
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const activeSessionRef = useRef<string | null>(null);
  const activeRequestRef = useRef<ActiveRequest | null>(null);
  const requestSequenceRef = useRef(0);
  const sessionLoadSequenceRef = useRef(0);
  const historyRequestRef = useRef(0);
  const sessionsLoadedRef = useRef(false);
  const contextMesh = useContextMesh(activeSessionId, contextMeshOpen, contextMeshRefreshKey);
  const { status: runtime, refresh: refreshRuntime } = useRuntimeStatus();

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setSystemPrefersDark(media.matches);
    update();
    media.addEventListener?.("change", update);
    return () => media.removeEventListener?.("change", update);
  }, []);

  useEffect(() => {
    applyTheme(document.documentElement, theme);
  }, [theme]);

  const toggleTheme = () => {
    const next: EffectiveTheme = theme === "dark" ? "light" : "dark";
    setThemePreference(next);
    try { window.localStorage.setItem(THEME_STORAGE_KEY, next); } catch { /* The in-memory choice still applies for this visit. */ }
  };

  const useSystemTheme = () => {
    setThemePreference("system");
    try { window.localStorage.removeItem(THEME_STORAGE_KEY); } catch { /* The system choice still applies for this visit. */ }
  };

  const restoreSessionState = (detail: SessionDetail) => {
    const assistant = latestAssistantMessage(detail.messages);
    const hasOlderPage = detail.has_more && detail.next_before_created_at !== null && detail.next_before_id !== null;
    setMessages(detail.messages);
    setHistoryHasMore(hasOlderPage);
    setHistoryCursor(detail.has_more && detail.next_before_created_at !== null && detail.next_before_id !== null
      ? { beforeCreatedAt: detail.next_before_created_at, beforeId: detail.next_before_id }
      : null);
    setLoadingEarlier(false);
    setSessionLoading(false);
    setRoute(routeDataFromMessage(assistant, detail.preferred_mode, undefined, detail.id));
    setMetrics(metricsDataFromMessage(assistant));
    setValidation(validationDataFromMessage(assistant));
  };

  const refreshSessions = useCallback(async () => {
    try {
      const loaded = await api.listSessions();
      setSessions(loaded);
      sessionsLoadedRef.current = true;
      return loaded;
    } catch {
      void refreshRuntime();
      return [];
    }
  }, [refreshRuntime]);

  // Runs at start, and again when a backend that was not running at start comes up.
  const backendDown = runtime.state === "backend-offline";
  useEffect(() => {
    if (backendDown || sessionsLoadedRef.current) return;
    const navigationId = ++sessionLoadSequenceRef.current;
    void refreshSessions().then(async (loaded) => {
      if (loaded[0] && sessionLoadSequenceRef.current === navigationId) {
        activeSessionRef.current = loaded[0].id;
        setActiveSessionId(loaded[0].id);
        setMode(loaded[0].preferred_mode ?? "auto");
        setSessionLoading(true);
        const loadId = ++sessionLoadSequenceRef.current;
        try {
          const detail = await api.getSession(loaded[0].id);
          if (sessionLoadSequenceRef.current === loadId && activeSessionRef.current === loaded[0].id) restoreSessionState(detail);
        } catch {
          // Never leave the composer stuck on "Loading conversation": release it and explain how to retry.
          if (sessionLoadSequenceRef.current === loadId && activeSessionRef.current === loaded[0].id) {
            setSessionLoading(false);
            setError("That conversation could not be loaded. Select it again to retry.");
          }
          void refreshRuntime();
        }
      }
    });
  }, [backendDown, refreshRuntime, refreshSessions]);

  useEffect(() => {
    if (!telemetryOpen) return;
    const poll = () => { void api.system().then(setSystem).catch(() => setSystem(null)); };
    poll();
    const interval = window.setInterval(poll, 2000);
    return () => window.clearInterval(interval);
  }, [telemetryOpen]);

  const refreshContextSettings = useCallback(async () => {
    setContextSettingsLoading(true);
    setContextSettingsError(null);
    try {
      const loaded = await api.getContextSettings();
      setContextSettings(loaded);
      return loaded;
    } catch (caught) {
      setContextSettingsError(caught instanceof Error ? caught.message : "Context settings could not be loaded.");
      throw caught;
    } finally {
      setContextSettingsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (telemetryOpen) void refreshContextSettings().catch(() => undefined);
  }, [refreshContextSettings, telemetryOpen]);

  const refreshModels = useCallback(async () => {
    setModelsLoading(true);
    setModelError(null);
    try {
      const configuration = await api.listModels();
      setModelConfiguration(configuration);
      return configuration;
    } catch (caught) {
      setModelError(caught instanceof Error ? caught.message : "The Ollama model list could not be loaded.");
      throw caught;
    } finally {
      setModelsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!backendDown) void refreshModels().catch(() => undefined);
  }, [backendDown, refreshModels]);

  useEffect(() => {
    const routerModel = modelConfiguration?.assignments.router;
    if (!routerModel) return;
    setRoute((current) => current && current.mode === "auto" && !current.router_model ? { ...current, router_model: routerModel } : current);
  }, [modelConfiguration]);

  const refreshContext = useCallback(async (requestedSessionId: string | null = activeSessionId) => {
    if (!requestedSessionId) {
      setSessionContext(null);
      setContextError(null);
      return null;
    }
    setContextLoading(true);
    setContextError(null);
    try {
      const context = await api.getSessionContext(requestedSessionId);
      if (requestedSessionId === activeSessionId) setSessionContext(context);
      return context;
    } catch (caught) {
      if (requestedSessionId === activeSessionId) setContextError(caught instanceof Error ? caught.message : "The shared context could not be loaded.");
      return null;
    } finally {
      setContextLoading(false);
    }
  }, [activeSessionId]);

  useEffect(() => {
    if (telemetryOpen) void refreshContext(activeSessionId);
  }, [activeSessionId, refreshContext, telemetryOpen]);

  const assignModel = useCallback(async (role: ModelRole, model: string) => {
    setSavingModelRole(role);
    setModelError(null);
    try {
      setModelConfiguration(await api.assignModel(role, model));
      void refreshRuntime();
    } catch (caught) {
      setModelError(caught instanceof Error ? caught.message : "The model assignment could not be saved.");
    } finally {
      setSavingModelRole(null);
    }
  }, [refreshRuntime]);

  const resetModels = useCallback(async () => {
    setResettingModels(true);
    setModelError(null);
    try {
      setModelConfiguration(await api.resetModels());
      void refreshRuntime();
    } catch (caught) {
      setModelError(caught instanceof Error ? caught.message : "The default model assignments could not be restored.");
    } finally {
      setResettingModels(false);
    }
  }, [refreshRuntime]);

  const toggleContextSetting = useCallback(async (key: keyof ContextIntelligenceSettings, value: boolean) => {
    setSavingContextKey(key);
    setContextSettingsError(null);
    try {
      setContextSettings(await api.updateContextSettings({ [key]: value }));
    } catch (caught) {
      setContextSettingsError(caught instanceof Error ? caught.message : "The context setting could not be saved.");
    } finally {
      setSavingContextKey(null);
    }
  }, []);

  const resetContextSettings = useCallback(async () => {
    setResettingContext(true);
    setContextSettingsError(null);
    try {
      setContextSettings(await api.resetContextSettings());
    } catch (caught) {
      setContextSettingsError(caught instanceof Error ? caught.message : "Context defaults could not be restored.");
    } finally {
      setResettingContext(false);
    }
  }, []);

  const selectSession = async (id: string) => {
    const loadId = ++sessionLoadSequenceRef.current;
    historyRequestRef.current++;
    activeSessionRef.current = id;
    setActiveSessionId(id);
    setMessages([]);
    setHistoryHasMore(false);
    setHistoryCursor(null);
    setSessionLoading(true);
    setRoute(undefined); setValidation(undefined); setMetrics(undefined); setError(null);
    const running = activeRequestRef.current;
    activeRequestRef.current = null;
    abortRef.current = null;
    running?.controller?.abort();
    setIsStreaming(false);
    try {
      const detail = await api.getSession(id);
      if (sessionLoadSequenceRef.current !== loadId) return;
      setActiveSessionId(id); setMode(detail.preferred_mode ?? "auto"); setError(null); restoreSessionState(detail); setSidebarOpen(false);
    } catch { if (sessionLoadSequenceRef.current === loadId) { setSessionLoading(false); setError("That conversation could not be loaded. Select it again to retry."); } }
  };

  const newChat = () => { sessionLoadSequenceRef.current++; historyRequestRef.current++; const running = activeRequestRef.current; activeRequestRef.current = null; abortRef.current = null; activeSessionRef.current = null; running?.controller?.abort(); setIsStreaming(false); setSessionLoading(false); setActiveSessionId(null); setHistoryHasMore(false); setHistoryCursor(null); setSessionContext(null); setMessages([]); setInput(""); setMode("auto"); setError(null); setRoute(undefined); setValidation(undefined); setMetrics(undefined); setSidebarOpen(false); setContextMeshOpen(false); };

  const deleteSession = async (id: string) => {
    try { await api.deleteSession(id); const remaining = await refreshSessions(); if (id === activeSessionId) { if (remaining[0]) await selectSession(remaining[0].id); else newChat(); } } catch { setError("The conversation could not be deleted."); }
  };

  const loadEarlier = async () => {
    const sessionId = activeSessionRef.current;
    const beforeId = historyCursor;
    if (!sessionId || beforeId === null || loadingEarlier || !historyHasMore) return;
    const requestId = ++historyRequestRef.current;
    setLoadingEarlier(true);
    try {
      const page = await api.getSession(sessionId, beforeId);
      if (requestId !== historyRequestRef.current || activeSessionRef.current !== sessionId) return;
      const hasOlderPage = page.has_more && page.next_before_created_at !== null && page.next_before_id !== null;
      setMessages((current) => [...page.messages, ...current]);
      setHistoryHasMore(hasOlderPage);
      setHistoryCursor(page.has_more && page.next_before_created_at !== null && page.next_before_id !== null
        ? { beforeCreatedAt: page.next_before_created_at, beforeId: page.next_before_id }
        : null);
    } catch {
      if (requestId === historyRequestRef.current) setError("Earlier messages could not be loaded.");
    } finally {
      if (requestId === historyRequestRef.current) setLoadingEarlier(false);
    }
  };

  const flushTokens = (request: ActiveRequest) => {
    window.clearTimeout(request.flushTimer);
    request.flushTimer = undefined;
    const text = request.pendingText;
    request.pendingText = "";
    if (text) setMessages((current) => patchAnswer(current, (answer) => ({ content: answer.content + text })));
  };

  /** The first token shows at once; the ones that follow within a few milliseconds share one update. */
  const pushToken = (request: ActiveRequest, text: string) => {
    request.pendingText += text;
    if (request.flushTimer !== undefined) return;
    flushTokens(request);
    request.flushTimer = window.setTimeout(() => {
      request.flushTimer = undefined;
      if (request.pendingText && activeRequestRef.current === request) pushToken(request, "");
    }, TOKEN_FLUSH_MS);
  };

  const handleEvent = (request: ActiveRequest, event: StreamEvent) => {
    if (activeRequestRef.current !== request || request.sessionId !== activeSessionRef.current) return;
    if (event.type === "token") { pushToken(request, String(event.data.text ?? "")); return; }
    flushTokens(request);
    if (event.type === "route") {
      const data = event.data as unknown as RouteData;
      setRoute(data);
      setMessages((current) => patchAnswer(current, () => ({ route_data: data })));
      // The backend starts a new conversation when this one was deleted elsewhere; follow it.
      if (data.session_id && data.session_id !== request.sessionId) {
        request.sessionId = data.session_id;
        activeSessionRef.current = data.session_id;
        setActiveSessionId(data.session_id);
      }
    }
    if (event.type === "status") setStreamPhase(STREAM_PHASE_LABELS[String(event.data.state ?? "")] ?? null);
    if (event.type === "replace") {
      const text = String(event.data.text ?? "");
      setMessages((current) => patchAnswer(current, () => ({ content: text })));
    }
    if (event.type === "validation") {
      const data = event.data as unknown as ValidationData;
      setValidation(data);
      setMessages((current) => patchAnswer(current, () => ({ validation_data: data, validation_status: data.status })));
    }
    if (event.type === "metrics") {
      const data = event.data as unknown as MetricsData;
      setMetrics(data);
      setMessages((current) => patchAnswer(current, () => ({ metrics_data: data, model: data.model, generation_latency_ms: data.generation_latency_ms })));
    }
    if (event.type === "error") {
      const data = event.data as { code?: string; message?: string };
      request.finished = true;
      setError(errorMessage(data.code, data.message ?? "The local request failed."));
      void refreshRuntime();
      setMessages((current) => closeUnfinishedTurn(current, request));
      setIsStreaming(false);
    }
    if (event.type === "done") {
      request.finished = true;
      setMessages((current) => patchAnswer(current, (answer) => ({ transient: false, route: answer.route_data?.expert ?? answer.route })));
      setContextMeshRefreshKey((current) => current + 1);
    }
  };

  const sendMessage = async (text: string, selectedMode: Mode, regenerate = false) => {
    const trimmed = text.trim();
    if (!trimmed || isStreaming || sessionLoading) return;
    setError(null); setRoute(undefined); setValidation(undefined); setMetrics(undefined); setIsStreaming(true); setStreamPhase("Routing your request…");
    if (!regenerate) setInput("");
    const promptIndex = regenerate ? messages.lastIndexOf(latestUserMessage(messages)!) : messages.length;
    const request: ActiveRequest = {
      id: ++requestSequenceRef.current,
      sessionId: activeSessionRef.current,
      controller: null,
      replaced: messages.slice(promptIndex + 1),
      finished: false,
      pendingText: "",
      flushTimer: undefined,
    };
    activeRequestRef.current = request;
    const answer: ChatMessage = { id: `a-${Date.now()}`, role: "assistant", content: "", transient: true };
    if (regenerate) setMessages([...messages.slice(0, promptIndex + 1), answer]);
    else setMessages((current) => [...current, { id: `u-${Date.now()}`, role: "user", content: trimmed }, answer]);
    try {
      if (!request.sessionId) {
        const created = await api.createSession(selectedMode);
        if (activeRequestRef.current !== request) return;
        request.sessionId = created.id;
        activeSessionRef.current = created.id;
        setActiveSessionId(created.id);
      }
      const controller = new AbortController(); request.controller = controller; abortRef.current = controller;
      await streamChat({ message: trimmed, mode: selectedMode, sessionId: request.sessionId ?? undefined, regenerate }, controller.signal, (event) => handleEvent(request, event));
      if (activeRequestRef.current === request && !request.finished) throw new Error("The connection closed before the answer was finished.");
      if (activeRequestRef.current === request) await refreshSessions();
    } catch (caught) {
      if (activeRequestRef.current === request && (caught as Error).name !== "AbortError") {
        flushTokens(request);
        // A browser reports an unreachable server only as "Failed to fetch".
        setError(caught instanceof TypeError ? "The CodeMesh backend did not answer. Check that it is running, then try again." : (caught as Error).message || "The local request failed.");
        void refreshRuntime();
        setMessages((current) => closeUnfinishedTurn(current, request));
      }
    } finally {
      if (activeRequestRef.current === request) { activeRequestRef.current = null; abortRef.current = null; setIsStreaming(false); }
    }
  };

  const stop = () => {
    const request = activeRequestRef.current;
    activeRequestRef.current = null;
    abortRef.current = null;
    request?.controller?.abort();
    setIsStreaming(false);
    if (request) {
      flushTokens(request);
      setMessages((current) => closeUnfinishedTurn(current, request));
    }
  };
  /** Answer the newest prompt of the conversation on screen again, with the currently selected mode. */
  const regenerate = () => { const prompt = latestUserMessage(messages); if (prompt) void sendMessage(prompt.content, mode, true); };
  /** Pick a cut-off answer up again with the specialist that was writing it. */
  const continueAnswer = () => {
    const route = latestAssistantMessage(messages)?.route;
    void sendMessage(CONTINUE_PROMPT, route === "conversation" || route === "stem" || route === "coding" ? route : mode);
  };
  const promptCard = (prompt: string, promptMode: Mode) => { setMode(promptMode); void sendMessage(prompt, promptMode); };
  const openTelemetry = (tab: DrawerTab = "overview") => { setTelemetryTab(tab); setTelemetryOpen(true); };

  return <div className="app-shell">
    <Sidebar sessions={sessions} activeId={activeSessionId} open={sidebarOpen} status={runtime} onNew={newChat} onSelect={(id) => void selectSession(id)} onDelete={(id) => void deleteSession(id)} onClose={() => setSidebarOpen(false)} onTelemetry={() => openTelemetry()} onContextMesh={() => setContextMeshOpen(true)} meshMemoryCount={contextMesh.data ? contextMesh.data.memory.facts.length + contextMesh.data.memory.decisions.length + contextMesh.data.memory.constraints.length + contextMesh.data.memory.preferences.length + contextMesh.data.memory.open_tasks.length + (contextMesh.data.memory.current_goal ? 1 : 0) : sessionContext ? sessionContext.memory.facts.length + sessionContext.memory.decisions.length + sessionContext.memory.constraints.length + sessionContext.memory.preferences.length + sessionContext.memory.open_tasks.length + (sessionContext.memory.current_goal ? 1 : 0) : undefined} meshRecentCount={contextMesh.data?.recent_context.count ?? (sessionContext ? sessionContext.recent_context_turns * 2 : undefined)} />
    {sidebarOpen && <button type="button" className="sidebar-backdrop" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />}
    <div className="main-pane"><Header mode={mode} status={runtime} theme={theme} themePreference={themePreference} onToggleTheme={toggleTheme} onUseSystemTheme={useSystemTheme} onMenu={() => setSidebarOpen(true)} onTelemetry={() => openTelemetry()} /><ChatView phase={streamPhase} status={runtime} onChooseModels={() => openTelemetry("models")} sessionId={activeSessionId} routerModel={modelConfiguration?.assignments.router ?? null} messages={messages} input={input} mode={mode} isStreaming={isStreaming} sessionLoading={sessionLoading} error={error} hasEarlierMessages={historyHasMore} loadingEarlier={loadingEarlier} onLoadEarlier={() => void loadEarlier()} onInput={setInput} onModeChange={setMode} onSend={() => void sendMessage(input, mode)} onStop={stop} onPrompt={promptCard} onRegenerate={regenerate} onContinue={continueAnswer} /></div>
    <TelemetryDrawer open={telemetryOpen} initialTab={telemetryTab} system={system} route={route} metrics={metrics} modelConfiguration={modelConfiguration} modelError={modelError} modelsLoading={modelsLoading} savingModelRole={savingModelRole} resettingModels={resettingModels} onRefreshModels={() => void refreshModels()} onAssignModel={(role, model) => void assignModel(role, model)} onResetModels={() => void resetModels()} contextSettings={contextSettings} contextSettingsError={contextSettingsError} contextSettingsLoading={contextSettingsLoading} savingContextKey={savingContextKey} resettingContext={resettingContext} onRefreshContextSettings={() => void refreshContextSettings()} onToggleContextSetting={(key, value) => void toggleContextSetting(key, value)} onResetContextSettings={() => void resetContextSettings()} sessionId={activeSessionId} sessionContext={sessionContext} contextError={contextError} contextLoading={contextLoading} onRefreshContext={() => void refreshContext()} onClose={() => setTelemetryOpen(false)} />
    {contextMeshOpen && <Suspense fallback={null}><ContextMeshOverlay data={contextMesh.data} loading={contextMesh.loading} error={contextMesh.error} onClose={() => setContextMeshOpen(false)} onRetry={() => void contextMesh.refresh()} /></Suspense>}
  </div>;
}
