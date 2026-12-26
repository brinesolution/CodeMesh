import { act, render, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarkdownRenderer } from "./MarkdownRenderer";

describe("MarkdownRenderer money and dollars", () => {
  it.each([
    "It costs $5 and $10 per month.",
    "Between $5-$10, or US$5 and US$10.",
    "$5 + $3 = $8",
    "Set $HOME and $PATH first.",
    "Pay $1,200 now and $300 later",
  ])("shows %s as text", (content) => {
    const { container } = render(<MarkdownRenderer content={content} />);
    expect(container.querySelector(".katex")).not.toBeInTheDocument();
    expect(container.textContent?.trim()).toBe(content);
  });

  it("still renders maths next to money", () => {
    const { container } = render(<MarkdownRenderer content={"It costs $5 but $x + 1$ and \\( y \\) are maths."} />);
    expect(container.querySelectorAll(".katex")).toHaveLength(2);
    expect(container.textContent).toContain("It costs $5 but");
  });

  it("leaves dollars in code alone, even before the block is complete", () => {
    const { container } = render(<MarkdownRenderer content={"Use `$HOME` here.\n\n```bash\n$ npm install"} />);
    expect(container.textContent).toContain("$HOME");
    expect(container.querySelector(".code-block")).toHaveTextContent("$ npm install");
    expect(container.textContent).not.toContain("\\$");
  });

  it("shows a one-line $$ formula as a display formula", () => {
    const { container } = render(<MarkdownRenderer content={"Energy:\n$$E = mc^2$$\nDone."} />);
    expect(container.querySelector(".katex-display")).toBeInTheDocument();
  });
});

describe("MarkdownRenderer code and media", () => {
  it.each([["c++", "c++"], ["c#", "c#"], ["", "text"]])("labels a %s block and offers to copy it", (fence, label) => {
    const { container } = render(<MarkdownRenderer content={`\`\`\`${fence}\nint x = 1;\n\`\`\``} />);
    expect(container.querySelector(".code-header span")).toHaveTextContent(label);
    expect(container.querySelector(".code-header button")).toHaveAccessibleName("Copy code");
  });

  it("recolours code as soon as the theme changes", async () => {
    document.documentElement.dataset.theme = "dark";
    const { container } = render(<MarkdownRenderer content={"```python\nx = 1\n```"} />);
    await waitFor(() => expect(container.querySelector(".code-block .token")).toBeInTheDocument(), { timeout: 5000 });
    const colour = () => container.querySelector<HTMLElement>(".code-block pre")!.style.color;
    const dark = colour();
    act(() => { document.documentElement.dataset.theme = "light"; });
    await waitFor(() => expect(colour()).not.toBe(dark));
    delete document.documentElement.dataset.theme;
  });

  it("never loads a remote image", () => {
    const { container } = render(<MarkdownRenderer content={"![chart](https://example.com/track.png)"} />);
    expect(container.querySelector("img")).not.toBeInTheDocument();
    expect(container.querySelector("a")).toHaveTextContent("Image: chart");
  });
});

describe("MarkdownRenderer math", () => {
  it("renders inline and display LaTeX while preserving fenced code", () => {
    const { container } = render(
      <MarkdownRenderer
        content={'Inline $F = ma$ and a block:\n\n$$\n\\frac{20}{5} = 4\\ \\text{m/s}^2\n$$\n\n```latex\n$F = ma$\n```'}
      />,
    );

    expect(container.querySelectorAll(".katex")).toHaveLength(2);
    expect(container.querySelector(".katex-display")).toBeInTheDocument();
    expect(container.querySelector(".code-block code")).toHaveTextContent("$F = ma$");
    expect(container.querySelector(".code-block .katex")).not.toBeInTheDocument();
  });

  it("supports bracketed LaTeX delimiters emitted by some local models", () => {
    const { container } = render(<MarkdownRenderer content={String.raw`Inline \(x^2\) and block:

\[
e^{i\pi} + 1 = 0
\]`} />);

    expect(container.querySelectorAll(".katex")).toHaveLength(2);
    expect(container.querySelector(".katex-display")).toBeInTheDocument();
  });
});
