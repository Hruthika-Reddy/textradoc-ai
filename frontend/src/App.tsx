import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";

import { AppShell, WorkspaceRedirect } from "@/components/AppShell";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { FullPageSpinner } from "@/components/FullPageSpinner";
import { RedirectIfAuthed, RequireAuth } from "@/components/RequireAuth";
import {
  ForgotPasswordPage,
  LoginPage,
  RegisterPage,
  ResetPasswordPage,
} from "@/features/auth/AuthPages";
import { LandingPage } from "@/pages/LandingPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

// Heavier pages (PDF viewer, markdown) load on demand.
const DashboardPage = lazy(() => import("@/features/dashboard/DashboardPage"));
const DocumentsPage = lazy(() => import("@/features/documents/DocumentsPage"));
const ChatPage = lazy(() => import("@/features/chat/ChatPage"));
const SettingsPage = lazy(() => import("@/features/settings/SettingsPage"));
const InsightsPage = lazy(() => import("@/features/insights/InsightsPage"));
const NotesPage = lazy(() => import("@/features/notes/NotesPage"));
const WorkspacePage = lazy(() => import("@/features/workspace/WorkspacePage"));
const InvitePage = lazy(() => import("@/features/workspace/InvitePage"));
const ChatPrintPage = lazy(() => import("@/features/chat/ChatPrintPage"));
const PracticePage = lazy(() => import("@/features/practice/PracticePage"));
const ProgressPage = lazy(() => import("@/features/progress/ProgressPage"));

export function App() {
  return (
    <ErrorBoundary fullPage>
      <Suspense fallback={<FullPageSpinner />}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route element={<RedirectIfAuthed />}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
          </Route>
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          <Route element={<RequireAuth />}>
            <Route path="/app" element={<WorkspaceRedirect />} />
            <Route path="/invite" element={<InvitePage />} />
            <Route
              path="/w/:workspaceId/chat/:threadId/print"
              element={<ChatPrintPage />}
            />
            <Route path="/w/:workspaceId" element={<AppShell />}>
              <Route index element={<Navigate to="dashboard" replace />} />
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="documents" element={<DocumentsPage />} />
              <Route path="chat/:threadId?" element={<ChatPage />} />
              <Route path="insights/:section?" element={<InsightsPage />} />
              <Route path="practice/:testId?" element={<PracticePage />} />
              <Route path="progress" element={<ProgressPage />} />
              <Route path="notes" element={<NotesPage />} />
              <Route path="workspace" element={<WorkspacePage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}
