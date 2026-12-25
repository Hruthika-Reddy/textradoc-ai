import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2Icon, LogOutIcon, MailIcon, Trash2Icon, UserPlusIcon, XIcon } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { workspaceApi } from "@/api/endpoints";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentWorkspace, WORKSPACES_KEY } from "@/hooks/useWorkspace";
import { formatRelative } from "@/lib/utils";
import type { Member, Role } from "@/types/api";

import { ROLE_HINTS, ROLES } from "./roles";

const membersKey = (ws: string) => ["members", ws] as const;
const invitationsKey = (ws: string) => ["invitations", ws] as const;

export default function WorkspacePage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const isOwner = workspace?.role === "owner";
  return (
    <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Workspace</h1>
        <p className="text-sm text-muted-foreground">Invite people to {workspace?.name ?? "this workspace"} and manage its members and settings.</p>
      </div>
      {isOwner && workspace && <DetailsCard key={`${workspace.id}:${workspace.name}`} workspaceId={workspaceId} name={workspace.name} description={workspace.description ?? ""} />}
      <MembersCard workspaceId={workspaceId} isOwner={isOwner} />
      {isOwner && <InvitationsCard workspaceId={workspaceId} />}
      <DangerZone workspaceId={workspaceId} isOwner={isOwner} name={workspace?.name ?? ""} />
    </div>
  );
}

function DetailsCard({ workspaceId, name: initialName, description: initialDescription }: { workspaceId: string; name: string; description: string }) {
  const client = useQueryClient();
  const [name, setName] = useState(initialName);
  const [description, setDescription] = useState(initialDescription);
  const save = useMutation({
    mutationFn: () => workspaceApi.update(workspaceId, { name: name.trim(), description: description.trim() }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: WORKSPACES_KEY });
      toast.success("Workspace saved.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const dirty = name.trim() !== initialName || description.trim() !== initialDescription;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Details</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim() && dirty) save.mutate();
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="ws-edit-name">Name</Label>
            <Input id="ws-edit-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ws-edit-description">Description</Label>
            <Textarea id="ws-edit-description" value={description} maxLength={1000} rows={2} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <Button type="submit" disabled={!name.trim() || !dirty || save.isPending}>
            {save.isPending && <Loader2Icon className="animate-spin" />} Save
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function MembersCard({ workspaceId, isOwner }: { workspaceId: string; isOwner: boolean }) {
  const client = useQueryClient();
  const members = useQuery({ queryKey: membersKey(workspaceId), queryFn: () => workspaceApi.members(workspaceId) });
  const [toRemove, setToRemove] = useState<Member | null>(null);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: membersKey(workspaceId) });
    void client.invalidateQueries({ queryKey: invitationsKey(workspaceId) });
  };
  const changeRole = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) => workspaceApi.changeRole(workspaceId, userId, role),
    onSuccess: (member) => {
      refresh();
      toast.success(`${member.full_name} is now ${member.role === "owner" ? "an" : "a"} ${member.role}.`);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: (userId: string) => workspaceApi.removeMember(workspaceId, userId),
    onSuccess: () => {
      refresh();
      setToRemove(null);
      toast.success("Member removed.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members</CardTitle>
        <CardDescription>Owners manage the workspace and its members, editors add documents, viewers read and ask.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {isOwner && <InviteForm workspaceId={workspaceId} onDone={refresh} />}
        {members.isLoading ? (
          <div className="space-y-2">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : members.isError ? (
          <p className="text-sm text-destructive">{errorMessage(members.error)}</p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {members.data?.map((m) => (
              <li key={m.user_id} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
                <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/15 text-sm font-semibold text-primary">
                  {m.full_name.slice(0, 1).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1 text-sm">
                  <p className="truncate font-medium">
                    {m.full_name} {m.is_you && <span className="font-normal text-muted-foreground">(you)</span>}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {m.email} · joined {formatRelative(m.joined_at)}
                  </p>
                </div>
                {isOwner && !m.is_you ? (
                  <>
                    <Select
                      aria-label={`Role of ${m.full_name}`}
                      className="h-8 w-28"
                      value={m.role}
                      disabled={changeRole.isPending}
                      onChange={(e) => changeRole.mutate({ userId: m.user_id, role: e.target.value as Role })}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r[0]!.toUpperCase() + r.slice(1)}
                        </option>
                      ))}
                    </Select>
                    <Button variant="ghost" size="icon-sm" aria-label={`Remove ${m.full_name}`} onClick={() => setToRemove(m)}>
                      <XIcon />
                    </Button>
                  </>
                ) : (
                  <Badge variant={m.role === "owner" ? "default" : "secondary"} className="capitalize">
                    {m.role}
                  </Badge>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      <Dialog open={toRemove !== null} onOpenChange={(open) => !open && setToRemove(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove {toRemove?.full_name}?</DialogTitle>
            <DialogDescription>They lose access to this workspace's documents, chats and notes straight away.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setToRemove(null)}>
              Cancel
            </Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => toRemove && remove.mutate(toRemove.user_id)}>
              Remove
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

function InviteForm({ workspaceId, onDone }: { workspaceId: string; onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [link, setLink] = useState<{ url: string; to: string; sent: boolean } | null>(null);
  const invite = useMutation({
    mutationFn: () => workspaceApi.invite(workspaceId, email.trim(), role),
    onSuccess: (result) => {
      onDone();
      setEmail("");
      setLink(null);
      if (result.status === "added") {
        toast.success(`${result.member?.full_name ?? email} already had an account and was added.`);
      } else {
        const to = result.invitation?.email ?? email;
        setLink(result.invite_url ? { url: result.invite_url, to, sent: result.email_sent } : null);
        if (result.email_sent) toast.success(`Invitation emailed to ${to}.`);
        else toast.warning("Invitation created, but the email could not be sent. Share the link instead.");
      }
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (email.trim()) invite.mutate();
  };
  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
      <div className="min-w-56 flex-1 space-y-1.5">
        <Label htmlFor="invite-email">Invite by email</Label>
        <Input id="invite-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="invite-role">Role</Label>
        <Select id="invite-role" className="w-32" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {r[0]!.toUpperCase() + r.slice(1)}
            </option>
          ))}
        </Select>
      </div>
      <Button type="submit" disabled={!email.trim() || invite.isPending}>
        {invite.isPending ? <Loader2Icon className="animate-spin" /> : <UserPlusIcon />} Invite
      </Button>
      <p className="w-full text-xs text-muted-foreground">{ROLE_HINTS[role]}</p>
      {link && (
        <div className="w-full space-y-2 rounded-lg border bg-muted/40 p-3 text-sm">
          <p>
            {link.sent
              ? `Emailed to ${link.to}. You can also share this link yourself:`
              : `No email was sent. Share this link with ${link.to}:`}
          </p>
          <div className="flex gap-2">
            <Input readOnly aria-label="Invitation link" value={link.url} onFocus={(e) => e.target.select()} />
            <Button
              type="button"
              variant="outline"
              onClick={() => void navigator.clipboard.writeText(link.url).then(() => toast.success("Link copied."))}
            >
              Copy
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            It works once, only for that email address, and is not shown again.
          </p>
        </div>
      )}
    </form>
  );
}

function InvitationsCard({ workspaceId }: { workspaceId: string }) {
  const client = useQueryClient();
  const invitations = useQuery({ queryKey: invitationsKey(workspaceId), queryFn: () => workspaceApi.invitations(workspaceId) });
  const revoke = useMutation({
    mutationFn: (id: string) => workspaceApi.revokeInvitation(workspaceId, id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: invitationsKey(workspaceId) });
      toast.success("Invitation revoked.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  if (!invitations.data?.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Pending invitations</CardTitle>
        <CardDescription>People without an account yet. The invitation link works once and expires.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y rounded-lg border">
          {invitations.data.map((inv) => (
            <li key={inv.id} className="flex items-center gap-3 px-3 py-2.5 text-sm">
              <MailIcon className="size-4 text-muted-foreground" />
              <span className="min-w-0 flex-1 truncate">{inv.email}</span>
              <Badge variant="secondary" className="capitalize">
                {inv.role}
              </Badge>
              <span className="hidden text-xs text-muted-foreground sm:inline">expires {formatRelative(inv.expires_at)}</span>
              <Button variant="ghost" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(inv.id)}>
                Revoke
              </Button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function DangerZone({ workspaceId, isOwner, name }: { workspaceId: string; isOwner: boolean; name: string }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState<"leave" | "delete" | null>(null);
  const [typed, setTyped] = useState("");
  const done = (message: string) => {
    void client.invalidateQueries({ queryKey: WORKSPACES_KEY });
    toast.success(message);
    setConfirm(null);
    navigate("/app", { replace: true });
  };
  const leave = useMutation({
    mutationFn: async () => {
      const members = await workspaceApi.members(workspaceId);
      const me = members.find((m) => m.is_you);
      if (!me) throw new Error("You are not a member of this workspace.");
      await workspaceApi.removeMember(workspaceId, me.user_id);
    },
    onSuccess: () => done(`You left ${name}.`),
    onError: (error) => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: () => workspaceApi.remove(workspaceId),
    onSuccess: () => done(`Deleted ${name}.`),
    onError: (error) => toast.error(errorMessage(error)),
  });

  return (
    <Card className="border-destructive/30">
      <CardHeader>
        <CardTitle>Leave or delete</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => setConfirm("leave")}>
          <LogOutIcon /> Leave workspace
        </Button>
        {isOwner && (
          <Button variant="destructive" onClick={() => setConfirm("delete")}>
            <Trash2Icon /> Delete workspace
          </Button>
        )}
      </CardContent>
      <Dialog
        open={confirm !== null}
        onOpenChange={(open) => {
          if (!open) {
            setConfirm(null);
            setTyped("");
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{confirm === "delete" ? `Delete ${name}?` : `Leave ${name}?`}</DialogTitle>
            <DialogDescription>
              {confirm === "delete"
                ? "Every member loses access to its documents, chats and notes. Type the workspace name to confirm."
                : "You will need a new invitation to come back."}
            </DialogDescription>
          </DialogHeader>
          {confirm === "delete" && <Input aria-label="Workspace name" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={name} />}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            {confirm === "delete" ? (
              <Button variant="destructive" disabled={typed !== name || remove.isPending} onClick={() => remove.mutate()}>
                Delete
              </Button>
            ) : (
              <Button variant="destructive" disabled={leave.isPending} onClick={() => leave.mutate()}>
                Leave
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
