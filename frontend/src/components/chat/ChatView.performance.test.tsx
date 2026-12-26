import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ChatMessage } from "../../api/types";

const renders = vi.hoisted(() => ({ count: 0 }));
vi.mock("../markdown/MarkdownRenderer", () => ({ MarkdownRenderer: ({ content }: { content: string }) => { renders.count += 1; return <p>{content}</p>; } }));

import { ChatView } from "./ChatView";

describe("ChatView while an answer streams in", () => {
  it("re-renders only the answer being written", () => {
    const finished: ChatMessage[] = Array.from({ length: 100 }, (_, index) => ({ id: index, role: index % 2 ? "assistant" as const : "user" as const, content: `message ${index}` }));
    const view = (text: string) => <ChatView sessionId="s" routerModel="r" messages={[...finished, { id: "live", role: "assistant", content: text, transient: true }]} input="" mode="auto" isStreaming sessionLoading={false} error={null} hasEarlierMessages={false} loadingEarlier={false} onLoadEarlier={() => undefined} onInput={() => undefined} onModeChange={() => undefined} onSend={() => undefined} onStop={() => undefined} onPrompt={() => undefined} onRegenerate={() => undefined} onContinue={() => undefined} />;
    const { rerender } = render(view("a"));
    renders.count = 0;

    for (let token = 0; token < 20; token += 1) rerender(view("a".repeat(token + 2)));

    expect(renders.count).toBe(20); // it was 1,020 when every token re-rendered every message
  });
});
