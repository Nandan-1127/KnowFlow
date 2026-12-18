import { useDocuments } from "@/lib/api/hooks";
import { filterLabels } from "@/lib/ragConfig";
import { Field } from "@/components/kf/Primitives";

const NONE = { document_ids: [], section: "", page_min: null, page_max: null };

/** Retrieval filters of one config (collapsed until used). The backend applies them before scoring. */
export default function FiltersField({ kbId, value, onChange }) {
  const documents = useDocuments(kbId);
  const filters = { ...NONE, ...(value || {}) };
  const selected = filters.document_ids;
  const items = documents.data || [];
  const missing = documents.data ? selected.filter((id) => !items.some((doc) => doc.id === id)) : [];
  const active = filterLabels(filters).length;
  const patch = (changes) => onChange({ ...filters, ...changes });
  const page = (text) => (text === "" ? null : Math.max(1, Math.floor(Number(text)) || 1));

  return (
    <details className="rounded-md border border-border px-2.5 py-2">
      <summary className="cursor-pointer text-[12px] font-medium text-foreground">
        Filters{active ? ` (${active} active)` : ""}
      </summary>
      <div className="mt-2 space-y-2">
        <fieldset>
          <legend className="text-[11px] text-muted-foreground">Documents (none ticked means all)</legend>
          <div className="mt-1 max-h-32 space-y-1 overflow-y-auto">
            {items.map((doc) => (
              <label key={doc.id} className="flex items-center gap-2 text-[11.5px] text-foreground">
                <input
                  type="checkbox"
                  checked={selected.includes(doc.id)}
                  onChange={(event) =>
                    patch({ document_ids: event.target.checked ? [...selected, doc.id] : selected.filter((id) => id !== doc.id) })
                  }
                />
                <span className="truncate">{doc.name}</span>
              </label>
            ))}
            {documents.isError ? <p className="text-[11px] text-destructive">Could not load the documents.</p> : null}
          </div>
        </fieldset>
        {missing.length ? (
          <p className="text-[11px] text-destructive">
            {missing.length} selected document(s) no longer exist.{" "}
            <button type="button" className="underline" onClick={() => patch({ document_ids: selected.filter((id) => !missing.includes(id)) })}>
              Remove them
            </button>
          </p>
        ) : null}
        <Field label="Section contains">
          <input className="kf-input" maxLength={200} value={filters.section} onChange={(event) => patch({ section: event.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Page from">
            <input type="number" min={1} className="kf-input" value={filters.page_min ?? ""} onChange={(event) => patch({ page_min: page(event.target.value) })} />
          </Field>
          <Field label="Page to">
            <input type="number" min={1} className="kf-input" value={filters.page_max ?? ""} onChange={(event) => patch({ page_max: page(event.target.value) })} />
          </Field>
        </div>
        {filters.page_min && filters.page_max && filters.page_min > filters.page_max ? (
          <p className="text-[11px] text-destructive">“Page from” is after “Page to”, so nothing will match.</p>
        ) : null}
        <p className="text-[10.5px] leading-relaxed text-muted-foreground">
          Text without page numbers counts as page 0. A Studio variant with its own chunking or embedding cannot filter by document.
        </p>
      </div>
    </details>
  );
}
