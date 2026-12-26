import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowDown, Braces, FlaskConical, MessageCircle, RefreshCw, Sparkles } from "lucide-react";

import type { ChatMessage, Mode } from "../../api/types";
import { MessageBubble } from "./MessageBubble";
import { Composer } from "../composer/Composer";
import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import { useStableCallback } from "../../lib/useStableCallback";

interface Props {
  phase?: string | null;
  status?: RuntimeStatus;
  onChooseModels?: () => void;
  sessionId: string | null;
  routerModel: string | null;
  messages: ChatMessage[];
  input: string;
  mode: Mode;
  isStreaming: boolean;
  sessionLoading: boolean;
  error: string | null;
  hasEarlierMessages: boolean;
  loadingEarlier: boolean;
  onLoadEarlier: () => void;
  onInput: (value: string) => void;
  onModeChange: (mode: Mode) => void;
  onSend: () => void;
  onStop: () => void;
  onPrompt: (prompt: string, mode: Mode) => void;
  onRegenerate: () => void;
  onContinue: () => void;
}

const prompts: Array<{ mode: Mode; title: string; description: string; prompt: string; icon: typeof MessageCircle }> = [
  { mode: "conversation", title: "Conversation", description: "Explain, summarize, and explore ideas.", prompt: "Explain cloud computing to a first-year engineering student.", icon: MessageCircle },
  { mode: "stem", title: "Math & Science", description: "Work through quantitative questions clearly.", prompt: "A 5 kg body experiences a force of 20 N. Find its acceleration.", icon: FlaskConical },
  { mode: "coding", title: "Coding", description: "Write, debug, and reason about software.", prompt: "Write merge sort in Java.", icon: Braces },
];

export function ChatView({ phase, status, onChooseModels, sessionId, routerModel, messages, input, mode, isStreaming, sessionLoading, error, hasEarlierMessages, loadingEarlier, onLoadEarlier, onInput, onModeChange, onSend, onStop, onPrompt, onRegenerate, onContinue }: Props) {
  // Stable identities, so a new token re-renders the answer being written and not the whole chat.
  const regenerate = useStableCallback(onRegenerate);
  const continueAnswer = useStableCallback(onContinue);
  const scrollRef = useRef<HTMLDivElement>(null);
  const shouldFollowRef = useRef(true);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);
  const prependAnchorRef = useRef<{ height: number; top: number; count: number; firstMessageId: ChatMessage["id"] | undefined } | null>(null);
  const lastMessage = messages[messages.length - 1];
  const lastMessageKey = `${lastMessage?.id ?? ""}:${lastMessage?.content ?? ""}`;

  const updateScrollState = () => {
    const element = scrollRef.current;
    if (!element) return;
    const distanceFromBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
    const nearBottom = distanceFromBottom <= 96;
    shouldFollowRef.current = nearBottom;
    setShowJumpToLatest(!nearBottom && element.scrollHeight > element.clientHeight);
  };

  const jumpToLatest = () => {
    const element = scrollRef.current;
    if (!element) return;
    shouldFollowRef.current = true;
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
    setShowJumpToLatest(false);
  };

  useEffect(() => {
    shouldFollowRef.current = true;
    setShowJumpToLatest(false);
  }, [sessionId]);

  useEffect(() => {
    if (!shouldFollowRef.current) return;
    const frame = window.requestAnimationFrame(() => {
      const element = scrollRef.current;
      if (!element || !shouldFollowRef.current) return;
      element.scrollTop = element.scrollHeight;
      setShowJumpToLatest(false);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [lastMessageKey, isStreaming, sessionId]);

  useLayoutEffect(() => {
    const anchor = prependAnchorRef.current;
    const element = scrollRef.current;
    if (!anchor || !element) return;
    if (messages.length > anchor.count && messages[0]?.id !== anchor.firstMessageId) {
      element.scrollTop = anchor.top + (element.scrollHeight - anchor.height);
      prependAnchorRef.current = null;
    } else if (!loadingEarlier && messages[0]?.id === anchor.firstMessageId) prependAnchorRef.current = null;
  }, [loadingEarlier, messages]);

  const loadEarlier = () => {
    const element = scrollRef.current;
    if (element) prependAnchorRef.current = { height: element.scrollHeight, top: element.scrollTop, count: messages.length, firstMessageId: messages[0]?.id };
    onLoadEarlier();
  };

  const showEmpty = messages.length === 0;
  // A stopped or failed request (or a reload in the middle of one) leaves the prompt unanswered.
  const unanswered = !isStreaming && !sessionLoading && lastMessage?.role === "user";
  return <>
    <div ref={scrollRef} className="chat-scroll" onScroll={updateScrollState}><main className="chat-content">
      {hasEarlierMessages && <div className="history-pagination"><button type="button" className="tool-button" onClick={loadEarlier} disabled={loadingEarlier} aria-busy={loadingEarlier}>{loadingEarlier ? "Loading earlier messages…" : "Load earlier messages"}</button></div>}
      {showEmpty ? <section className="empty-state"><div className="empty-kicker"><Sparkles size={13} style={{ verticalAlign: "-2px", marginRight: 6 }} />Local-first intelligence</div><h2>One workspace for <span>deeper work.</span></h2><p>CodeMesh routes each question to a focused local expert — keeping your work private while using the right model for the task.</p><div className="prompt-grid">{prompts.map(({ mode: promptMode, title, description, prompt, icon: Icon }) => <button type="button" key={promptMode} className="prompt-card" onClick={() => onPrompt(prompt, promptMode)}><span className="prompt-icon"><Icon size={16} /></span><h3>{title}</h3><p>{description}</p><span className="prompt-example">“{prompt}”</span></button>)}</div></section> : <div className="message-list">{messages.map((message, index) => {
          const latestAnswer = !isStreaming && message.role === "assistant" && index === messages.length - 1;
          return <MessageBubble key={message.id} message={message} routerModel={routerModel} onRegenerate={latestAnswer ? regenerate : undefined} onContinue={latestAnswer ? continueAnswer : undefined} />;
        })}
        {unanswered && <div className="unanswered"><span>This message has no answer yet.</span><button type="button" className="tool-button" onClick={onRegenerate}><RefreshCw size={13} />Try again</button></div>}
      </div>}
    </main></div>
    <div className="composer-wrap">
      {showJumpToLatest && <div className="composer-tools chat-content"><button type="button" className="jump-latest" onClick={jumpToLatest}><ArrowDown size={14} />Jump to latest</button></div>}
      {status?.problem && <div className="chat-content composer-alert"><div className="runtime-notice" role="status"><AlertTriangle size={14} /><span>{status.problem}</span>{status.state === "models-missing" && onChooseModels && <button type="button" className="tool-button" onClick={onChooseModels}>Choose models</button>}</div></div>}
      {error && <div className="chat-content composer-alert"><div className="alert" role="alert">{error}</div></div>}
      <div className="chat-content composer-content">{sessionLoading && <p className="session-loading-status" role="status">Loading conversation…</p>}{isStreaming && phase && <p className="session-loading-status" role="status" aria-live="polite">{phase}</p>}<Composer value={input} mode={mode} isStreaming={isStreaming} disabled={sessionLoading} onChange={onInput} onModeChange={onModeChange} onSend={onSend} onStop={onStop} /></div>
    </div>
  </>;
}
