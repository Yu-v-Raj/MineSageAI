"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";
import { Download, FileDown, RotateCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/domain/common";
import { ComplianceView } from "@/components/domain/compliance-view";
import { CostView } from "@/components/domain/cost-view";
import { LiveMonitor } from "@/components/domain/live-monitor";
import { RecommendationView } from "@/components/domain/recommendation-view";
import { OutcomeBadge, RunBadge } from "@/components/domain/status";
import { api, download } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

export default function EvaluationPage() {
  const { id } = useParams<{ id: string }>();
  const run = useQuery(() => api.evaluation(id), [id]);
  const running = run.data?.status === "running" || run.data?.status === "queued";
  const results = useQuery(() => api.results(id), [id], { pollMs: running ? 5000 : undefined });
  const reports = useQuery(() => api.reports(id), [id]);
  const [tab, setTab] = useState<string>();
  const [busy, setBusy] = useState(false);

  const onFinished = useCallback(() => { run.reload(); results.reload(); }, [run, results]);

  if (run.error) return <ErrorState message={run.error} />;
  if (!run.data) return <LoadingBlock />;
  const r = run.data;
  const finished = r.status === "completed" || r.status === "failed";
  const activeTab = tab ?? (finished && r.status === "completed" ? "recommendation" : "live");

  return (
    <div className="space-y-6">
      <PageHeader
        title={r.name}
        description={<span className="flex flex-wrap items-center gap-2">
          <Link href={`/projects/${r.project_id}`} className="hover:underline">{r.project_name}</Link> · {r.knowledge_base_name} · {r.plans.length} plan(s) · started {formatDate(r.started_at ?? r.created_at)}
          <RunBadge status={r.status} />{r.status === "completed" && <OutcomeBadge outcome={r.outcome} />}
        </span>}
        actions={<>
          {r.status === "failed" && (
            <Button variant="outline" onClick={async () => { try { await api.resume(r.id); toast.info("Resuming from last completed stage"); run.reload(); setTab("live"); } catch (e) { toast.error(e instanceof Error ? e.message : "Resume failed"); } }}>
              <RotateCw /> Resume
            </Button>
          )}
          {finished && (
            <Button disabled={busy} onClick={async () => {
              setBusy(true);
              try {
                const rep = await api.generateReport(r.id);
                await download(`/evaluations/${r.id}/reports/${rep.id}/download`, `MineSage-${r.name}.pdf`);
                reports.reload();
              } catch (e) { toast.error(e instanceof Error ? e.message : "Report failed"); } finally { setBusy(false); }
            }}><FileDown /> {busy ? "Generating…" : "Download PDF report"}</Button>
          )}
        </>}
      />

      {r.knowledge_base_is_test && (
        <div role="status" className="rounded-lg border border-warn/30 bg-warn-bg px-4 py-3 text-sm text-warn">
          <strong>Synthetic test evaluation.</strong> “{r.knowledge_base_name}” is a test knowledge base of invented rules — these results are
          not a real regulatory determination.
        </div>
      )}

      <Tabs value={activeTab} onValueChange={setTab}>
        <TabsList className="mb-2 flex-wrap">
          <TabsTrigger value="live">Live agents</TabsTrigger>
          <TabsTrigger value="compliance">Compliance</TabsTrigger>
          <TabsTrigger value="cost">Cost &amp; technical</TabsTrigger>
          <TabsTrigger value="recommendation">Recommendation</TabsTrigger>
          <TabsTrigger value="reports">Reports</TabsTrigger>
        </TabsList>
        <TabsContent value="live"><LiveMonitor run={r} onFinished={onFinished} /></TabsContent>
        <TabsContent value="compliance">{results.data ? <ComplianceView results={results.data} /> : <LoadingBlock />}</TabsContent>
        <TabsContent value="cost">{results.data ? <CostView results={results.data} /> : <LoadingBlock />}</TabsContent>
        <TabsContent value="recommendation">{results.data ? <RecommendationView results={results.data} /> : <LoadingBlock />}</TabsContent>
        <TabsContent value="reports">
          <Card>
            <CardHeader><CardTitle className="text-base">Generated reports</CardTitle><CardDescription>Each PDF is a snapshot of the results at generation time.</CardDescription></CardHeader>
            <CardContent>
              {!reports.data?.length ? <p className="text-sm text-muted-foreground">No reports generated yet{finished ? " — use “Download PDF report”." : "."}</p> : (
                <ul className="divide-y">
                  {reports.data.map((rep) => (
                    <li key={rep.id} className="flex items-center justify-between py-2.5 text-sm">
                      <span>{formatDate(rep.created_at)} · {formatBytes(rep.file_size)}</span>
                      <Button size="sm" variant="outline" onClick={() => download(`/evaluations/${r.id}/reports/${rep.id}/download`, `MineSage-${r.name}.pdf`)}><Download /> Download</Button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
