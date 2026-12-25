import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2Icon, MailOpenIcon } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { invitationApi } from "@/api/endpoints";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useCurrentUser, useLogout } from "@/hooks/useAuth";
import { WORKSPACES_KEY } from "@/hooks/useWorkspace";
import { formatRelative } from "@/lib/utils";

/** /invite?token=... — shown after sign-in (RequireAuth sends people back here). */
export default function InvitePage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const navigate = useNavigate();
  const client = useQueryClient();
  const { data: user } = useCurrentUser();
  // Signing out sends RequireAuth to /login, which returns here after sign-in or registration.
  const logout = useLogout();
  const preview = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => invitationApi.preview(token),
    enabled: token.length >= 16,
    retry: false,
  });
  const accept = useMutation({
    mutationFn: () => invitationApi.accept(token),
    onSuccess: (workspace) => {
      void client.invalidateQueries({ queryKey: WORKSPACES_KEY });
      toast.success(`Welcome to ${workspace.name}.`);
      navigate(`/w/${workspace.id}/dashboard`, { replace: true });
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const wrongAccount = preview.data && user && preview.data.email !== user.email;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-6 bg-muted/30 p-4">
      <Logo />
      <Card className="w-full max-w-md">
        <CardHeader className="items-center text-center">
          <div className="mb-2 rounded-full bg-accent p-3 text-accent-foreground">
            <MailOpenIcon className="size-6" />
          </div>
          <CardTitle>Workspace invitation</CardTitle>
          {preview.data && (
            <CardDescription>
              You were invited to <strong className="text-foreground">{preview.data.workspace_name}</strong> as{" "}
              {preview.data.role === "owner" ? "an" : "a"} <strong className="text-foreground">{preview.data.role}</strong>.
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-4 text-center">
          {!token || token.length < 16 ? (
            <p className="text-sm text-destructive">This link is incomplete. Open the link from the email again.</p>
          ) : preview.isLoading ? (
            <Loader2Icon className="mx-auto size-6 animate-spin text-muted-foreground" />
          ) : preview.isError ? (
            <p className="text-sm text-destructive">{errorMessage(preview.error)}</p>
          ) : wrongAccount ? (
            <>
              <p className="text-sm text-muted-foreground">
                This invitation is for <strong>{preview.data.email}</strong>, but you are signed in as {user.email}.
              </p>
              <Button className="w-full" variant="outline" disabled={logout.isPending} onClick={() => logout.mutate()}>
                Sign out and use {preview.data.email}
              </Button>
            </>
          ) : (
            <>
              <Button className="w-full" disabled={accept.isPending} onClick={() => accept.mutate()}>
                {accept.isPending && <Loader2Icon className="animate-spin" />} Join workspace
              </Button>
              {preview.data && <p className="text-xs text-muted-foreground">The invitation expires {formatRelative(preview.data.expires_at)}.</p>}
            </>
          )}
          <Link to="/app" className="block text-sm text-muted-foreground underline-offset-4 hover:underline">
            Go to my workspaces
          </Link>
        </CardContent>
      </Card>
    </div>
  );
}
