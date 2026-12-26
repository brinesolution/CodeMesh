import { Braces, MessageCircle, Sigma, Split, type LucideIcon } from "lucide-react";

import type { Mode } from "../api/types";

/** How each answering mode looks everywhere. Its colour comes from `data-expert` in tokens.css. */
export const EXPERTS: Record<Mode, { label: string; icon: LucideIcon; hint: string }> = {
  auto: { label: "Auto", icon: Split, hint: "The router picks the expert for each question" },
  conversation: { label: "Conversation", icon: MessageCircle, hint: "Explaining, planning and writing" },
  stem: { label: "Math & Science", icon: Sigma, hint: "Calculations, physics and formulas" },
  coding: { label: "Coding", icon: Braces, hint: "Writing and fixing code" },
};

export const MODES: readonly Mode[] = ["auto", "conversation", "stem", "coding"];

export function asMode(value: string | null | undefined): Mode {
  return value != null && Object.hasOwn(EXPERTS, value) ? (value as Mode) : "auto";
}
