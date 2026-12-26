import { Monitor, Moon, Sun } from "lucide-react";

import type { ThemePreference } from "../../theme";

interface Props { preference: ThemePreference; onChange: (next: ThemePreference) => void; }

const CHOICES = [
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "Same as system", icon: Monitor },
  { value: "dark", label: "Dark", icon: Moon },
] as const;

export function ThemeSwitch({ preference, onChange }: Props) {
  return (
    <div className="theme-switch" role="radiogroup" aria-label="Theme">
      {CHOICES.map(({ value, label, icon: Icon }) => (
        <label key={value} title={label}>
          <input type="radio" className="visually-hidden" name="theme" value={value} checked={preference === value} onChange={() => onChange(value)} aria-label={label} />
          <Icon size={15} aria-hidden="true" />
        </label>
      ))}
    </div>
  );
}
