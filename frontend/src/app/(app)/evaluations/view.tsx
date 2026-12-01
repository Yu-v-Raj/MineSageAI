"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FileDown, FilePlus2, GitCompare, History } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/domain/common";
import { ComplianceBadge, OutcomeBadge, RunBadge } from "@/components/domain/status";
import { api, download } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { useQuery } from "@/lib/hooks";
import type { Results } from "@/lib/types";

function Compare({ ids }: { ids: string[] }) {
  const data = useQuery(() => Promise.all(ids.map((id) => api.results(id))), [ids.join(",")]);
  if (data.loading) return <LoadingBlock rows={2} />;
  if (data.error || !data.data) return <ErrorState message={data.error ?? "Failed"} />;
  const [a, b] = data.data as [Results, Results];
  const names = Array.from(new Set([...a.run.plans, ...b.run.plans].map((p) => p.name)));
  const cell = (res: Results, name: string) => {
    const p = res.run.plans.find((x) => x.name === name);
    if (!p) return <span className="text-xs text-muted-foreground">not included</span>;
    const c = res.compliance[p.id];
    const cost = res.cost?.plans.find((x) => x.plan_id === p.id);
    return (
      <div className="space-y-1 text-xs">
        {c ? <ComplianceBadge status={c.overall_status} /> : "—"}
        <p>{cost ? formatMoney(cost.total_cost, res.cost?.currency) : "—"}{res.recommendation?.recommended_plan_id === p.id && <strong className="ml-1 text-pass">· recommended</strong>}</p>
      </div>
    );
  };
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Side-by-side comparison</CardTitle><CardDescription>Plans are matched by name across the two evaluations.</CardDescription></CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow><TableHead>Plan</TableHead><TableHead>{a.run.name}<div className="font-normal text-muted-foreground">{a.run.knowledge_base_name} · {formatDate(a.run.created_at, false)}</div></TableHead><TableHead>{b.run.name}<div className="font-normal text-muted-foreground">{b.run.knowledge_base_name} · {formatDate(b.run.created_at, false)}</div></TableHead></TableRow>
          </TableHeader>
          <TableBody>
            <TableRow><TableCell className="font-medium">Outcome</TableCell><TableCell><OutcomeBadge outcome={a.run.outcome} /></TableCell><TableCell><OutcomeBadge outcome={b.run.outcome} /></TableCell></TableRow>
            {names.map((n) => <TableRow key={n}><TableCell className="font-medium">{n}</TableCell><TableCell>{cell(a, n)}</TableCell><TableCell>{cell(b, n)}</TableCell></TableRow>)}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

export default function EvaluationsPage() {
  const router = useRouter();
  const runs = useQuery(() => api.evaluations(), [], { pollMs: 8000 });
  const [selected, setSelected] = useState<string[]>([]);
  const [comparing, setComparing] = useState<string[] | null>(null);

  return (
    <div className="space-y-6">
      <PageHeader title="Evaluations & reports" description="Every evaluation keeps its agent execution history, results and generated reports."
        actions={<>
          <Button variant="outline" disabled={selected.length !== 2} onClick={() => setComparing(selected)}><GitCompare /> Compare selected ({selected.length}/2)</Button>
          <Button asChild><Link href="/evaluations/new"><FilePlus2 /> New evaluation</Link></Button>
        </>} />
      {comparing && <Compare ids={comparing} />}
      {runs.loading ? <LoadingBlock /> : runs.error ? <ErrorState message={runs.error} onRetry={runs.reload} /> : !runs.data?.length ? (
        <EmptyState icon={History} title="No evaluations yet" action={<Button asChild><Link href="/evaluations/new">Start one</Link></Button>} />
      ) : (
        <Card>
          <CardContent className="pt-6">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-10" /><TableHead>Evaluation</TableHead><TableHead>Project</TableHead><TableHead>Knowledge base</TableHead>
                  <TableHead>Status</TableHead><TableHead>Outcome</TableHead><TableHead>Created</TableHead><TableHead className="w-12" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.data.map((r) => (
                  <TableRow key={r.id} className="cursor-pointer" onClick={() => router.push(`/evaluations/${r.id}`)}>
                    <TableCell onClick={(e) => e.stopPropagation()}>
                      <Checkbox aria-label={`Select ${r.name}`} checked={selected.includes(r.id)} disabled={!selected.includes(r.id) && selected.length >= 2}
                        onCheckedChange={(c) => setSelected(c ? [...selected, r.id] : selected.filter((x) => x !== r.id))} />
                    </TableCell>
                    <TableCell><p className="font-medium">{r.name}</p><p className="text-xs text-muted-foreground">{r.plans.length} plan(s){r.recommended_plan_name ? ` · ${r.recommended_plan_name}` : ""}</p></TableCell>
                    <TableCell className="text-sm">{r.project_name}</TableCell>
                    <TableCell className="text-sm">{r.knowledge_base_name}</TableCell>
                    <TableCell><RunBadge status={r.status} /></TableCell>
                    <TableCell><OutcomeBadge outcome={r.outcome} /></TableCell>
                    <TableCell className="text-xs text-muted-foreground">{formatDate(r.created_at)}</TableCell>
                    <TableCell onClick={(e) => e.stopPropagation()}>
                      {(r.status === "completed" || r.status === "failed") && (
                        <Button size="icon-sm" variant="ghost" aria-label="Download PDF report" onClick={async () => {
                          try { const rep = await api.generateReport(r.id); await download(`/evaluations/${r.id}/reports/${rep.id}/download`, `MineSage-${r.name}.pdf`); }
                          catch (e) { toast.error(e instanceof Error ? e.message : "Report failed"); }
                        }}><FileDown /></Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
