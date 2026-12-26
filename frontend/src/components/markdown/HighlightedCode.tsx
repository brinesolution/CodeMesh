import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneDark, oneLight } from "react-syntax-highlighter/dist/esm/styles/prism";

import { useDocumentTheme } from "../../theme";

// Both themes ship comments too faint to read on this background.
const LIGHT = { ...oneLight, comment: { ...oneLight.comment, color: "#5f6978" } };
const DARK = { ...oneDark, comment: { ...oneDark.comment, color: "#929ba8" } };

interface Props { language: string; value: string; }

/** Names local models use for a language that Prism knows under another one. */
const PRISM_NAMES: Record<string, string> = { "c++": "cpp", "c#": "csharp", "f#": "fsharp", "objective-c": "objectivec", shell: "bash", sh: "bash", ps1: "powershell", vue: "markup" };

/** Loaded lazily by MarkdownRenderer so the heavy Prism bundle stays out of the initial payload. */
export default function HighlightedCode({ language, value }: Props) {
  const theme = useDocumentTheme();
  const name = language.toLowerCase();
  return (
    <SyntaxHighlighter language={PRISM_NAMES[name] ?? (name || "text")} style={theme === "light" ? LIGHT : DARK} customStyle={{ background: "transparent" }}>
      {value}
    </SyntaxHighlighter>
  );
}
