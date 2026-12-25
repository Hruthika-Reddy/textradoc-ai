import { cn } from "@/lib/utils";

export function Logo({ className, withText = true }: { className?: string; withText?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-semibold tracking-tight", className)}>
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <rect width="32" height="32" rx="8" className="fill-primary" />
        {/* "T" for TextraDoc, with a dot like a cited passage. */}
        <path d="M9 9.5h14M16 9.5V23" fill="none" stroke="white" strokeWidth="2.75" strokeLinecap="round" />
        <circle cx="22" cy="21.5" r="2" fill="white" />
      </svg>
      {withText && <span>TextraDoc AI</span>}
    </span>
  );
}
