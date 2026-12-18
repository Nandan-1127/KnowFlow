import { ApiError } from "@/lib/api/client";

/** A 422 from PATCH /datasets lists each bad label with loc ["body","questions",i,field,j]. The client keeps the raw list in `detail`. */
export function describeLabelErrors(error) {
  const detail = error instanceof ApiError ? error.detail : null;
  const items = detail && Array.isArray(detail.detail) ? detail.detail : Array.isArray(detail) ? detail : [];
  const lines = items
    .map((item) => {
      const loc = Array.isArray(item?.loc) ? item.loc : [];
      const at = loc.indexOf("questions");
      if (at === -1 || typeof loc[at + 1] !== "number" || !item.msg) return item?.msg || "";
      const field = loc[at + 2] ? String(loc[at + 2]).replace("relevant_", "") : "question";
      const position = typeof loc[at + 3] === "number" ? ` #${loc[at + 3] + 1}` : "";
      return `Question ${loc[at + 1] + 1}, ${field}${position}: ${item.msg}`;
    })
    .filter(Boolean);
  return lines.length ? lines : [error instanceof Error ? error.message : "Could not save the questions."];
}
