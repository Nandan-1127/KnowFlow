import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatDate } from "@/lib/format";

const KEYS = [
  { key: "precision_at_k", label: "P@K" },
  { key: "recall_at_k", label: "R@K" },
  { key: "map", label: "MAP" },
  { key: "mrr", label: "MRR" },
  { key: "ndcg_at_k", label: "NDCG" },
];

export default function RunComparison({ runs }) {
  if (!runs?.length) return null;

  const [current, previous] = runs;
  if (!previous) {
    return (
      <p className="rounded-lg border border-dashed border-border p-3 text-[11.5px] text-muted-foreground">
        Run the same dataset with a different configuration to unlock the side-by-side comparison.
      </p>
    );
  }

  const data = KEYS.map((key) => ({
    metric: key.label,
    current: Number(current.metrics?.[key.key]) || 0,
    previous: Number(previous.metrics?.[key.key]) || 0,
  }));

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-heading text-[13px] font-semibold text-foreground">Latest vs previous run</h3>
        <div className="flex flex-wrap gap-2 font-mono text-[9.5px] text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-primary" /> current · {formatDate(current.created_date)}
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-1.5 w-1.5 rounded-full bg-chart-4" /> previous · {formatDate(previous.created_date)}
          </span>
        </div>
      </div>
      <div className="h-[190px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -22 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
            <XAxis dataKey="metric" tick={{ fontSize: 10 }} stroke="hsl(var(--muted-foreground))" />
            <YAxis domain={[0, 1]} tick={{ fontSize: 10 }} stroke="hsl(var(--muted-foreground))" />
            <Tooltip
              contentStyle={{
                fontSize: 11,
                borderRadius: 8,
                border: "1px solid hsl(var(--border))",
                background: "hsl(var(--card))",
              }}
            />
            <Legend wrapperStyle={{ fontSize: 10 }} />
            <Bar dataKey="current" name="current" fill="hsl(var(--primary))" radius={[3, 3, 0, 0]} />
            <Bar dataKey="previous" name="previous" fill="hsl(var(--chart-4))" radius={[3, 3, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}