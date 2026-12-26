import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useFollowBottom } from "./useFollowBottom";

let resized: () => void = () => undefined;
let height = 0;

function Chat({ id }: { id: string }) {
  const { scrollRef, contentRef, onScroll, awayFromBottom, follow } = useFollowBottom(id);
  return <div ref={scrollRef} data-testid="scroller" onScroll={onScroll}><main ref={contentRef} />{awayFromBottom && <button onClick={follow}>Jump</button>}</div>;
}

function scroller(): HTMLElement {
  return screen.getByTestId("scroller");
}

/** The content gets a new height, as when code or maths finishes loading. */
function grow(to: number) {
  height = to;
  act(() => resized());
}

function scrollTo(top: number) {
  scroller().scrollTop = top;
  fireEvent.scroll(scroller());
}

describe("useFollowBottom", () => {
  beforeEach(() => {
    height = 1000;
    vi.stubGlobal("ResizeObserver", class { constructor(callback: () => void) { resized = callback; } observe() {} disconnect() {} });
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(() => height);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(400);
    return () => { vi.unstubAllGlobals(); vi.restoreAllMocks(); };
  });

  it("stays at the newest message while the content is still growing", () => {
    render(<Chat id="a" />);
    expect(scroller().scrollTop).toBe(1000);
    grow(3000);
    expect(scroller().scrollTop).toBe(3000);
    // The browser reports the old position after the content grew: that is not the reader scrolling.
    scrollTo(3000 - 400);
    grow(5000);
    fireEvent.scroll(scroller());
    expect(scroller().scrollTop).toBe(5000);
  });

  it("leaves a reader who scrolled up alone until they return", () => {
    render(<Chat id="a" />);
    scrollTo(600);
    scrollTo(200);
    expect(screen.getByRole("button", { name: "Jump" })).toBeInTheDocument();
    grow(2000);
    expect(scroller().scrollTop).toBe(200);

    fireEvent.click(screen.getByRole("button", { name: "Jump" }));
    expect(scroller().scrollTop).toBe(2000);
    expect(screen.queryByRole("button", { name: "Jump" })).not.toBeInTheDocument();
    grow(2500);
    expect(scroller().scrollTop).toBe(2500);
  });

  it("opens another chat at its newest message", () => {
    const { rerender } = render(<Chat id="a" />);
    scrollTo(600);
    scrollTo(0);
    rerender(<Chat id="b" />);
    expect(scroller().scrollTop).toBe(1000);
  });
});
