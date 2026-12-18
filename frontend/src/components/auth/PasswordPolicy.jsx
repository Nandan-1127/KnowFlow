import { Check, Circle, X } from "lucide-react";

// What the password rule asks for, ticked off as the user types.
export function PasswordRequirements({ id, rules }) {
  if (!rules.length) return null;
  return (
    <ul id={id} aria-label="Password requirements" className="space-y-1 pt-1 text-xs">
      {rules.map((rule) => (
        <li
          key={rule.code}
          className={`flex items-center gap-2 ${rule.met ? "text-foreground" : rule.exceeded ? "text-destructive" : "text-muted-foreground"}`}
        >
          {rule.met ? (
            <Check className="w-3.5 h-3.5 shrink-0 text-primary" aria-hidden="true" />
          ) : rule.exceeded ? (
            <X className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          ) : (
            <Circle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          )}
          {rule.label}
          <span className="sr-only">{rule.met ? "(done)" : rule.exceeded ? "(too long)" : "(missing)"}</span>
        </li>
      ))}
    </ul>
  );
}
