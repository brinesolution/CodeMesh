import { useLayoutEffect, useRef } from "react";
import { AlertTriangle, ArrowDown, RefreshCw } from "lucide-react";

import type { ChatMessage, Mode } from "../../api/types";
import { useFollowBottom } from "../../lib/useFollowBottom";
import type { RuntimeStatus } from "../../lib/useRuntimeStatus";
import { useStableCallback } from "../../lib/useStableCallback";
import { Composer } from "../composer/Composer";
import { EmptyState } from "./EmptyState";
import { MessageBubble } from "./MessageBubble";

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
  onPrompt: (prompt: string) => void;
  onRegenerate: () => void;
  onContinue: () => void;
}

export function ChatView({ phase, status, onChooseModels, sessionId, routerModel, messages, input, mode, isStreaming, sessionLoading, error, hasEarlierMessages, loadingEarlier, onLoadEarlier, onInput, onModeChange, onSend, onStop, onPrompt, onRegenerate, onContinue }: Props) {
  // Stable identities, so a new token re-renders the answer being written and not the whole chat.
  const regenerate = useStableCallback(onRegenerate);
  const continueAnswer = useStableCallback(onContinue);
  const { scrollRef, contentRef, onScroll, awayFromBottom, follow, release, stick } = useFollowBottom(sessionId);
  const prependAnchorRef = useRef<{ height: number; top: number; count: number; firstMessageId: ChatMessage["id"] | undefined } | null>(null);
  const lastMessage = messages[messages.length - 1];

  // A question that was just sent belongs on screen, wherever the reader was.
  useLayoutEffect(() => { if (isStreaming) follow(); }, [follow, isStreaming]);
  useLayoutEffect(stick, [stick, lastMessage?.id, lastMessage?.content]);

  useLayoutEffect(() => {
    const anchor = prependAnchorRef.current;
    const element = scrollRef.current;
    if (!anchor || !element) return;
    if (messages.length > anchor.count && messages[0]?.id !== anchor.firstMessageId) {
      element.scrollTop = anchor.top + (element.scrollHeight - anchor.height);
      prependAnchorRef.current = null;
    } else if (!loadingEarlier && messages[0]?.id === anchor.firstMessageId) prependAnchorRef.current = null;
  }, [loadingEarlier, messages, scrollRef]);

  const loadEarlier = () => {
    const element = scrollRef.current;
    if (element) prependAnchorRef.current = { height: element.scrollHeight, top: element.scrollTop, count: messages.length, firstMessageId: messages[0]?.id };
    release();
    onLoadEarlier();
  };

  // A stopped or failed request (or a reload in the middle of one) leaves the prompt unanswered.
  const unanswered = !isStreaming && !sessionLoading && lastMessage?.role === "user";
  const progress = sessionLoading ? "Loading conversation…" : isStreaming ? phase : null;
  return (
    <>
      <div ref={scrollRef} className="chat-scroll" onScroll={onScroll}>
        <main ref={contentRef} className="chat-content">
          {hasEarlierMessages && <div className="history-pagination"><button type="button" className="button" onClick={loadEarlier} disabled={loadingEarlier} aria-busy={loadingEarlier}>{loadingEarlier ? "Loading earlier messages…" : "Load earlier messages"}</button></div>}
          {messages.length === 0 && !sessionLoading && <EmptyState onPrompt={onPrompt} />}
          {messages.map((message, index) => {
            const latestAnswer = !isStreaming && message.role === "assistant" && index === messages.length - 1;
            return <MessageBubble key={message.id} message={message} routerModel={routerModel} onRegenerate={latestAnswer ? regenerate : undefined} onContinue={latestAnswer ? continueAnswer : undefined} />;
          })}
          {unanswered && <div className="unanswered"><span>This message has no answer yet.</span><button type="button" className="button" onClick={onRegenerate}><RefreshCw size={14} />Try again</button></div>}
        </main>
      </div>
      <div className="composer-wrap">
        {awayFromBottom && <button type="button" className="button jump-latest" onClick={follow}><ArrowDown size={15} />Jump to latest</button>}
        <div className="chat-content">
          {status?.problem && <div className="notice" role="status"><AlertTriangle size={15} aria-hidden="true" /><span>{status.problem}</span>{status.state === "models-missing" && onChooseModels && <button type="button" className="button" onClick={onChooseModels}>Choose models</button>}</div>}
          {error && <div className="notice error" role="alert"><AlertTriangle size={15} aria-hidden="true" /><span>{error}</span></div>}
          {progress && <p className="composer-status" role="status">{progress}</p>}
          <Composer value={input} mode={mode} isStreaming={isStreaming} disabled={sessionLoading} onChange={onInput} onModeChange={onModeChange} onSend={onSend} onStop={onStop} />
        </div>
      </div>
    </>
  );
}
