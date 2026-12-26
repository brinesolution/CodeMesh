import { ArrowUp, Square } from "lucide-react";
import { useEffect, useLayoutEffect, useRef } from "react";

import type { Mode } from "../../api/types";
import { EXPERTS, MODES } from "../../lib/experts";

interface Props {
  value: string;
  mode: Mode;
  isStreaming: boolean;
  disabled?: boolean;
  onChange: (value: string) => void;
  onModeChange: (mode: Mode) => void;
  onSend: () => void;
  onStop: () => void;
}

export function Composer({ value, mode, isStreaming, disabled = false, onChange, onModeChange, onSend, onStop }: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);

  // Grows with the text; the stylesheet sets the limits.
  useLayoutEffect(() => {
    const field = ref.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight}px`;
  }, [value]);

  const onKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter that confirms a word in an input method (Hindi, Japanese, …) is not a send.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (!isStreaming) onSend(); }
    if (event.key === "Escape" && isStreaming) { event.preventDefault(); onStop(); }
  };

  return (
    <div className="composer">
      <textarea ref={ref} rows={1} value={value} onChange={(event) => onChange(event.target.value)} onKeyDown={onKeyDown} placeholder="Ask anything" aria-label="Message" aria-keyshortcuts="Enter" title="Enter sends, Shift+Enter starts a new line" disabled={disabled} />
      <div className="composer-footer">
        <div className="mode-picker" role="radiogroup" aria-label="Who answers">
          {MODES.map((item) => {
            const { label, icon: Icon, hint } = EXPERTS[item];
            return (
              <label key={item} data-expert={item} title={hint}>
                <input type="radio" className="visually-hidden" name="mode" value={item} checked={mode === item} disabled={disabled} onChange={() => onModeChange(item)} />
                <Icon size={15} aria-hidden="true" /><span>{label}</span>
              </label>
            );
          })}
        </div>
        {isStreaming
          ? <button type="button" className="button" onClick={onStop}><Square size={12} fill="currentColor" />Stop</button>
          : <button type="button" className="button primary" onClick={onSend} disabled={disabled || !value.trim()}><ArrowUp size={16} />Send</button>}
      </div>
    </div>
  );
}
