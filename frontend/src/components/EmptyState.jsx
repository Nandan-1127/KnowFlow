export default function EmptyState({ icon: Icon, title, description, action, className = "" }) {
  return (
    <div className={`flex flex-col items-center justify-center rounded-xl border border-dashed border-border px-6 py-12 text-center ${className}`}>
      {Icon ? (
        <span className="mb-4 flex h-11 w-11 items-center justify-center rounded-full border border-border bg-muted/50 text-muted-foreground">
          <Icon className="h-5 w-5" strokeWidth={1.6} />
        </span>
      ) : null}
      <h3 className="font-heading text-base font-semibold text-foreground">{title}</h3>
      {description ? (
        <p className="mt-1.5 max-w-sm text-[13px] leading-relaxed text-muted-foreground">{description}</p>
      ) : null}
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}