import { cn } from "@/lib/utils";

/** Unified diff with added/removed lines tinted. */
export function DiffView({ diff, className }: { diff: string; className?: string }) {
  const lines = diff.replace(/\n$/, "").split("\n");
  return (
    <pre
      className={cn(
        "bg-muted/40 max-h-[28rem] overflow-auto rounded-md border font-mono text-xs leading-5",
        className,
      )}
    >
      {lines.map((line, i) => {
        const kind = line.startsWith("+++") || line.startsWith("---")
          ? "file"
          : line.startsWith("@@")
            ? "hunk"
            : line.startsWith("+")
              ? "add"
              : line.startsWith("-")
                ? "del"
                : "ctx";
        return (
          <div
            key={i}
            className={cn(
              "flex px-3 whitespace-pre",
              kind === "add" && "bg-risk-low/10 text-risk-low",
              kind === "del" && "bg-risk-high/10 text-risk-high",
              kind === "hunk" && "text-sky-400",
              kind === "file" && "text-muted-foreground font-semibold",
            )}
          >
            <span className="text-muted-foreground/60 mr-3 w-8 shrink-0 text-right select-none">{i + 1}</span>
            <span>{line || " "}</span>
          </div>
        );
      })}
    </pre>
  );
}
