import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ChatMessage } from "../../api/types";
import { ChatView } from "./ChatView";

const latest: ChatMessage = { id: 101, role: "user", content: "Latest message" };
const older: ChatMessage = { id: 51, role: "user", content: "Earlier message" };

describe("ChatView history pagination", () => {
  it("keeps the current content at the same viewport position when older messages prepend", () => {
    const onLoadEarlier = vi.fn();
    const props = {
      sessionId: "session-1",
      routerModel: null,
      messages: [latest],
      input: "",
      mode: "auto" as const,
      isStreaming: false,
      sessionLoading: false,
      error: null,
      hasEarlierMessages: true,
      loadingEarlier: false,
      onLoadEarlier,
      onInput: vi.fn(),
      onModeChange: vi.fn(),
      onSend: vi.fn(),
      onStop: vi.fn(),
      onPrompt: vi.fn(),
      onRegenerate: vi.fn(),
      onContinue: vi.fn(),
    };
    const { rerender } = render(<ChatView {...props} />);
    const scroller = document.querySelector<HTMLElement>(".chat-scroll")!;
    let scrollHeight = 500;
    Object.defineProperty(scroller, "scrollHeight", { configurable: true, get: () => scrollHeight });
    Object.defineProperty(scroller, "clientHeight", { configurable: true, get: () => 300 });
    scroller.scrollTop = 100;
    fireEvent.scroll(scroller);

    fireEvent.click(screen.getByRole("button", { name: "Load earlier messages" }));
    expect(onLoadEarlier).toHaveBeenCalledOnce();
    scrollHeight = 700;
    rerender(<ChatView {...props} messages={[older, latest]} hasEarlierMessages={false} />);

    expect(scroller.scrollTop).toBe(300);
    expect(screen.queryByRole("button", { name: "Load earlier messages" })).not.toBeInTheDocument();
  });
});
