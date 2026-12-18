import { cn } from "@/lib/utils";

export function Chip({ children, tone = "default", className }) {
  const tones = {
    default: "border-border bg-muted/70 text-muted-foreground",
    primary: "border-primary/25 bg-primary/5 text-primary",
    success: "border-emerald-200 bg-emerald-50 text-emerald-700",
    warning: "border-amber-200 bg-amber-50 text-amber-700",
    danger: "border-red-200 bg-red-50 text-red-700",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider",
        tones[tone] || tones.default,
        className
      )}
    >
      {children}
    </span>
  );
}

export function StatusPill({ status }) {
  const map = {
    ready: "success",
    complete: "success",
    ok: "success",
    answered: "success",
    indexing: "warning",
    processing: "warning",
    queued: "default",
    warning: "warning",
    low_confidence: "warning",
    running: "warning",
    failed: "danger",
    error: "danger",
    empty: "default",
  };
  const tone = map[status] || "default";
  const dot = {
    success: "bg-emerald-500",
    warning: "bg-amber-500",
    danger: "bg-red-500",
    default: "bg-muted-foreground/60",
  }[tone];
  return (
    <Chip tone={tone}>
      <span className={cn("h-1.5 w-1.5 rounded-full", dot, tone === "warning" ? "kf-live-dot" : "")} />
      {String(status || "unknown").replace(/_/g, " ")}
    </Chip>
  );
}

export function ScoreBar({ value, max = 1, tone = "bg-primary", className }) {
  const pct = Math.max(2, Math.min(100, (Number(value) / max) * 100));
  return (
    <div className={cn("h-1 w-full overflow-hidden rounded-full bg-muted", className)}>
      <div className={cn("h-full rounded-full", tone)} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Field({ label, hint, children, className }) {
  return (
    <div className={className}>
      <label className="kf-label mb-1.5 block">{label}</label>
      {children}
      {hint ? <p className="mt-1 text-[11px] leading-snug text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint }) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={cn(
        "flex w-full items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left transition",
        checked ? "border-primary/40 bg-primary/5" : "border-border bg-card hover:bg-muted/50"
      )}
    >
      <span className="min-w-0">
        <span className="block text-[12.5px] font-medium text-foreground">{label}</span>
        {hint ? <span className="mt-0.5 block text-[11px] leading-snug text-muted-foreground">{hint}</span> : null}
      </span>
      <span
        className={cn(
          "relative h-4 w-7 shrink-0 rounded-full transition",
          checked ? "bg-primary" : "bg-muted-foreground/30"
        )}
      >
        <span
          className={cn(
            "absolute top-0.5 h-3 w-3 rounded-full bg-white shadow transition-all",
            checked ? "left-3.5" : "left-0.5"
          )}
        />
      </span>
    </button>
  );
}

export function Segmented({ options, value, onChange, className }) {
  return (
    <div className={cn("inline-flex flex-wrap gap-1 rounded-lg border border-border bg-muted/40 p-0.5", className)}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          className={cn(
            "rounded-md px-2.5 py-1 text-[11.5px] font-medium transition",
            value === option.value
              ? "bg-card text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground"
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function LatencyBreakdown({ timings }) {
  const rows = [
    { label: "retrieval", value: timings?.retrieval || 0, tone: "bg-primary" },
    { label: "rerank", value: timings?.rerank || 0, tone: "bg-chart-3" },
    { label: "generation", value: timings?.generation || 0, tone: "bg-chart-4" },
  ];
  const total = Math.max(1, timings?.total || rows.reduce((sum, row) => sum + row.value, 0));
  return (
    <div className="space-y-1.5">
      {rows.map((row) => (
        <div key={row.label} className="flex items-center gap-2">
          <span className="w-[70px] shrink-0 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
            {row.label}
          </span>
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
            <div className={cn("h-full rounded-full", row.tone)} style={{ width: `${(row.value / total) * 100}%` }} />
          </div>
          <span className="w-12 shrink-0 text-right font-mono text-[10px] text-muted-foreground">{row.value}ms</span>
        </div>
      ))}
    </div>
  );
}

export function KeyValue({ label, value }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1">
      <span className="kf-label shrink-0">{label}</span>
      <span className="truncate text-right font-mono text-[11px] text-foreground">{value}</span>
    </div>
  );
}