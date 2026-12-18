import { cn } from "@/lib/utils";

export default function StatCard({ label, value, hint, icon: Icon, className }) {
  return (
    <div className={cn("kf-panel kf-rise p-4", className)}>
      <div className="flex items-start justify-between gap-3">
        <div className="kf-label">{label}</div>
        {Icon ? (
          <span className="flex h-7 w-7 items-center justify-center rounded-md border border-border bg-muted/50 text-muted-foreground">
            <Icon className="h-3.5 w-3.5" strokeWidth={1.7} />
          </span>
        ) : null}
      </div>
      <div className="mt-3 font-heading text-[1.75rem] font-semibold leading-none tracking-tight text-foreground">
        {value}
      </div>
      {hint ? <div className="mt-2 text-[11.5px] leading-snug text-muted-foreground">{hint}</div> : null}
    </div>
  );
}