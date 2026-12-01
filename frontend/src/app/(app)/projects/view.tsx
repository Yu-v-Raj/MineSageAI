"use client";

import Link from "next/link";
import { FolderKanban } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/domain/common";
import { CreateProjectDialog } from "@/components/domain/create-project";
import { DeleteProjectButton } from "@/components/domain/delete-project";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useQuery } from "@/lib/hooks";

export default function ProjectsPage() {
  const projects = useQuery(() => api.projects(), []);
  return (
    <div>
      <PageHeader title="Projects" description="Each project keeps its own mining plans and evaluation history."
        actions={<CreateProjectDialog onCreated={projects.reload} />} />
      {projects.loading ? <LoadingBlock /> : projects.error ? <ErrorState message={projects.error} onRetry={projects.reload} /> :
        !projects.data?.length ? (
          <EmptyState icon={FolderKanban} title="No projects yet" description="Create your first project to start uploading mining plans." />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.data.map((p) => (
              <Card key={p.id} className="flex flex-col">
                <CardHeader>
                  <CardTitle className="truncate text-base"><Link href={`/projects/${p.id}`} className="hover:underline">{p.name}</Link></CardTitle>
                  <CardDescription className="line-clamp-2 min-h-10">{p.description || "No description"}</CardDescription>
                </CardHeader>
                <CardContent className="mt-auto flex items-center justify-between">
                  <div className="text-xs text-muted-foreground">
                    <p>{p.plan_count} plan(s) · {p.evaluation_count} evaluation(s)</p>
                    <p>Created {formatDate(p.created_at, false)}</p>
                  </div>
                  <div className="flex gap-1">
                    <Button asChild size="sm" variant="outline"><Link href={`/projects/${p.id}`}>Open</Link></Button>
                    <DeleteProjectButton project={p} onDeleted={projects.reload} iconOnly />
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
    </div>
  );
}
