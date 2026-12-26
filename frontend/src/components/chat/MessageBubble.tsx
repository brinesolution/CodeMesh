import { AlertTriangle, Bot, Check, Clipboard, CornerDownRight, RefreshCw, User } from "lucide-react";
import { memo, useState } from "react";

import type { ChatMessage, ValidationData } from "../../api/types";
import { expertDisplayLabel, modelDisplayLabel } from "../../lib/format";
import { metricsDataFromMessage, routeDataFromMessage, validationDataFromMessage } from "../../lib/routing";
import { MarkdownRenderer } from "../markdown/MarkdownRenderer";
import { RoutingTrace } from "../routing/RoutingTrace";

interface Props {
  message: ChatMessage;
  routerModel?: string | null;
  onRegenerate?: () => void;
  onContinue?: () => void;
}

const INCOMPLETE_NOTICE: Record<string, string> = {
  truncated: "This answer reached the length limit and stopped early.",
  interrupted: "This answer was stopped before it was finished.",
};

function AnswerNotice({ validation, onContinue }: { validation?: ValidationData; onContinue?: () => void }) {
  if (!validation) return null;
  const incomplete = INCOMPLETE_NOTICE[validation.status];
  if (!incomplete && validation.status !== "invalid") return null;
  return (
    <div className="answer-notice" role="note">
      <AlertTriangle size={14} />
      <span>{incomplete ?? `An automatic check found a possible mistake. ${validation.detail ?? ""}`.trim()}</span>
      {incomplete && onContinue && <button type="button" className="tool-button" onClick={onContinue}><CornerDownRight size={13} />Continue</button>}
    </div>
  );
}

/** One message. Memoized: a chat re-renders with every streamed token, its finished messages should not. */
export const MessageBubble = memo(function MessageBubble({ message, routerModel, onRegenerate, onContinue }: Props) {
  const [copied, setCopied] = useState(false);
  const isAssistant = message.role === "assistant";
  const route = message.route_data ?? routeDataFromMessage(message, "auto", undefined, undefined, routerModel);
  const metrics = message.metrics_data ?? metricsDataFromMessage(message);
  const validation = message.validation_data ?? validationDataFromMessage(message);
  const modelLabel = isAssistant ? modelDisplayLabel(message.model ?? route?.expert_model) : null;
  const expertLabel = isAssistant ? expertDisplayLabel(message.route) ?? route?.expert_name : null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch { /* The browser refused clipboard access; leave the button unchanged. */ }
  };

  return (
    <article className={`message ${message.role}`}>
      <div className="message-avatar" aria-hidden="true">{isAssistant ? <Bot size={15} /> : <User size={15} />}</div>
      <div className="message-body">
        <div className="message-meta"><strong>{isAssistant ? "CodeMesh" : "You"}</strong>{isAssistant && (expertLabel || modelLabel) && <span className="message-model">{expertLabel}{expertLabel && modelLabel ? " · " : ""}{modelLabel}</span>}</div>
        <div className="message-text">
          {!isAssistant ? <p>{message.content}</p>
            : message.content ? <MarkdownRenderer content={message.content} />
            : <span className="typing-dots" aria-hidden="true"><i /><i /><i /></span>}
        </div>
        {isAssistant && !message.transient && (
          <>
            <AnswerNotice validation={validation} onContinue={onContinue} />
            <div className="message-actions">
              <button type="button" onClick={() => void copy()}>{copied ? <Check size={13} /> : <Clipboard size={13} />}{copied ? "Copied" : "Copy"}</button>
              {onRegenerate && <button type="button" onClick={onRegenerate}><RefreshCw size={13} />Regenerate</button>}
            </div>
            <RoutingTrace route={route} validation={validation} modelSwitchLatency={metrics?.model_switch_latency_ms} generationLatency={metrics?.generation_latency_ms} />
          </>
        )}
      </div>
    </article>
  );
});
