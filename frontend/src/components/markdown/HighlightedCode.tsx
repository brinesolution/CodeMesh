import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneDark, oneLight } from "react-syntax-highlighter/dist/esm/styles/prism";

interface Props { language: string; value: string; }

/** Loaded lazily by MarkdownRenderer so the heavy Prism bundle stays out of the initial payload. */
export default function HighlightedCode({ language, value }: Props) {
  const syntaxTheme = document.documentElement.dataset.theme === "light" ? oneLight : oneDark;
  return (
    <SyntaxHighlighter language={language || "text"} style={syntaxTheme} customStyle={{ background: "transparent" }}>
      {value}
    </SyntaxHighlighter>
  );
}
