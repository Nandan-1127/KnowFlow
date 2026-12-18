import { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

export default function WorkspaceCreateDialog({ open, onOpenChange, onSubmit }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event) => {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    try {
      await onSubmit({ name: name.trim(), description: description.trim() });
      setName("");
      setDescription("");
    } catch (submitError) {
      setError(String(submitError?.message || submitError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="font-heading">New workspace</DialogTitle>
          <DialogDescription>
            Workspaces keep their own documents, conversations, experiments and evaluation results.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div>
            <label className="kf-label mb-1.5 block">Name</label>
            <input
              className="kf-input"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="AI & ML course notes"
              autoFocus
            />
          </div>
          <div>
            <label className="kf-label mb-1.5 block">Description</label>
            <input
              className="kf-input"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What will you experiment on here?"
            />
          </div>
          {error ? <p className="text-[12px] text-destructive">{error}</p> : null}
          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={busy || !name.trim()}>
              {busy ? "Creating…" : "Create workspace"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}