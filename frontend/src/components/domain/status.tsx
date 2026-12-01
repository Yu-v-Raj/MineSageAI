"use client";

import { AlertCircle, CheckCircle2, CircleDashed, CircleSlash, Clock, Eye, Loader2, MinusCircle, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

type Tone = "pass" | "fail" | "warn" | "na" | "info" | "running";

const TONE: Record<Tone, string> = {
  pass: "bg-pass-bg text-pass border-pass/25",
  fail: "bg-fail-bg text-fail border-fail/25",
  warn: "bg-warn-bg text-warn border-warn/30",
  na: "bg-na-bg text-na border-na/20",
  info: "bg-secondary text-secondary-foreground border-border",
  running: "bg-accent text-accent-foreground border-teal/30",
};

const ICON: Record<Tone, React.ComponentType<{ className?: string }>> = {
  pass: CheckCircle2, fail: XCircle, warn: AlertCircle, na: MinusCircle, info: CircleDashed, running: Loader2,
};

export function Pill({ tone, children, icon = true, className }: { tone: Tone; children: React.ReactNode; icon?: boolean; className?: string }) {
  const Icon = ICON[tone];
  return (
    <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium", TONE[tone], className)}>
      {icon && <Icon className={cn("size-3", tone === "running" && "animate-spin")} />}
      {children}
    </span>
  );
}

const COMPLIANCE: Record<string, [Tone, string]> = {
  PASS: ["pass", "Pass"],
  FAIL: ["fail", "Fail"],
  INSUFFICIENT_INFORMATION: ["warn", "Insufficient info"],
  NOT_APPLICABLE: ["na", "Not applicable"],
  COMPLIANT: ["pass", "Compliant"],
  NON_COMPLIANT: ["fail", "Non-compliant"],
  INCOMPLETE: ["warn", "Incomplete evidence"],
};

export function ComplianceBadge({ status }: { status: string }) {
  const [tone, label] = COMPLIANCE[status] ?? ["info", status];
  return <Pill tone={tone}>{label}</Pill>;
}

const RUN: Record<string, [Tone, string]> = {
  queued: ["info", "Queued"], running: ["running", "Running"], completed: ["pass", "Completed"], failed: ["fail", "Failed"], cancelled: ["na", "Cancelled"],
};
export function RunBadge({ status }: { status: string }) {
  const [tone, label] = RUN[status] ?? ["info", status];
  return <Pill tone={tone}>{label}</Pill>;
}

const AGENT: Record<string, [Tone, string, React.ComponentType<{ className?: string }>?]> = {
  pending: ["info", "Pending", Clock], running: ["running", "Running"], completed: ["pass", "Completed"], failed: ["fail", "Failed"],
  awaiting_review: ["warn", "Awaiting human review", Eye], skipped: ["na", "Skipped", CircleSlash],
};
export function AgentBadge({ status }: { status: string }) {
  const [tone, label] = AGENT[status] ?? ["info", status];
  return <Pill tone={tone}>{label}</Pill>;
}

const PROCESSING: Record<string, [Tone, string]> = {
  uploaded: ["info", "Uploaded"], processing: ["running", "Processing"], processed: ["pass", "Processed"], failed: ["fail", "Failed"],
  ocr_required: ["warn", "OCR required"], pending: ["info", "Pending"], completed: ["pass", "Extracted"], skipped: ["na", "Skipped"],
};
export function ProcessingBadge({ status }: { status: string }) {
  const [tone, label] = PROCESSING[status] ?? ["info", status];
  return <Pill tone={tone}>{label}</Pill>;
}

const REVIEW: Record<string, [Tone, string]> = { pending: ["warn", "Pending review"], approved: ["pass", "Approved"], rejected: ["fail", "Rejected"] };
export function ReviewBadge({ status }: { status: string }) {
  const [tone, label] = REVIEW[status] ?? ["info", status];
  return <Pill tone={tone}>{label}</Pill>;
}

const OUTCOME: Record<string, [Tone, string]> = {
  RECOMMENDED: ["pass", "Recommended"], NO_ELIGIBLE_PLAN: ["fail", "No eligible plan"], INSUFFICIENT_COST_DATA: ["warn", "Insufficient cost data"],
};
export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="text-xs text-muted-foreground">—</span>;
  const [tone, label] = OUTCOME[outcome] ?? ["info", outcome];
  return <Pill tone={tone}>{label}</Pill>;
}
