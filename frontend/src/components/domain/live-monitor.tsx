"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Bot, BrainCircuit, Calculator, FileSearch, Gavel, Network, ScrollText } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { AgentBadge } from "@/components/domain/status";
import { api, eventStreamUrl } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type { AgentExecution, AgentStatus, Evaluation, WorkflowEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

export const AGENTS: { key: string; name: string; role: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "orchestrator", name: "Orchestrator", role: "Validates inputs, sequences agents, applies the compliance gate", icon: Network },
  { key: "regulatory_research", name: "Regulatory Research", role: "Loads approved, in-force provisions and detects conflicts", icon: ScrollText },
  { key: "document_analysis", name: "Document Analysis", role: "Extracts verified facts from each mining plan", icon: FileSearch },
  { key: "compliance_scrutiny", name: "Compliance Scrutiny", role: "Checks every plan against every applicable provision", icon: Gavel },
  { key: "technical_cost_evaluation", name: "Technical & Cost", role: "Normalises and compares costs of eligible plans", icon: Calculator },
  { key: "decision_recommendation", name: "Decision & Recommendation", role: "Selects and explains the best eligible plan", icon: BrainCircuit },
];
const STAGES = ["initialize", "regulatory_research", "document_analysis", "compliance_scrutiny", "compliance_gate", "technical_cost_evaluation", "decision_recommendation", "finalize"];

function aggregate(execs: AgentExecution[]): { status: AgentStatus; current?: AgentExecution } {
  if (!execs.length) return { status: "pending" };
  const running = execs.find((e) => e.status === "running");
  if (running) return { status: "running", current: running };
  const umbrella = execs.filter((e) => !e.plan_id);
  const last = (umbrella.length ? umbrella : execs)[(umbrella.length ? umbrella : execs).length - 1];
  if (execs.some((e) => e.status === "failed") && last.status !== "failed") return { status: "awaiting_review", current: last };
  return { status: last.status, current: last };
}

function AgentCard({ agent, execs, planNames, runId }: { agent: (typeof AGENTS)[number]; execs: AgentExecution[]; planNames: Record<string, string>; runId: string }) {
  const { status, current } = aggregate(execs);
  const first = execs[0];
  const done = execs.filter((e) => e.completed_at).at(-1);
  const Icon = agent.icon;
  return (
    <Card className={cn("gap-3 transition-shadow", status === "running" && "border-teal shadow-[0_0_0_3px] shadow-teal/15")}>
      <CardHeader className="pb-0">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className={cn("rounded-lg p-2", status === "running" ? "bg-accent text-accent-foreground" : "bg-muted text-muted-foreground")}>
              <Icon className="size-4" />
            </span>
            <div>
              <CardTitle className="text-sm">{agent.name}</CardTitle>
              <CardDescription className="text-xs">{agent.role}</CardDescription>
            </div>
          </div>
          <AgentBadge status={status} />
        </div>
      </CardHeader>
      <CardContent className="space-y-2 text-xs">
        <p className="min-h-8 text-foreground/90">{current ? (current.status === "running" ? current.task : current.error || current.summary || current.task) : "Waiting for upstream agents."}</p>
        <dl className="grid grid-cols-3 gap-2 text-muted-foreground">
          <div><dt>Started</dt><dd className="font-mono text-foreground">{first?.started_at ? new Date(first.started_at).toLocaleTimeString() : "—"}</dd></div>
          <div><dt>Finished</dt><dd className="font-mono text-foreground">{status !== "running" && done?.completed_at ? new Date(done.completed_at).toLocaleTimeString() : "—"}</dd></div>
          <div><dt>Runs</dt><dd className="font-mono text-foreground">{execs.length}</dd></div>
        </dl>
        {execs.length > 0 && (
          <Sheet>
            <SheetTrigger className="text-xs font-medium text-teal hover:underline">Inspect {execs.length} execution(s)</SheetTrigger>
            <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
              <SheetHeader><SheetTitle>{agent.name}</SheetTitle><SheetDescription>Every execution recorded by the backend, with stored outputs.</SheetDescription></SheetHeader>
              <div className="space-y-3 px-4 pb-6">{execs.map((e) => <ExecutionItem key={e.id} e={e} runId={runId} planName={e.plan_id ? planNames[e.plan_id] : undefined} />)}</div>
            </SheetContent>
          </Sheet>
        )}
      </CardContent>
    </Card>
  );
}

function ExecutionItem({ e, runId, planName }: { e: AgentExecution; runId: string; planName?: string }) {
  const [output, setOutput] = useState<string | null>(null);
  return (
    <div className="rounded-lg border p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium">{e.task}{planName && <span className="text-muted-foreground"> · {planName}</span>}</p>
        <AgentBadge status={e.status} />
      </div>
      <p className="mt-1 text-muted-foreground">{e.started_at ? new Date(e.started_at).toLocaleTimeString() : "—"} · {formatDuration(e.duration_ms)} · attempt {e.attempt}</p>
      {e.summary && <p className="mt-2">{e.summary}</p>}
      {e.error && <p className="mt-2 text-fail">{e.error}</p>}
      {output === null ? (
        <button className="mt-2 text-teal hover:underline" onClick={async () => {
          const full = await api.agentExecution(runId, e.id);
          setOutput(JSON.stringify(full.output ?? null, null, 2));
        }}>Show stored output</button>
      ) : <pre className="mt-2 max-h-80 overflow-auto rounded bg-muted p-2 font-mono text-[11px]">{output}</pre>}
    </div>
  );
}

export function LiveMonitor({ run, onFinished }: { run: Evaluation; onFinished: () => void }) {
  const [execs, setExecs] = useState<AgentExecution[]>([]);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const lastSeq = useRef(0);
  const finishedRef = useRef(false);
  const planNames = useMemo(() => Object.fromEntries(run.plans.map((p) => [p.id, p.name])), [run.plans]);
  const active = run.status === "running" || run.status === "queued";

  useEffect(() => {
    let cancelled = false;
    let refreshTimer: ReturnType<typeof setTimeout> | undefined;
    const refreshAgents = () => {
      clearTimeout(refreshTimer);
      refreshTimer = setTimeout(() => api.agents(run.id).then((a) => !cancelled && setExecs(a)).catch(() => {}), 250);
    };
    const push = (ev: WorkflowEvent) => {
      if (ev.seq <= lastSeq.current) return;
      lastSeq.current = ev.seq;
      setEvents((prev) => [...prev, ev]);
      refreshAgents();
      if ((ev.event_type === "run_completed" || ev.event_type === "run_failed") && !finishedRef.current) {
        finishedRef.current = true;
        onFinished();
      }
    };
    api.agents(run.id).then((a) => !cancelled && setExecs(a)).catch(() => {});
    api.events(run.id, 0).then((evs) => !cancelled && evs.forEach(push)).catch(() => {});

    if (!active) return () => { cancelled = true; };
    let poll: ReturnType<typeof setInterval> | undefined;
    const es = new EventSource(eventStreamUrl(run.id, lastSeq.current));
    const handler = (m: MessageEvent) => { try { push(JSON.parse(m.data)); } catch {} };
    ["stage_started", "agent_started", "agent_completed", "agent_failed", "agent_awaiting_review", "agent_skipped", "warning", "run_started", "run_completed", "run_failed"]
      .forEach((t) => es.addEventListener(t, handler));
    es.addEventListener("end", () => es.close());
    es.onerror = () => {
      es.close();
      // Fallback: poll the persisted event history.
      poll ??= setInterval(() => api.events(run.id, lastSeq.current).then((evs) => evs.forEach(push)).catch(() => {}), 3000);
    };
    return () => { cancelled = true; es.close(); if (poll) clearInterval(poll); clearTimeout(refreshTimer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run.id, active]);

  const lastStage = [...events].reverse().find((e) => e.event_type === "stage_started")?.payload?.stage as string | undefined;
  const stageIdx = lastStage ? STAGES.indexOf(lastStage) : -1;
  const pct = run.status === "completed" ? 100 : Math.max(0, Math.round((stageIdx / (STAGES.length - 1)) * 100));

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="space-y-3 pt-6">
          <div className="flex items-center justify-between text-sm">
            <span className="font-medium">{run.status === "completed" ? "Workflow complete" : run.status === "failed" ? "Workflow failed" : `Current stage: ${(lastStage ?? "queued").replace(/_/g, " ")}`}</span>
            <span className="font-mono text-muted-foreground">{pct}%</span>
          </div>
          <Progress value={pct} className={cn("h-2", run.status === "failed" && "[&>*]:bg-fail")} />
          <ol className="flex flex-wrap gap-1.5 text-[11px]">
            {STAGES.map((s, i) => (
              <li key={s} className={cn("rounded-full border px-2 py-0.5",
                i < stageIdx || run.status === "completed" ? "border-teal/40 bg-accent text-accent-foreground" : i === stageIdx ? "border-teal text-foreground" : "text-muted-foreground")}>
                {s.replace(/_/g, " ")}
              </li>
            ))}
          </ol>
          {run.error && <p className="text-sm text-fail">{run.error}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {AGENTS.map((a) => <AgentCard key={a.key} agent={a} execs={execs.filter((e) => e.agent_name === a.key)} planNames={planNames} runId={run.id} />)}
      </div>

      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Bot className="size-4" /> Execution timeline</CardTitle><CardDescription>Streamed from the backend event log ({events.length} events).</CardDescription></CardHeader>
        <CardContent>
          {!events.length ? <p className="text-sm text-muted-foreground">No events yet.</p> : (
            <ol className="relative max-h-[28rem] space-y-3 overflow-y-auto border-l pl-5">
              {events.map((e) => (
                <li key={e.seq} className="relative">
                  <span className={cn("absolute -left-[1.6rem] top-1.5 size-2.5 rounded-full border-2 border-background",
                    e.event_type.includes("failed") ? "bg-fail" : e.event_type.includes("review") || e.event_type === "warning" ? "bg-warn" : e.event_type.includes("completed") ? "bg-pass" : "bg-teal")} />
                  <p className="text-xs text-muted-foreground"><span className="font-mono">{new Date(e.created_at).toLocaleTimeString()}</span> · {e.agent_name?.replace(/_/g, " ")} · {e.event_type.replace(/_/g, " ")}</p>
                  <p className="text-sm">{e.message}</p>
                </li>
              ))}
            </ol>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
