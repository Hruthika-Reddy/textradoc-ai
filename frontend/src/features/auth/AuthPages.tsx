import { useMutation } from "@tanstack/react-query";
import { CheckCircle2Icon, Loader2Icon } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { authApi } from "@/api/endpoints";
import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useLogin } from "@/hooks/useAuth";

import { passwordProblem } from "./password";

function AuthLayout({ title, description, children, footer }: {
  title: string;
  description: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="flex min-h-full flex-col bg-gradient-to-b from-primary/5 to-background">
      <header className="flex items-center justify-between px-6 py-4">
        <Link to="/" aria-label="Home">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main className="flex flex-1 items-start justify-center px-4 pt-8 pb-16 sm:pt-16">
        <Card className="w-full max-w-sm">
          <CardHeader>
            <CardTitle className="text-xl">{title}</CardTitle>
            <CardDescription>{description}</CardDescription>
          </CardHeader>
          <CardContent>
            {children}
            {footer && <div className="mt-6 text-center text-sm text-muted-foreground">{footer}</div>}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}

function Field({ id, label, error, ...props }: React.InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: ReactNode;
  error?: string | null;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-error` : undefined} {...props} />
      {error && (
        <p id={`${id}-error`} className="text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
      {message}
    </p>
  );
}

function Submit({ pending, children }: { pending: boolean; children: ReactNode }) {
  return (
    <Button type="submit" className="w-full" disabled={pending}>
      {pending && <Loader2Icon className="animate-spin" />}
      {children}
    </Button>
  );
}

export function LoginPage() {
  const login = useLogin();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate({ email, password }, { onSuccess: () => navigate(from ?? "/app", { replace: true }) });
  };

  return (
    <AuthLayout
      title="Welcome back"
      description="Sign in to your TextraDoc workspace."
      footer={
        <>
          No account?{" "}
          <Link to="/register" state={location.state} className="font-medium text-primary hover:underline">
            Create one
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <FormError message={login.error ? errorMessage(login.error) : null} />
        <Field id="email" label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field
          id="password"
          label={
            <span className="flex w-full justify-between">
              Password
              <Link to="/forgot-password" className="font-normal text-primary hover:underline">
                Forgot?
              </Link>
            </span>
          }
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Submit pending={login.isPending}>Sign in</Submit>
      </form>
    </AuthLayout>
  );
}

export function RegisterPage() {
  const login = useLogin();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [touched, setTouched] = useState(false);
  const register = useMutation({
    mutationFn: async () => {
      await authApi.register(fullName.trim(), email, password);
      await login.mutateAsync({ email, password });
    },
    onSuccess: () => {
      toast.success("Account created. Your first workspace is ready: upload a document to get started.");
      navigate(from ?? "/app", { replace: true });
    },
  });
  const problem = passwordProblem(password);

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    setTouched(true);
    if (!problem && fullName.trim()) register.mutate();
  };

  return (
    <AuthLayout
      title="Create your account"
      description="Upload documents and ask questions with cited answers."
      footer={
        <>
          Already registered?{" "}
          <Link to="/login" state={location.state} className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <FormError message={register.error ? errorMessage(register.error) : null} />
        <Field
          id="name"
          label="Full name"
          autoComplete="name"
          required
          autoFocus
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          error={touched && !fullName.trim() ? "Enter your name." : null}
        />
        <Field id="email" label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field
          id="password"
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={touched ? problem : null}
        />
        <p className="text-xs text-muted-foreground">At least 8 characters, with a letter and a digit.</p>
        <Submit pending={register.isPending}>Create account</Submit>
      </form>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const request = useMutation({ mutationFn: () => authApi.requestReset(email) });
  return (
    <AuthLayout
      title="Reset your password"
      description="We'll email you a link to choose a new password."
      footer={
        <Link to="/login" className="font-medium text-primary hover:underline">
          Back to sign in
        </Link>
      }
    >
      {request.isSuccess ? (
        <div className="flex flex-col items-center gap-2 text-center text-sm">
          <CheckCircle2Icon className="size-8 text-success" />
          <p>If an account exists for {email}, a reset link is on its way.</p>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            request.mutate();
          }}
        >
          <FormError message={request.error ? errorMessage(request.error) : null} />
          <Field id="email" label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          <Submit pending={request.isPending}>Send reset link</Submit>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [touched, setTouched] = useState(false);
  const reset = useMutation({
    mutationFn: () => authApi.confirmReset(token, password),
    onSuccess: () => {
      toast.success("Password updated. Sign in with your new password.");
      navigate("/login", { replace: true });
    },
  });
  const problem = passwordProblem(password);
  const mismatch = confirm !== password ? "Passwords do not match." : null;

  return (
    <AuthLayout title="Choose a new password" description="Signing in again will be required on all devices.">
      {!token ? (
        <FormError message="This reset link is missing its token. Request a new one." />
      ) : (
        <form
          className="space-y-4"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setTouched(true);
            if (!problem && !mismatch) reset.mutate();
          }}
        >
          <FormError message={reset.error ? errorMessage(reset.error) : null} />
          <Field id="password" label="New password" type="password" autoComplete="new-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} error={touched ? problem : null} />
          <Field id="confirm" label="Confirm password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={touched ? mismatch : null} />
          <Submit pending={reset.isPending}>Update password</Submit>
        </form>
      )}
    </AuthLayout>
  );
}
