import { cn } from "@/lib/utils";

/** Patch Pilot mark: a white git branch on a blue rounded square. */
export function PatchPilotMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" role="img" aria-label="Patch Pilot" className={cn("size-9 shrink-0", className)}>
      <rect width="32" height="32" rx="8" fill="#304BFF" />
      <g
        transform="translate(7.36 7.36) scale(0.72)"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M6 3v12" />
        <circle cx="18" cy="6" r="3" />
        <circle cx="6" cy="18" r="3" />
        <path d="M18 9a9 9 0 0 1-9 9" />
      </g>
    </svg>
  );
}

/** Mark plus wordmark, with an optional tagline under the name.
 *  The text follows the theme, so it reads on light and dark. */
export function PatchPilotLogo({ className, tagline }: { className?: string; tagline?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5", className)}>
      <PatchPilotMark />
      <span className="flex flex-col">
        <span className="text-lg leading-tight font-semibold tracking-tight">Patch Pilot</span>
        {tagline && <span className="text-muted-foreground text-xs font-normal">{tagline}</span>}
      </span>
    </span>
  );
}
