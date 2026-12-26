import { createEvent, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Composer } from "./Composer";

function renderComposer(overrides: Partial<Parameters<typeof Composer>[0]> = {}) {
  const props = { value: "question", mode: "auto" as const, isStreaming: false, onChange: vi.fn(), onModeChange: vi.fn(), onSend: vi.fn(), onStop: vi.fn(), ...overrides };
  render(<Composer {...props} />);
  return { props, field: screen.getByRole("textbox", { name: "Message" }) };
}

describe("Composer", () => {
  it("sends on Enter, not on Shift+Enter", () => {
    const { props, field } = renderComposer();
    fireEvent.keyDown(field, { key: "Enter", shiftKey: true });
    expect(props.onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(field, { key: "Enter" });
    expect(props.onSend).toHaveBeenCalledOnce();
  });

  it("does not send while an input method is still composing a word", () => {
    const { props, field } = renderComposer();
    const event = createEvent.keyDown(field, { key: "Enter", isComposing: true });
    fireEvent(field, event);
    expect(props.onSend).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it("does not send a second question while an answer is being written; Escape stops it", () => {
    const { props, field } = renderComposer({ isStreaming: true });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(props.onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(field, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(props.onStop).toHaveBeenCalledTimes(2);
  });

  it("lets the user pick who answers", () => {
    const { props } = renderComposer({ mode: "stem" });
    expect(screen.getAllByRole("radio").map((radio) => (radio as HTMLInputElement).value)).toEqual(["auto", "conversation", "stem", "coding"]);
    expect(screen.getByRole("radio", { name: "Math & Science" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Coding" }));
    expect(props.onModeChange).toHaveBeenCalledExactlyOnceWith("coding");
  });

  it("has nothing to send when the field is blank", () => {
    renderComposer({ value: "   " });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });
});
