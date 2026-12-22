import { ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { Risk } from "@/lib/api";
import { cn } from "@/lib/utils";

const STYLES: Record<Risk, string> = {
  low: "border-risk-low/40 bg-risk-low/10 text-risk-low",
  medium: "border-risk-medium/40 bg-risk-medium/10 text-risk-medium",
  high: "border-risk-high/40 bg-risk-high/10 text-risk-high",
};
const ICONS = { low: ShieldCheck, medium: ShieldQuestion, high: ShieldAlert };

export function RiskBadge({ risk, className }: { risk: Risk; className?: string }) {
  const Icon = ICONS[risk];
  return (
    <Badge variant="outline" className={cn(STYLES[risk], className)}>
      <Icon />
      {risk} risk
    </Badge>
  );
}
