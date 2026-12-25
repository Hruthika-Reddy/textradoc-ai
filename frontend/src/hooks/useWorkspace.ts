import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";

import { workspaceApi } from "@/api/endpoints";
import type { Workspace } from "@/types/api";

export const WORKSPACES_KEY = ["workspaces"] as const;

export function useWorkspaces() {
  return useQuery({ queryKey: WORKSPACES_KEY, queryFn: workspaceApi.list, staleTime: 60_000 });
}

/** The workspace named in the URL (/w/:workspaceId/...). */
export function useCurrentWorkspace(): { workspaceId: string; workspace: Workspace | undefined } {
  const { workspaceId = "" } = useParams();
  const { data } = useWorkspaces();
  return { workspaceId, workspace: data?.find((w) => w.id === workspaceId) };
}

/** Editors and owners may upload, delete and reprocess. */
export function canEdit(workspace: Workspace | undefined): boolean {
  return workspace?.role === "owner" || workspace?.role === "editor";
}
