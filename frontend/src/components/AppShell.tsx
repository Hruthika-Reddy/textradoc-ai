import {
  BookOpenIcon,
  CheckIcon,
  ChevronsUpDownIcon,
  ClipboardCheckIcon,
  MessageSquareIcon,
  HomeIcon,
  LogOutIcon,
  MenuIcon,
  PencilIcon,
  PinIcon,
  PlusIcon,
  SettingsIcon,
  SparklesIcon,
  TrendingUpIcon,
  UsersIcon,
} from "lucide-react";
import { Fragment, Suspense, useEffect, useState } from "react";
import {
  Navigate,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
  useParams,
} from "react-router";

import { ErrorBoundary } from "@/components/ErrorBoundary";
import { FullPageSpinner } from "@/components/FullPageSpinner";
import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { STUDY_SECTIONS } from "@/features/insights/sections";
import { CreateWorkspaceDialog } from "@/features/workspace/CreateWorkspaceDialog";
import { RenameWorkspaceDialog } from "@/features/workspace/RenameWorkspaceDialog";
import { useCurrentUser, useLogout } from "@/hooks/useAuth";
import { useDocumentEvents } from "@/hooks/useDocumentEvents";
import { useShortcut } from "@/hooks/useShortcut";
import { useWorkspaces } from "@/hooks/useWorkspace";
import { cn } from "@/lib/utils";
import { useWorkspaceStore } from "@/store/workspace";

const NAV = [
  { to: "dashboard", label: "Dashboard", icon: HomeIcon },
  { to: "documents", label: "Documents", icon: BookOpenIcon },
  { to: "chat", label: "Chat", icon: MessageSquareIcon },
  { to: "insights", label: "Insights", icon: SparklesIcon },
  { to: "practice", label: "Practice tests", icon: ClipboardCheckIcon },
  { to: "progress", label: "Progress", icon: TrendingUpIcon },
  { to: "notes", label: "Notes", icon: PinIcon },
  { to: "workspace", label: "Workspace", icon: UsersIcon },
  { to: "settings", label: "Settings", icon: SettingsIcon },
];

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { workspaceId = "" } = useParams();
  const { data: workspaces } = useWorkspaces();
  const { data: user } = useCurrentUser();
  const logout = useLogout();
  const navigate = useNavigate();
  const current = workspaces?.find((w) => w.id === workspaceId);
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState(false);

  return (
    <div className="flex h-full flex-col gap-4 p-3">
      <div className="px-2 pt-1">
        <Logo />
      </div>

      <div className="flex items-center gap-1">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="outline"
              className="h-auto min-w-0 flex-1 justify-between px-3 py-2"
            >
              <span className="flex min-w-0 flex-col items-start">
                <span className="text-xs text-muted-foreground">Workspace</span>
                <span className="max-w-full truncate">
                  {current?.name ?? <Skeleton className="h-4 w-28" />}
                </span>
              </span>
              <ChevronsUpDownIcon className="text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="w-60" align="start">
            <DropdownMenuLabel>Your workspaces</DropdownMenuLabel>
            {workspaces?.map((w) => (
              <DropdownMenuItem
                key={w.id}
                onSelect={() => {
                  navigate(`/w/${w.id}/dashboard`);
                  onNavigate?.();
                }}
              >
                <span className="flex-1 truncate">{w.name}</span>
                <span className="text-xs text-muted-foreground capitalize">
                  {w.role}
                </span>
                {w.id === workspaceId && <CheckIcon />}
              </DropdownMenuItem>
            ))}
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => setCreating(true)}>
              <PlusIcon /> New workspace
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        {current?.role === "owner" && (
          <Button
            variant="ghost"
            size="icon"
            aria-label="Rename workspace"
            title="Rename workspace"
            onClick={() => setRenaming(true)}
          >
            <PencilIcon />
          </Button>
        )}
      </div>
      {renaming && current && (
        <RenameWorkspaceDialog workspace={current} onClose={() => setRenaming(false)} />
      )}
      <CreateWorkspaceDialog
        open={creating}
        onOpenChange={(open) => {
          setCreating(open);
          if (!open) onNavigate?.();
        }}
      />

      <nav className="flex flex-col gap-1">
        {NAV.map(({ to, label, icon: Icon }) => (
          <Fragment key={to}>
            <NavLink
              to={`/w/${workspaceId}/${to}`}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground",
                  isActive && "bg-accent text-accent-foreground",
                )
              }
            >
              <Icon className="size-4" />
              {label}
            </NavLink>
            {to === "insights" && (
              <ul className="ml-5 flex flex-col gap-0.5 border-l pl-2" aria-label="Insights">
                {STUDY_SECTIONS.map((section) => (
                  <li key={section.slug}>
                    <NavLink
                      to={`/w/${workspaceId}/insights/${section.slug}`}
                      onClick={onNavigate}
                      className={({ isActive }) =>
                        cn(
                          "flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground",
                          isActive && "font-medium text-primary",
                        )
                      }
                    >
                      <section.icon className="size-3.5" />
                      {section.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            )}
          </Fragment>
        ))}
      </nav>

      <div className="mt-auto flex items-center gap-2 border-t pt-3">
        <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/15 text-sm font-semibold text-primary">
          {user?.full_name.slice(0, 1).toUpperCase()}
        </div>
        <div className="min-w-0 flex-1 text-sm">
          <p className="truncate font-medium">{user?.full_name}</p>
          <p className="truncate text-xs text-muted-foreground">
            {user?.email}
          </p>
        </div>
        <ThemeToggle />
        <Button
          variant="ghost"
          size="icon"
          aria-label="Sign out"
          onClick={() => logout.mutate()}
        >
          <LogOutIcon />
        </Button>
      </div>
    </div>
  );
}

/** Sidebar layout for every /w/:workspaceId page. */
export function AppShell() {
  const { workspaceId = "" } = useParams();
  // "/w/<workspace>/chat/<thread>" -> "chat"
  const section = useLocation().pathname.split("/")[3] ?? "";
  const { data: workspaces, isLoading } = useWorkspaces();
  const setLast = useWorkspaceStore((s) => s.setLastWorkspaceId);
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();
  const known = workspaces?.some((w) => w.id === workspaceId);

  useDocumentEvents(known ? workspaceId : null);
  useEffect(() => {
    if (known) setLast(workspaceId);
  }, [known, workspaceId, setLast]);
  useShortcut("k", () => navigate(`/w/${workspaceId}/chat?new=1`), {
    mod: true,
    allowInInputs: true,
  });

  if (!isLoading && workspaces && !known) return <Navigate to="/app" replace />;

  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r bg-card/40 lg:block">
        <Sidebar />
      </aside>
      <Dialog open={mobileOpen} onOpenChange={setMobileOpen}>
        <DialogContent side="left" className="p-0">
          <DialogTitle className="sr-only">Navigation</DialogTitle>
          <Sidebar onNavigate={() => setMobileOpen(false)} />
        </DialogContent>
      </Dialog>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center gap-2 border-b px-3 lg:hidden">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Open navigation"
            onClick={() => setMobileOpen(true)}
          >
            <MenuIcon />
          </Button>
          <Logo />
        </header>
        <main className="min-h-0 flex-1 overflow-auto">
          {/* Keyed by section (chat, documents, ...), not the full path: moving to
              another section clears an error shown here, while /chat -> /chat/:id
              (a new conversation) must not remount the page mid-answer. */}
          <ErrorBoundary key={section}>
            {/* A page that is still downloading shows a spinner here, not over the menu. */}
            <Suspense fallback={<FullPageSpinner />}>
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}

/** /app: open the last-used workspace, or the first one. */
export function WorkspaceRedirect() {
  const { data: workspaces, isLoading } = useWorkspaces();
  const last = useWorkspaceStore((s) => s.lastWorkspaceId);
  if (isLoading || !workspaces) return null;
  const target = workspaces.find((w) => w.id === last) ?? workspaces[0];
  if (!target)
    return (
      <p className="p-8 text-muted-foreground">
        You don&apos;t have any workspaces yet.
      </p>
    );
  return <Navigate to={`/w/${target.id}/dashboard`} replace />;
}
