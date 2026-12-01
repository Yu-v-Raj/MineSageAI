"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/domain/common";
import { PlanUploader, PlansTable } from "@/components/domain/plans";
import { KnowledgeBaseSelect, RegDocumentUpload, RegDocumentsTable } from "@/components/domain/regulatory";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useQuery } from "@/lib/hooks";

export default function DocumentsPage() {
  const { canReview } = useAuth();
  const projects = useQuery(() => api.projects(), []);
  const kbs = useQuery(() => api.knowledgeBases(), []);
  const [chosenProject, setProjectId] = useState<string>();
  const [chosenKb, setKbId] = useState<string>();
  const projectId = chosenProject ?? projects.data?.[0]?.id;
  const kbId = chosenKb ?? kbs.data?.[0]?.id;

  const plans = useQuery(() => (projectId ? api.plans(projectId) : Promise.resolve([])), [projectId], { pollMs: 3000, enabled: !!projectId });
  const docs = useQuery(() => (kbId ? api.regDocuments(kbId) : Promise.resolve([])), [kbId], { pollMs: 4000, enabled: !!kbId });

  return (
    <div>
      <PageHeader title="Documents" description="Mining plans and government regulatory documents are processed and stored separately." />
      <Tabs defaultValue="plans">
        <TabsList className="mb-4">
          <TabsTrigger value="plans">Mining plans</TabsTrigger>
          <TabsTrigger value="regulatory">Regulatory documents</TabsTrigger>
        </TabsList>

        <TabsContent value="plans" className="space-y-4">
          {projects.error && <ErrorState message={projects.error} />}
          {projects.data && !projects.data.length ? (
            <ErrorState message="Create a project first — mining plans always belong to a project." />
          ) : (
            <>
              <Select value={projectId} onValueChange={setProjectId}>
                <SelectTrigger className="w-full sm:w-80"><SelectValue placeholder="Select project" /></SelectTrigger>
                <SelectContent>{projects.data?.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent>
              </Select>
              {projectId && (
                <div className="grid gap-6 lg:grid-cols-3">
                  <Card className="lg:col-span-2">
                    <CardHeader><CardTitle>Plans in project</CardTitle></CardHeader>
                    <CardContent>{plans.data ? <PlansTable plans={plans.data} onChanged={plans.reload} /> : <LoadingBlock rows={2} />}</CardContent>
                  </Card>
                  <Card>
                    <CardHeader><CardTitle>Upload</CardTitle><CardDescription>Duplicate files are detected automatically.</CardDescription></CardHeader>
                    <CardContent><PlanUploader projectId={projectId} onUploaded={plans.reload} /></CardContent>
                  </Card>
                </div>
              )}
            </>
          )}
        </TabsContent>

        <TabsContent value="regulatory" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            {kbs.data && <KnowledgeBaseSelect kbs={kbs.data} value={kbId} onChange={setKbId} />}
            <Button asChild variant="outline"><Link href="/regulations">Review provisions</Link></Button>
          </div>
          {kbs.data && !kbs.data.length && <ErrorState message="No knowledge base exists yet. A reviewer or admin can create one on the Regulations page." />}
          {kbId && (
            <div className="grid gap-6 lg:grid-cols-3">
              <Card className={canReview ? "lg:col-span-2" : "lg:col-span-3"}>
                <CardHeader><CardTitle>Regulatory documents</CardTitle><CardDescription>Provisions are usable only after human approval.</CardDescription></CardHeader>
                <CardContent>{docs.data ? <RegDocumentsTable documents={docs.data} canReview={canReview} onChanged={docs.reload} /> : <LoadingBlock rows={2} />}</CardContent>
              </Card>
              {canReview && (
                <Card>
                  <CardHeader><CardTitle>Upload regulation</CardTitle></CardHeader>
                  <CardContent><RegDocumentUpload kbId={kbId} documents={docs.data ?? []} onUploaded={() => { docs.reload(); kbs.reload(); }} /></CardContent>
                </Card>
              )}
            </div>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
