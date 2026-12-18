import { StatusPill } from "@/components/kf/Primitives";
import { cn } from "@/lib/utils";

export default function WorkflowTrace({ nodes = [] }) {
  if (!nodes.length) {
    return <p className="text-[11.5px] text-muted-foreground">No workflow nodes were recorded for this run.</p>;
  }

  return (
    <ol className="space-y-0">
      {nodes.map((node, index) => {
        const status = node.status === "error" ? "failed" : node.status === "skipped" ? "queued" : "ok";
        // Retry nodes keep the legacy id suffix (retrieve_retry_1 ...): that is how a retry is recorded per node.
        const retry = /_retry_(\d+)$/.exec(String(node.id || ""));
        return (
          <li key={`${node.id}-${index}`} className="relative flex gap-3 pb-3 last:pb-0">
            <div className="flex flex-col items-center">
              <span
                className={cn(
                  "mt-1 h-2 w-2 shrink-0 rounded-full",
                  node.status === "error"
                    ? "bg-red-500"
                    : node.status === "skipped"
                      ? "bg-muted-foreground/40"
                      : "bg-emerald-500"
                )}
              />
              {index < nodes.length - 1 ? <span className="mt-1 w-px flex-1 bg-border" /> : null}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-start justify-between gap-2">
                <span className="text-[12px] font-medium leading-tight text-foreground">{node.label}</span>
                <span className="shrink-0 font-mono text-[10px] text-muted-foreground">{node.duration_ms || 0}ms</span>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                <StatusPill status={status} />
                {node.status === "skipped" ? <span className="font-mono text-[9.5px] text-muted-foreground">skipped</span> : null}
                {retry ? <span className="font-mono text-[9.5px] text-amber-700">retry {retry[1]}</span> : null}
                <span className="font-mono text-[9.5px] text-muted-foreground">{node.id}</span>
                {node.transition ? (
                  <span className="font-mono text-[9.5px] text-primary/80">→ {node.transition}</span>
                ) : null}
              </div>
              {node.detail ? (
                <p className={cn("mt-1 text-[10.5px] leading-relaxed", node.status === "error" ? "text-red-700" : "text-muted-foreground")}>
                  {node.detail}
                </p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}