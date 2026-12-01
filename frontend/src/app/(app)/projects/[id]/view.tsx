"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { FilePlus2, History } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/domain/common";
import { DeleteProjectButton } from "@/components/domain/delete-project";
import { PlanUploader, PlansTable } from "@/components/domain/plans";
import { OutcomeBadge, RunBadge } from "@/components/domain/status";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

export default function ProjectDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const project = useQuery(() => api.project(id), [id]);
  const plans = useQuery(() => api.plans(id), [id], {
    pollMs: 3000,
  });
  const runs = useQuery(() => api.evaluations(id), [id]);

  if (project.error) return <ErrorState message={project.error} />;
  if (!project.data) return <LoadingBlock />;
  const p = project.data;

  return (
    <div className="space-y-6">
      <PageHeader title={p.name} description={p.description || "No description"}
        actions={<>
          <Button asChild><Link href={`/evaluations/new?project=${p.id}`}><FilePlus2 /> New evaluation</Link></Button>
          <DeleteProjectButton project={p} onDeleted={() => router.push("/projects")} />
        </>} />

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Mining plans</CardTitle>
            <CardDescription>Each plan is processed (text extraction, chunking, embeddings) before it can be evaluated.</CardDescription>
          </CardHeader>
          <CardContent>{plans.data ? <PlansTable plans={plans.data} onChanged={plans.reload} /> : <LoadingBlock rows={2} />}</CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Upload plans</CardTitle></CardHeader>
          <CardContent><PlanUploader projectId={p.id} onUploaded={plans.reload} /></CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Evaluation history</CardTitle></CardHeader>
        <CardContent>
          {!runs.data?.length ? <EmptyState icon={History} title="No evaluations for this project" /> : (
            <Table>
              <TableHeader><TableRow><TableHead>Evaluation</TableHead><TableHead>Status</TableHead><TableHead>Outcome</TableHead><TableHead>Recommended</TableHead><TableHead>Created</TableHead></TableRow></TableHeader>
              <TableBody>
                {runs.data.map((r) => (
                  <TableRow key={r.id} className="cursor-pointer" onClick={() => router.push(`/evaluations/${r.id}`)}>
                    <TableCell className="font-medium">{r.name}</TableCell>
                    <TableCell><RunBadge status={r.status} /></TableCell>
                    <TableCell><OutcomeBadge outcome={r.outcome} /></TableCell>
                    <TableCell>{r.recommended_plan_name ?? "—"}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{formatDate(r.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
