import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2Icon } from "lucide-react";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { workspaceApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { WORKSPACES_KEY } from "@/hooks/useWorkspace";
import type { Workspace } from "@/types/api";

/** Mount it only while open, so it always starts from the current name. */
export function RenameWorkspaceDialog({ workspace, onClose }: { workspace: Workspace; onClose: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(workspace.name);
  const rename = useMutation({
    mutationFn: () => workspaceApi.update(workspace.id, { name: name.trim() }),
    onSuccess: async (updated) => {
      await client.invalidateQueries({ queryKey: WORKSPACES_KEY });
      toast.success(`Renamed to “${updated.name}”.`);
      onClose();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const ready = Boolean(name.trim()) && name.trim() !== workspace.name && !rename.isPending;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready) rename.mutate();
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Rename workspace</DialogTitle>
          <DialogDescription>Everyone in this workspace will see the new name.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ws-rename">Name</Label>
            <Input
              id="ws-rename"
              value={name}
              maxLength={120}
              autoFocus
              onFocus={(e) => e.target.select()}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!ready}>
              {rename.isPending && <Loader2Icon className="animate-spin" />} Rename
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
