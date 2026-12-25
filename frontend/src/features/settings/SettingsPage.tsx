import { MonitorIcon, MoonIcon, SunIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useCurrentUser } from "@/hooks/useAuth";
import { speechSupported } from "@/lib/speech";
import { usePreferences } from "@/store/preferences";
import { useCurrentWorkspace } from "@/hooks/useWorkspace";
import { cn, formatRelative } from "@/lib/utils";
import { SHORTCUTS } from "@/lib/shortcuts";
import { type Theme, useThemeStore } from "@/store/theme";

const THEMES: { value: Theme; label: string; icon: typeof SunIcon }[] = [
  { value: "light", label: "Light", icon: SunIcon },
  { value: "dark", label: "Dark", icon: MoonIcon },
  { value: "system", label: "System", icon: MonitorIcon },
];

export default function SettingsPage() {
  const { theme, setTheme } = useThemeStore();
  const { data: user } = useCurrentUser();
  const { workspace } = useCurrentWorkspace();
  const prefs = usePreferences();

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-4 sm:p-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>

      <Card>
        <CardHeader>
          <CardTitle>Appearance</CardTitle>
          <CardDescription>Choose a theme, or follow your system setting.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {THEMES.map(({ value, label, icon: Icon }) => (
            <Button
              key={value}
              variant="outline"
              aria-pressed={theme === value}
              className={cn(theme === value && "border-primary bg-primary/10 text-primary")}
              onClick={() => setTheme(value)}
            >
              <Icon /> {label}
            </Button>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Voice</CardTitle>
          <CardDescription>
            Ask in any language, by typing or by voice: the answer comes back in the same language.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4 accent-primary"
              checked={prefs.readAloud}
              disabled={!speechSupported()}
              onChange={(e) => prefs.setReadAloud(e.target.checked)}
            />
            <span>
              Show a read-aloud button on answers
              <span className="block text-xs text-muted-foreground">
                {speechSupported()
                  ? "Uses your browser's built-in voices; nothing is sent to a server."
                  : "This browser does not support speech synthesis."}
              </span>
            </span>
          </label>
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4 accent-primary"
              checked={prefs.autoRead}
              disabled={!speechSupported()}
              onChange={(e) => prefs.setAutoRead(e.target.checked)}
            />
            <span>Read new answers aloud automatically</span>
          </label>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Model</CardTitle>
          <CardDescription>
            The server picks the model chain (primary with automatic fallback) from its configuration. Each answer
            shows the model that wrote it.
          </CardDescription>
        </CardHeader>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Account</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-sm">
            <dt className="text-muted-foreground">Name</dt>
            <dd>{user?.full_name}</dd>
            <dt className="text-muted-foreground">Email</dt>
            <dd>{user?.email}</dd>
            <dt className="text-muted-foreground">Member since</dt>
            <dd>{user && formatRelative(user.created_at)}</dd>
            <dt className="text-muted-foreground">Workspace</dt>
            <dd>
              {workspace?.name} <span className="text-muted-foreground capitalize">({workspace?.role})</span>
            </dd>
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Keyboard shortcuts</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="divide-y text-sm">
            {SHORTCUTS.map((s) => (
              <li key={s.action} className="flex items-center justify-between py-2">
                <span>{s.action}</span>
                <span className="flex gap-1">
                  {s.keys.map((k) => (
                    <kbd key={k} className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">
                      {k}
                    </kbd>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
