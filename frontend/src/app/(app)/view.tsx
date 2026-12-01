"use client";

import Link from "next/link";
import { Activity, AlertTriangle, CheckCircle2, FilePlus2, FileText, FolderKanban, Hourglass } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, KpiTile, LoadingBlock } from "@/components/domain/common";
import { OutcomeBadge, RunBadge } from "@/components/domain/status";
import { api } from "@/lib/api";
import { formatDate, humanize, timeAgo } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

export default function DashboardPage() {
  const summary = useQuery(() => api.summary(), [], { pollMs: 10000 });
  const projects = useQuery(() => api.projects(), []);
  const runs = useQuery(() => api.evaluations(), [], { pollMs: 10000 });
  const system = useQuery(() => api.systemStatus(), []);

  return (
    <div className="space-y-8">
      <section className="relative overflow-hidden rounded-2xl bg-sidebar px-6 py-8 text-sidebar-foreground md:px-10">
        <div className="relative z-10 flex flex-col gap-5 md:flex-row md:items-end md:justify-between">
          <div className="max-w-2xl">
            <p className="text-xs font-medium uppercase tracking-[0.18em] text-sidebar-primary">MineSage AI</p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-white md:text-3xl">Mining plan intelligence, grounded in regulation</h1>
            <p className="mt-2 text-sm text-sidebar-foreground/75">
              Upload official regulations and competing mining plans. Specialised agents verify every mandatory requirement with
              cited evidence, then compare cost only among plans that pass.
            </p>
          </div>
          <Button asChild size="lg" className="bg-sidebar-primary text-sidebar-primary-foreground hover:bg-sidebar-primary/90">
            <Link href="/evaluations/new"><FilePlus2 /> New evaluation</Link>
          </Button>
        </div>
        <div aria-hidden className="absolute -right-24 -top-24 size-72 rounded-full bg-sidebar-primary/10" />
      </section>

      {system.data && !system.data.llm_configured && (
        <ErrorState message="No LLM provider is configured on the server (GEMINI_API_KEY missing). Document ingestion and evaluations will fail until it is set." />
      )}

      {summary.error ? <ErrorState message={summary.error} onRetry={summary.reload} /> : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KpiTile label="Projects" value={summary.data?.projects ?? "–"} icon={FolderKanban} />
          <KpiTile label="Mining plans" value={summary.data?.mining_plans ?? "–"} icon={FileText} />
          <KpiTile label="Completed evaluations" value={summary.data?.completed_evaluations ?? "–"} icon={CheckCircle2} tone="teal" />
          <KpiTile label="Pending evaluations" value={summary.data?.pending_evaluations ?? "–"} icon={Hourglass} tone="warn"
            hint={summary.data?.failed_evaluations ? `${summary.data.failed_evaluations} failed` : undefined} />
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Recent evaluations</CardTitle>
              <CardDescription>Latest multi-agent runs across your projects</CardDescription>
            </div>
            <Button asChild variant="outline" size="sm"><Link href="/evaluations">View all</Link></Button>
          </CardHeader>
          <CardContent>
            {runs.loading ? <LoadingBlock /> : runs.error ? <ErrorState message={runs.error} /> : !runs.data?.length ? (
              <EmptyState icon={Activity} title="No evaluations yet" description="Start an evaluation once you have a project with mining plans and an approved knowledge base." />
            ) : (
              <ul className="divide-y">
                {runs.data.slice(0, 6).map((r) => (
                  <li key={r.id}>
                    <Link href={`/evaluations/${r.id}`} className="-mx-2 flex items-center justify-between gap-4 rounded-lg px-2 py-3 hover:bg-muted/60">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{r.name}</p>
                        <p className="truncate text-xs text-muted-foreground">{r.project_name} · {r.plans.length} plan(s) · {formatDate(r.created_at)}</p>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {r.status === "completed" ? <OutcomeBadge outcome={r.outcome} /> : <RunBadge status={r.status} />}
                        {r.recommended_plan_name && <span className="hidden text-xs text-muted-foreground sm:inline">{r.recommended_plan_name}</span>}
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Recent activity</CardTitle>
            <CardDescription>From the audit trail</CardDescription>
          </CardHeader>
          <CardContent>
            {!summary.data?.recent_activity.length ? (
              <p className="text-sm text-muted-foreground">No activity recorded yet.</p>
            ) : (
              <ol className="space-y-3">
                {summary.data.recent_activity.map((a, i) => (
                  <li key={i} className="flex gap-3 text-sm">
                    <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-teal" />
                    <div>
                      <p>{humanize(a.action.replace(".", " "))}</p>
                      <p className="text-xs text-muted-foreground">{humanize(a.entity_type)} · {timeAgo(a.created_at)}</p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
      </div>

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Recent projects</h2>
          <Button asChild variant="ghost" size="sm"><Link href="/projects">All projects</Link></Button>
        </div>
        {projects.loading ? <LoadingBlock rows={1} /> : !projects.data?.length ? (
          <EmptyState icon={FolderKanban} title="No projects" description="Create a project to group mining plans and their evaluations."
            action={<Button asChild><Link href="/projects">Create project</Link></Button>} />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.data.slice(0, 6).map((p) => (
              <Link key={p.id} href={`/projects/${p.id}`}>
                <Card className="h-full transition-shadow hover:shadow-md">
                  <CardHeader>
                    <CardTitle className="truncate text-base">{p.name}</CardTitle>
                    <CardDescription className="line-clamp-2">{p.description || "No description"}</CardDescription>
                  </CardHeader>
                  <CardContent className="flex gap-4 text-xs text-muted-foreground">
                    <span>{p.plan_count} plan(s)</span><span>{p.evaluation_count} evaluation(s)</span>
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </section>
      {system.data && !system.data.ocr_available && (
        <p className="flex items-center gap-2 text-xs text-muted-foreground"><AlertTriangle className="size-3.5" /> OCR engine not installed on the server: scanned PDFs will be flagged instead of read.</p>
      )}
    </div>
  );
}
