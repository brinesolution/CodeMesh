import { Children, isValidElement, lazy, memo, Suspense, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import { Clipboard, Check } from "lucide-react";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";

const HighlightedCode = lazy(() => import("./HighlightedCode"));

interface Props { content: string; }

// A fence that is still being written has no end yet and runs to the end of the text.
const fencedCodePattern = /(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$))/g;

// Inline code, display math, an escaped dollar, real inline math, or any other dollar sign.
const dollarPattern = /(`+)[\s\S]*?\1(?!`)|\$\$[\s\S]*?\$\$|\\\$|\$(?=[^\s$])(?:\\.|[^$\\\n]|\n(?!\s*\n))*?(?<=\S)\$(?![\d$])|\$/g;

/** Keep "$5 and $10" as money. Same rule as Pandoc: the opening dollar has text right after it, the
 * closing one has text right before it and no digit after it. Every other dollar is a plain sign.
 */
function escapeCurrency(text: string) {
  return text.replace(dollarPattern, (match) => (match === "$" ? "\\$" : match));
}

/** Convert the bracket delimiters commonly emitted by local models to remark-math syntax.
 * Fenced code is kept untouched so examples containing LaTeX remain code.
 */
function normalizeMathDelimiters(content: string) {
  return content
    .split(fencedCodePattern)
    .map((part, index) => {
      if (index % 2 === 1) return part;
      return escapeCurrency(part)
        .replace(/^[ \t]*\$\$([^\n]+?)\$\$[ \t]*$/gm, (_, math: string) => `\n$$\n${math.trim()}\n$$\n`)
        .replace(/\\\[([\s\S]*?)\\\]/g, (_, math: string) => `\n\n$$\n${math.trim()}\n$$\n\n`)
        .replace(/\\\(([\s\S]*?)\\\)/g, (_, math: string) => `$${math.trim()}$`);
    })
    .join("");
}

function CodeBlock({ language, value }: { language: string; value: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch { /* The browser refused clipboard access; leave the button unchanged. */ }
  };
  return (
    <div className="code-block">
      <div className="code-header">
        <span>{language || "text"}</span>
        <button type="button" className="button quiet" onClick={() => void copy()} aria-label="Copy code">
          {copied ? <Check size={13} /> : <Clipboard size={13} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <Suspense fallback={<pre><code>{value}</code></pre>}>
        <HighlightedCode language={language} value={value} />
      </Suspense>
    </div>
  );
}

const components: Components = {
  // Every fenced block arrives as <pre><code>, with or without a language.
  pre({ children }) {
    const code = Children.toArray(children)[0];
    if (!isValidElement<{ className?: string; children?: ReactNode }>(code)) return <pre>{children}</pre>;
    const language = /language-(\S+)/.exec(code.props.className ?? "")?.[1] ?? "";
    return <CodeBlock language={language} value={String(code.props.children ?? "").replace(/\n$/, "")} />;
  },
  a({ children, node: _node, ...props }) { return <a {...props} target="_blank" rel="noreferrer noopener">{children}</a>; },
  // Loading an image would contact another server from a local-only app, so it stays a link.
  img({ src, alt }) { return src ? <a href={String(src)} target="_blank" rel="noreferrer noopener">Image: {alt || String(src)}</a> : <>{alt}</>; },
  table({ children }) { return <div className="table-scroll"><table>{children}</table></div>; },
};

const remarkPlugins = [remarkGfm, remarkMath];
const rehypePlugins: Parameters<typeof ReactMarkdown>[0]["rehypePlugins"] = [[rehypeKatex, { throwOnError: false, strict: false, errorColor: "currentColor" }]];

export const MarkdownRenderer = memo(function MarkdownRenderer({ content }: Props) {
  return (
    <ReactMarkdown remarkPlugins={remarkPlugins} rehypePlugins={rehypePlugins} skipHtml components={components}>
      {normalizeMathDelimiters(content)}
    </ReactMarkdown>
  );
});
