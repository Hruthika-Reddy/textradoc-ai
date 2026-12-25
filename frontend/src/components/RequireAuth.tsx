import { Navigate, Outlet, useLocation } from "react-router";

import { FullPageSpinner } from "@/components/FullPageSpinner";
import { useCurrentUser } from "@/hooks/useAuth";

/** Renders child routes only for signed-in users. */
export function RequireAuth() {
  const { data: user, isLoading } = useCurrentUser();
  const location = useLocation();
  if (isLoading) return <FullPageSpinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

/**
 * Sends signed-in users away from the login/register pages. This also runs the moment someone
 * signs in there, so it must honour the page they came from (an invitation link, for example).
 */
export function RedirectIfAuthed() {
  const { data: user, isLoading } = useCurrentUser();
  const from = (useLocation().state as { from?: string } | null)?.from;
  if (isLoading) return <FullPageSpinner />;
  if (user) return <Navigate to={from ?? "/app"} replace />;
  return <Outlet />;
}
