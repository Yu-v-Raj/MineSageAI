"use client";

import { useState } from "react";
import { CheckCircle2, Eye, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, KpiTile } from "@/components/domain/common";
import { PageViewer } from "@/components/domain/page-viewer";
import { ComplianceBadge, Pill } from "@/components/domain/status";
import { api } from "@/lib/api";
import { humanize } from "@/lib/format";
import type { ComplianceRow, Results } from "@/lib/types";
import { cn } from "@/lib/utils";

const CMP: Record<string, string> = { lte: "≤", lt: "<", gte: "≥", gt: ">", eq: "=", between: "between", is_true: "must be provided" };

function EvidenceSheet({ row, results, planId, onClose }: { row: ComplianceRow; results: Results; planId: string; onClose: () => void }) {
  const prov = results.provisions[row.provision_id];
  const plan = results.run.plans.find((p) => p.id === planId);
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">{row.requirement_code} <ComplianceBadge status={row.status} /></SheetTitle>
          <SheetDescription>{prov?.title} · {row.mandatory ? "Mandatory" : "Advisory"} · evaluated {row.method === "deterministic" ? "deterministically (Python)" : row.method === "llm" ? "by the Compliance agent (AI) with quote verification" : "by the orchestrator"}</SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-4 pb-8 text-sm">
          <section>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Government rule (exact text)</h3>
            <blockquote className="rounded-lg border-l-4 border-primary bg-muted/50 p-3 text-sm">“{prov?.exact_text}”</blockquote>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
              {prov?.document_title} · {prov?.section_ref ?? "no section"} · page {prov?.page_number ?? "?"} · v{prov?.version}
              {prov && <PageViewer title={prov.document_title} focusPage={prov.page_number} highlight={prov.exact_text} load={() => api.regPages(prov.document_id)}
                trigger={<Button variant="link" size="xs" className="h-auto px-0">Open source page</Button>} />}
            </p>
          </section>

          {row.threshold?.comparator === "completeness" && (
            <section className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">Must state</p>
                <ul className="mt-1 space-y-0.5 font-mono text-xs">{(row.threshold.required as string[][]).map((g, i) => <li key={i}>{g.join(" or ")}</li>)}</ul>
              </div>
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">Found in plan</p>
                <ul className="mt-1 space-y-0.5 text-xs">
                  {((row.extracted_value?.stated as string[]) ?? []).map((t, i) => <li key={i} className="text-pass">✓ {t}</li>)}
                  {((row.extracted_value?.missing as string[]) ?? []).map((t, i) => <li key={`m${i}`} className="text-warn">✗ {t}</li>)}
                </ul>
              </div>
            </section>
          )}
          {row.threshold && row.threshold.comparator !== "completeness" && (
            <section className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">Requirement</p>
                <p className="font-mono">{CMP[String(row.threshold.comparator)] ?? String(row.threshold.comparator)} {row.threshold.value !== undefined ? String(row.threshold.value) : ""}{row.threshold.value_max ? `–${row.threshold.value_max}` : ""} {String(row.threshold.unit ?? "")}</p>
              </div>
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">Plan value (normalised)</p>
                <p className="font-mono">{row.extracted_value ? `${String(row.extracted_value.normalized_value ?? "—")} ${String(row.extracted_value.normalized_unit ?? "")}` : "—"}</p>
                {row.extracted_value?.raw_unit != null && <p className="text-[11px] text-muted-foreground">as written: {String(row.extracted_value.raw_value)} {String(row.extracted_value.raw_unit)}</p>}
              </div>
            </section>
          )}

          <section>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Reasoning</h3>
            <p>{row.reasoning}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {row.needs_review && <Pill tone="warn">Flagged for human review</Pill>}
              {row.confidence !== null && <Pill tone="na" icon={false}>Confidence {(row.confidence * 100).toFixed(0)}%</Pill>}
            </div>
          </section>

          <section>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Plan evidence</h3>
            {!row.evidence.length ? <p className="text-muted-foreground">No evidence quoted.</p> : row.evidence.map((e, i) => (
              <div key={i} className="mb-2 rounded-lg border p-3">
                <p className="text-sm">“{e.quote}”</p>
                <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  {e.document} · page {e.page ?? "?"}
                  {e.verified ? <Pill tone="pass">Verified in source text</Pill> : <Pill tone="fail">Not found in source — not counted</Pill>}
                  {plan && <PageViewer title={plan.name} focusPage={e.page} highlight={e.quote} load={() => api.planPages(plan.id)}
                    trigger={<Button variant="link" size="xs" className="h-auto px-0">Open page</Button>} />}
                </p>
              </div>
            ))}
          </section>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function ComplianceView({ results }: { results: Results }) {
  const plans = results.run.plans;
  const [planId, setPlanId] = useState(plans[0]?.id);
  const [open, setOpen] = useState<ComplianceRow | null>(null);
  const [only, setOnly] = useState<"all" | "issues" | "review">("all");
  const comp = planId ? results.compliance[planId] : undefined;
  if (!Object.keys(results.compliance).length) return <EmptyState icon={ShieldAlert} title="No compliance results yet" description="Results appear when the Compliance Scrutiny agent finishes." />;

  const rows = (comp?.results ?? []).filter((r) => only === "all" || (only === "issues" ? r.status === "FAIL" || r.status === "INSUFFICIENT_INFORMATION" : r.needs_review));
  const plan = plans.find((p) => p.id === planId);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Mining plans">
        {plans.map((p) => {
          const c = results.compliance[p.id];
          return (
            <button key={p.id} role="tab" aria-selected={p.id === planId} onClick={() => setPlanId(p.id)}
              className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors", p.id === planId ? "border-teal bg-accent" : "hover:bg-muted")}>
              <span className="font-medium">{p.name}</span>
              {c ? <ComplianceBadge status={c.overall_status} /> : <Pill tone="na">No result</Pill>}
            </button>
          );
        })}
      </div>

      {comp && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <KpiTile label="Overall" value={<ComplianceBadge status={comp.overall_status} />} hint={plan?.eligible ? "Eligible for cost ranking" : "Not eligible"} />
            <KpiTile label="Mandatory passed" value={comp.mandatory_counts.PASS} icon={CheckCircle2} tone="teal" />
            <KpiTile label="Mandatory failed" value={comp.mandatory_counts.FAIL} />
            <KpiTile label="Insufficient info" value={comp.mandatory_counts.INSUFFICIENT_INFORMATION} tone="warn" />
            <KpiTile label="Not applicable" value={comp.counts.NOT_APPLICABLE} />
          </div>
          <p className="text-xs text-muted-foreground">
            Compliance percentage (informational only, not proof of legal compliance):{" "}
            <span className="font-mono font-semibold text-foreground">{comp.compliance_percentage ?? "—"}%</span> of applicable requirements passed ·{" "}
            {comp.needs_review} finding(s) flagged for human review.
          </p>

          <Card>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <div><CardTitle className="text-base">Requirement-by-requirement results</CardTitle><CardDescription>Click a row to inspect the rule, evidence and source pages.</CardDescription></div>
              <div className="flex gap-1">
                {(["all", "issues", "review"] as const).map((k) => (
                  <Button key={k} size="sm" variant={only === k ? "secondary" : "ghost"} onClick={() => setOnly(k)}>
                    {k === "all" ? "All" : k === "issues" ? "Failures & gaps" : "Needs review"}
                  </Button>
                ))}
              </div>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-24">Requirement</TableHead>
                    <TableHead>Government rule</TableHead>
                    <TableHead>Plan evidence</TableHead>
                    <TableHead className="w-40">Status</TableHead>
                    <TableHead className="w-36">Source</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((r) => {
                    const prov = results.provisions[r.provision_id];
                    const ev = r.evidence[0];
                    return (
                      <TableRow key={r.id} className="cursor-pointer align-top" onClick={() => setOpen(r)}>
                        <TableCell className="font-mono text-xs">{r.requirement_code}<div className="text-[10px] text-muted-foreground">{r.mandatory ? "mandatory" : "advisory"}</div></TableCell>
                        <TableCell className="max-w-sm whitespace-normal text-xs"><p className="font-medium text-sm">{prov?.title}</p><p className="line-clamp-2 text-muted-foreground">{prov?.exact_text}</p></TableCell>
                        <TableCell className="max-w-sm whitespace-normal text-xs">
                          {ev ? <><p className="line-clamp-2">“{ev.quote}”</p><p className="text-muted-foreground">p.{ev.page ?? "?"} {ev.verified ? "· verified" : "· unverified"}</p></> : <span className="text-muted-foreground">{r.reasoning.slice(0, 120)}</span>}
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-col items-start gap-1">
                            <ComplianceBadge status={r.status} />
                            {r.needs_review && <span className="inline-flex items-center gap-1 text-[11px] text-warn"><Eye className="size-3" /> review</span>}
                            <span className="text-[10px] text-muted-foreground">{humanize(r.method)}</span>
                          </div>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground"><p className="truncate">{prov?.document_title}</p><p>{prov?.section_ref ?? ""} p.{prov?.page_number ?? "?"}</p></TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
              {!rows.length && <p className="py-6 text-center text-sm text-muted-foreground">Nothing matches this filter.</p>}
            </CardContent>
          </Card>

          {results.profiles[comp.plan_id] && <ProfileCard fields={results.profiles[comp.plan_id]} />}
        </>
      )}
      {open && planId && <EvidenceSheet row={open} results={results} planId={planId} onClose={() => setOpen(null)} />}
    </div>
  );
}

function ProfileCard({ fields }: { fields: Results["profiles"][string] }) {
  const [showMissing, setShowMissing] = useState(false);
  const shown = fields.filter((f) => showMissing || f.status !== "missing").sort((a, b) => a.label.localeCompare(b.label));
  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3">
        <div><CardTitle className="text-base">Extracted plan profile</CardTitle><CardDescription>Values the Document Analysis agent found, with the verbatim supporting text.</CardDescription></div>
        <Button size="sm" variant="ghost" onClick={() => setShowMissing(!showMissing)}>{showMissing ? "Hide" : "Show"} missing</Button>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader><TableRow><TableHead>Parameter</TableHead><TableHead>Value</TableHead><TableHead>Normalised</TableHead><TableHead>Evidence</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
          <TableBody>
            {shown.map((f) => (
              <TableRow key={f.parameter_key} className="align-top">
                <TableCell className="text-sm">{f.label}</TableCell>
                <TableCell className="font-mono text-xs">{f.value_number ?? (f.value_bool === null ? f.value_text ?? "—" : f.value_bool ? "Yes" : "No")} {f.unit ?? ""}</TableCell>
                <TableCell className="font-mono text-xs">{f.normalized_value !== null ? `${f.normalized_value.toLocaleString("en-IN")} ${f.normalized_unit}` : "—"}</TableCell>
                <TableCell className="max-w-sm whitespace-normal text-xs text-muted-foreground">{f.supporting_text ? `“${f.supporting_text}” (p.${f.page})` : "—"}</TableCell>
                <TableCell><Pill tone={f.status === "extracted" ? "pass" : f.status === "missing" ? "na" : "warn"}>{humanize(f.status)}</Pill></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
