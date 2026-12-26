import type { Mode } from "../../api/types";
import { EXPERTS } from "../../lib/experts";

const STARTERS: ReadonlyArray<{ expert: Exclude<Mode, "auto">; prompts: string[] }> = [
  { expert: "conversation", prompts: [
    "Explain cloud computing to a first-year engineering student.",
    "Help me plan a study week with two exams.",
    "Rewrite this politely: send me the file today.",
  ] },
  { expert: "stem", prompts: [
    "A 5 kg body experiences a force of 20 N. Find its acceleration.",
    "Solve x² − 5x + 6 = 0 step by step.",
    "What is the probability of two sixes with two dice?",
  ] },
  { expert: "coding", prompts: [
    "Write merge sort in Java.",
    "Write a Python function that removes duplicates but keeps the order.",
    "Write an SQL query for the five newest orders of each customer.",
  ] },
];

export function EmptyState({ onPrompt }: { onPrompt: (prompt: string) => void }) {
  return (
    <section className="empty-state">
      <h2>What are you working on?</h2>
      <p>CodeMesh picks the expert that fits each question and runs it on this computer. You can also choose one yourself below.</p>
      <div className="starter-list">
        {STARTERS.map(({ expert, prompts }) => {
          const { label, icon: Icon } = EXPERTS[expert];
          return (
            <section key={expert} className="starter" data-expert={expert}>
              <h3><Icon size={16} aria-hidden="true" />{label}</h3>
              {prompts.map((prompt) => <button type="button" key={prompt} onClick={() => onPrompt(prompt)}>{prompt}</button>)}
            </section>
          );
        })}
      </div>
    </section>
  );
}
