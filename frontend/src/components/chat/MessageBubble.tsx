import { AlertTriangle, Check, ChevronDown, Clipboard, CornerDownRight, RefreshCw } from "lucide-react";
import { memo, useId, useState } from "react";

import type { ChatMessage, ValidationData } from "../../api/types";
import { asMode, EXPERTS } from "../../lib/experts";
import { expertDisplayLabel, modelDisplayLabel } from "../../lib/format";
import { metricsDataFromMessage, routeDataFromMessage, validationDataFromMessage } from "../../lib/routing";
import { MarkdownRenderer } from "../markdown/MarkdownRenderer";
import { routeSummary, RoutingTrace } from "../routing/RoutingTrace";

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
    <div className="notice answer-notice" role="note">
      <AlertTriangle size={15} aria-hidden="true" />
      <span>{incomplete ?? `An automatic check found a possible mistake. ${validation.detail ?? ""}`.trim()}</span>
      {incomplete && onContinue && <button type="button" className="button" onClick={onContinue}><CornerDownRight size={14} />Continue</button>}
    </div>
  );
}

/** One message. Memoized: a chat re-renders with every streamed token, its finished messages should not. */
export const MessageBubble = memo(function MessageBubble({ message, routerModel, onRegenerate, onContinue }: Props) {
  return message.role === "assistant"
    ? <Answer message={message} routerModel={routerModel} onRegenerate={onRegenerate} onContinue={onContinue} />
    : <article className="message user" aria-label="You"><div className="message-text"><p>{message.content}</p></div></article>;
});

function Answer({ message, routerModel, onRegenerate, onContinue }: Props) {
  const [copied, setCopied] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();
  const route = message.route_data ?? routeDataFromMessage(message, "auto", undefined, undefined, routerModel);
  const metrics = message.metrics_data ?? metricsDataFromMessage(message);
  const validation = message.validation_data ?? validationDataFromMessage(message);
  const expert = asMode(message.route ?? route?.expert);
  const Icon = EXPERTS[expert].icon;
  const modelLabel = modelDisplayLabel(message.model ?? route?.expert_model);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch { /* The browser refused clipboard access; leave the button unchanged. */ }
  };

  return (
    <article className="message assistant" aria-label="Answer" data-expert={expert}>
      <div className="message-meta">
        <span className="expert-mark" aria-hidden="true"><Icon size={15} /></span>
        <strong>{expertDisplayLabel(message.route) ?? route?.expert_name ?? "CodeMesh"}</strong>
        {modelLabel && <span className="message-model">{modelLabel}</span>}
      </div>
      <div className="message-text prose">
        {message.content ? <MarkdownRenderer content={message.content} /> : <span className="typing-dots" aria-hidden="true"><i /><i /><i /></span>}
      </div>
      {!message.transient && (
        <>
          <AnswerNotice validation={validation} onContinue={onContinue} />
          <div className="message-actions">
            <button type="button" className="button quiet" onClick={() => void copy()}>{copied ? <Check size={14} /> : <Clipboard size={14} />}{copied ? "Copied" : "Copy"}</button>
            {onRegenerate && <button type="button" className="button quiet" onClick={onRegenerate}><RefreshCw size={14} />Regenerate</button>}
            {route && <button type="button" className="button quiet route-toggle" aria-expanded={detailsOpen} aria-controls={detailsId} onClick={() => setDetailsOpen((open) => !open)}>{routeSummary(route)}<ChevronDown size={14} /></button>}
          </div>
          {route && detailsOpen && <div id={detailsId}><RoutingTrace route={route} validation={validation} loadLatency={metrics?.model_switch_latency_ms} generationLatency={metrics?.generation_latency_ms} /></div>}
        </>
      )}
    </article>
  );
}
