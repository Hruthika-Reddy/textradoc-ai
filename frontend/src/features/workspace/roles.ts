import type { Role } from "@/types/api";

export const ROLES: Role[] = ["viewer", "editor", "owner"];

export const ROLE_HINTS: Record<Role, string> = {
  viewer: "Viewers can read documents, ask questions and see notes.",
  editor: "Editors can also add, reprocess and delete documents and pin answers.",
  owner: "Owners can also rename or delete the workspace and manage members.",
};

const RANK: Record<Role, number> = { viewer: 0, editor: 1, owner: 2 };

/** Whether ``role`` is at least ``minimum``. */
export function hasRole(role: Role | undefined, minimum: Role): boolean {
  return role !== undefined && RANK[role] >= RANK[minimum];
}
