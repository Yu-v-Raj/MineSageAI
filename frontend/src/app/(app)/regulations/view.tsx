"use client";

import { useMemo, useState } from "react";
import { Check, FileText, Pencil, Plus, Scale, TriangleAlert, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { EmptyState, ErrorState, KpiTile, LoadingBlock, PageHeader } from "@/components/domain/common";
import { PageViewer } from "@/components/domain/page-viewer";
import { ProvisionEditor } from "@/components/domain/provision-editor";
import { CreateKnowledgeBaseDialog, KnowledgeBaseSelect, RegDocumentUpload, RegDocumentsTable } from "@/components/domain/regulatory";
import { Pill, ReviewBadge } from "@/components/domain/status";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { humanize } from "@/lib/format";
import { useQuery } from "@/lib/hooks";
import type { Provision } from "@/lib/types";

const CMP: Record<string, string> = { lte: "≤", lt: "<", gte: "≥", gt: ">", eq: "=", is_true: "required" };

function ruleSummary(p: Provision) {
  if (p.requirement_type === "qualitative") return <span className="text-muted-foreground">Qualitative</span>;
  if (p.requirement_type === "completeness_check")
    return <span className="text-xs">Must state: <span className="font-mono">{(p.required_parameters ?? []).map((g) => g.join(" or ")).join("; ")}</span></span>;
  if (p.requirement_type === "boolean_requirement") return <span className="font-mono text-xs">{p.parameter_key} required</span>;
  return (
    <span className="font-mono text-xs">
      {p.parameter_key} {p.comparator === "between" ? `${p.threshold_value}–${p.threshold_value_max}` : `${CMP[p.comparator ?? ""] ?? p.comparator} ${p.threshold_value}`} {p.unit}
    </span>
  );
}

export default function RegulationsPage() {
  const { canReview } = useAuth();
  const kbs = useQuery(() => api.knowledgeBases(), []);
  const params = useQuery(() => api.parameters(), []);
  const [chosenKb, setKbId] = useState<string>();
  const kbId = chosenKb ?? kbs.data?.[0]?.id;
  const [filter, setFilter] = useState({ review_status: "all", category: "all", q: "" });

  const docs = useQuery(() => (kbId ? api.regDocuments(kbId) : Promise.resolve([])), [kbId], { pollMs: 4000, enabled: !!kbId });
  const provisions = useQuery(() => (kbId ? api.provisions(kbId) : Promise.resolve([])), [kbId], { pollMs: 6000, enabled: !!kbId });
  const kb = kbs.data?.find((k) => k.id === kbId);

  const shown = useMemo(() => (provisions.data ?? []).filter((p) =>
    (filter.review_status === "all" || p.review_status === filter.review_status)
    && (filter.category === "all" || p.category === filter.category)
    && (!filter.q || `${p.requirement_code} ${p.title} ${p.exact_text}`.toLowerCase().includes(filter.q.toLowerCase()))), [provisions.data, filter]);

  const counts = useMemo(() => {
    const c = { pending: 0, approved: 0, rejected: 0, ambiguous: 0 };
    provisions.data?.forEach((p) => { c[p.review_status]++; if (p.ambiguous && p.review_status === "pending") c.ambiguous++; });
    return c;
  }, [provisions.data]);

  const review = async (p: Provision, decision: "approve" | "reject") => {
    try {
      if (decision === "approve") await api.approveProvision(p.id);
      else await api.rejectProvision(p.id);
      toast.success(`${p.requirement_code} ${decision === "approve" ? "approved" : "rejected"}`);
      provisions.reload();
      kbs.reload();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Review failed");
    }
  };

  const refresh = () => { provisions.reload(); docs.reload(); kbs.reload(); };

  return (
    <div className="space-y-6">
      <PageHeader title="Regulatory knowledge base"
        description="Official documents become structured provisions. Nothing extracted by the AI is used in an evaluation until a reviewer approves it."
        actions={<>
          {kbs.data && <KnowledgeBaseSelect kbs={kbs.data} value={kbId} onChange={setKbId} />}
          {canReview && <CreateKnowledgeBaseDialog onCreated={(k) => { kbs.reload(); setKbId(k.id); }} />}
        </>} />
      {kb?.is_test && (
        <p className="rounded-lg border border-warn/30 bg-warn-bg px-4 py-2 text-sm text-warn">
          Synthetic test knowledge base: its rules are invented for testing and are not real regulations.
        </p>
      )}
      {!canReview && <ErrorState message="You have read-only access. Reviewer or admin role is required to upload, edit or approve provisions." />}
      {kbs.data && !kbs.data.length && <EmptyState icon={Scale} title="No knowledge bases" description="Create a knowledge base, then upload official regulatory documents." />}

      {kb && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiTile label="Documents" value={kb.document_count} icon={FileText} />
            <KpiTile label="Approved provisions" value={counts.approved} icon={Check} tone="teal" />
            <KpiTile label="Pending review" value={counts.pending} icon={Scale} tone="warn" hint={`${counts.ambiguous} flagged ambiguous`} />
            <KpiTile label="Rejected" value={counts.rejected} icon={X} />
          </div>

          <Tabs defaultValue="provisions">
            <TabsList className="mb-4">
              <TabsTrigger value="provisions">Provisions</TabsTrigger>
              <TabsTrigger value="documents">Documents &amp; ingestion</TabsTrigger>
            </TabsList>

            <TabsContent value="provisions">
              <Card>
                <CardHeader className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap gap-2">
                    <Select value={filter.review_status} onValueChange={(v) => setFilter({ ...filter, review_status: v })}>
                      <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
                      <SelectContent>{["all", "pending", "approved", "rejected"].map((s) => <SelectItem key={s} value={s}>{humanize(s)}</SelectItem>)}</SelectContent>
                    </Select>
                    <Select value={filter.category} onValueChange={(v) => setFilter({ ...filter, category: v })}>
                      <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
                      <SelectContent>{["all", "safety", "environment", "land_use", "water", "operations", "equipment", "reclamation", "financial", "other"].map((s) => <SelectItem key={s} value={s}>{humanize(s)}</SelectItem>)}</SelectContent>
                    </Select>
                    <Input placeholder="Search code, title or text" className="w-64" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
                  </div>
                  {canReview && docs.data && params.data && (
                    <ProvisionEditor kbId={kb.id} documents={docs.data} parameters={params.data} allProvisions={provisions.data ?? []} onSaved={refresh}
                      trigger={<Button variant="outline" disabled={!docs.data.length}><Plus /> Add provision</Button>} />
                  )}
                </CardHeader>
                <CardContent>
                  {provisions.loading ? <LoadingBlock /> : !shown.length ? (
                    <EmptyState icon={Scale} title="No provisions match" description="Upload a regulatory document or change the filters." />
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead className="w-24">Code</TableHead>
                          <TableHead>Provision (exact source text)</TableHead>
                          <TableHead>Structured check</TableHead>
                          <TableHead>Source</TableHead>
                          <TableHead>Review</TableHead>
                          <TableHead className="w-32" />
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {shown.map((p) => (
                          <TableRow key={p.id} className="align-top">
                            <TableCell className="font-mono text-xs">
                              {p.requirement_code}
                              <div className="text-[10px] text-muted-foreground">v{p.version}</div>
                            </TableCell>
                            <TableCell className="max-w-md whitespace-normal">
                              <p className="font-medium">{p.title}</p>
                              <p className="mt-1 text-xs text-muted-foreground">“{p.exact_text}”</p>
                              <div className="mt-1.5 flex flex-wrap gap-1">
                                <Pill tone={p.mandatory ? "info" : "na"} icon={false}>{p.mandatory ? "Mandatory" : "Advisory"}</Pill>
                                <Pill tone="na" icon={false}>{humanize(p.category)}</Pill>
                                {p.status !== "active" && <Pill tone="na" icon={false}>{humanize(p.status)}</Pill>}
                                {p.ambiguous && <Pill tone="warn">Ambiguous</Pill>}
                                {p.source === "manual" && <Pill tone="na" icon={false}>Manual</Pill>}
                              </div>
                              {p.applicability_text && <p className="mt-1 text-xs"><span className="text-muted-foreground">Applies: </span>{p.applicability_text}</p>}
                              {p.interpretation_notes && (
                                <p className="mt-1 flex gap-1 text-xs text-warn"><TriangleAlert className="mt-0.5 size-3 shrink-0" />{p.interpretation_notes}</p>
                              )}
                            </TableCell>
                            <TableCell className="whitespace-normal">
                              {ruleSummary(p)}
                              {p.extraction_confidence !== null && <p className="mt-1 text-[11px] text-muted-foreground">AI confidence {(p.extraction_confidence * 100).toFixed(0)}%</p>}
                            </TableCell>
                            <TableCell className="text-xs">
                              <p className="max-w-40 truncate">{p.document_title}</p>
                              <p className="text-muted-foreground">{p.section_ref ?? "—"} · p.{p.page_number ?? "?"}</p>
                              <PageViewer title={p.document_title ?? "Source"} focusPage={p.page_number} highlight={p.exact_text}
                                load={() => api.regPages(p.document_id)} trigger={<Button variant="link" size="xs" className="h-auto px-0">View source</Button>} />
                            </TableCell>
                            <TableCell><ReviewBadge status={p.review_status} /></TableCell>
                            <TableCell>
                              {canReview && (
                                <div className="flex justify-end gap-1">
                                  {p.review_status !== "approved" && (
                                    <Tooltip><TooltipTrigger asChild>
                                      <Button size="icon-sm" variant="outline" className="text-pass" aria-label="Approve" onClick={() => review(p, "approve")}><Check /></Button>
                                    </TooltipTrigger><TooltipContent>Approve as source of truth</TooltipContent></Tooltip>
                                  )}
                                  {p.review_status !== "rejected" && (
                                    <Tooltip><TooltipTrigger asChild>
                                      <Button size="icon-sm" variant="outline" className="text-fail" aria-label="Reject" onClick={() => review(p, "reject")}><X /></Button>
                                    </TooltipTrigger><TooltipContent>Reject</TooltipContent></Tooltip>
                                  )}
                                  {docs.data && params.data && (
                                    <ProvisionEditor provision={p} kbId={kb.id} documents={docs.data} parameters={params.data} allProvisions={provisions.data ?? []}
                                      onSaved={refresh} trigger={<Button size="icon-sm" variant="ghost" aria-label="Edit"><Pencil /></Button>} />
                                  )}
                                </div>
                              )}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="documents" className="grid gap-6 lg:grid-cols-3">
              <Card className={canReview ? "lg:col-span-2" : "lg:col-span-3"}>
                <CardHeader><CardTitle>Documents</CardTitle><CardDescription>Ingestion: upload → text extraction (OCR if available) → chunking → embeddings → provision extraction.</CardDescription></CardHeader>
                <CardContent>{docs.data ? <RegDocumentsTable documents={docs.data} canReview={canReview} onChanged={refresh} /> : <LoadingBlock rows={2} />}</CardContent>
              </Card>
              {canReview && (
                <Card>
                  <CardHeader><CardTitle>Upload regulation</CardTitle></CardHeader>
                  <CardContent><RegDocumentUpload kbId={kb.id} documents={docs.data ?? []} onUploaded={refresh} /></CardContent>
                </Card>
              )}
            </TabsContent>
          </Tabs>
        </>
      )}
    </div>
  );
}
