"use client";

import { Ban, CircleHelp, Trophy, TriangleAlert } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Disclaimer, EmptyState } from "@/components/domain/common";
import { ComplianceBadge, Pill } from "@/components/domain/status";
import { formatMoney } from "@/lib/format";
import type { Results } from "@/lib/types";
import { cn } from "@/lib/utils";

export function RecommendationView({ results }: { results: Results }) {
  const rec = results.recommendation;
  if (!rec) return <EmptyState icon={CircleHelp} title="No recommendation yet" description={results.run.status === "failed" ? `The run failed: ${results.run.error}` : "The Decision agent runs last."} />;
  const cur = results.cost?.currency ?? "INR";
  const best = results.cost?.plans.find((p) => p.plan_id === rec.recommended_plan_id);
  const bestComp = rec.recommended_plan_id ? results.compliance[rec.recommended_plan_id] : undefined;
  const supporting = bestComp?.results.filter((r) => r.mandatory && r.status === "PASS").slice(0, 8) ?? [];

  return (
    <div className="space-y-6">
      <Disclaimer />
      <Card className={cn("overflow-hidden", rec.outcome === "RECOMMENDED" ? "border-pass/40" : rec.outcome === "NO_ELIGIBLE_PLAN" ? "border-fail/40" : "border-warn/40")}>
        <div className={cn("flex items-center gap-4 px-6 py-6", rec.outcome === "RECOMMENDED" ? "bg-pass-bg" : rec.outcome === "NO_ELIGIBLE_PLAN" ? "bg-fail-bg" : "bg-warn-bg")}>
          <span className={cn("rounded-xl p-3", rec.outcome === "RECOMMENDED" ? "bg-pass text-white" : rec.outcome === "NO_ELIGIBLE_PLAN" ? "bg-fail text-white" : "bg-warn text-white")}>
            {rec.outcome === "RECOMMENDED" ? <Trophy className="size-6" /> : rec.outcome === "NO_ELIGIBLE_PLAN" ? <Ban className="size-6" /> : <TriangleAlert className="size-6" />}
          </span>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {rec.outcome === "RECOMMENDED" ? "Recommended mining plan" : "Outcome"}
            </p>
            <p className="text-2xl font-semibold tracking-tight">
              {rec.outcome === "RECOMMENDED" ? rec.recommended_plan_name : rec.outcome === "NO_ELIGIBLE_PLAN" ? "NO ELIGIBLE PLAN" : "Insufficient cost data"}
            </p>
            {best && <p className="mt-0.5 text-sm text-muted-foreground">Total estimated cost {formatMoney(best.total_cost, cur)} over {results.cost?.horizon_years} years</p>}
          </div>
        </div>
        <CardContent className="grid gap-6 pt-6 lg:grid-cols-3">
          <div className="space-y-4 lg:col-span-2">
            <section>
              <h3 className="mb-1 text-sm font-semibold">Why</h3>
              <p className="text-sm">{rec.rationale}</p>
            </section>
            <section>
              <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold">Explanation <Pill tone="na" icon={false}>{rec.narrative_source === "llm" ? "Written by Decision agent from computed facts" : "Deterministic template"}</Pill></h3>
              <p className="whitespace-pre-line text-sm text-foreground/90">{rec.narrative}</p>
            </section>
          </div>
          <div className="space-y-4">
            {rec.savings.length > 0 && (
              <section>
                <h3 className="mb-2 text-sm font-semibold">Savings vs other eligible plans</h3>
                <ul className="space-y-2">
                  {rec.savings.map((s) => (
                    <li key={s.vs_plan_id} className="flex justify-between rounded-lg border px-3 py-2 text-sm">
                      <span>vs {s.vs_plan_name}</span>
                      <span className="font-mono font-semibold text-pass">{formatMoney(s.amount, cur)} <span className="text-xs text-muted-foreground">({s.pct}%)</span></span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {rec.strengths.length > 0 && (
              <section>
                <h3 className="mb-2 text-sm font-semibold">Technical strengths</h3>
                <ul className="list-disc space-y-1 pl-5 text-sm">{rec.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul>
              </section>
            )}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-base">Risks & unresolved uncertainties</CardTitle><CardDescription>Items a qualified reviewer should verify.</CardDescription></CardHeader>
          <CardContent>
            {[...rec.uncertainties, ...results.warnings].length === 0 ? <p className="text-sm text-muted-foreground">None recorded.</p> : (
              <ul className="space-y-2 text-sm">
                {[...rec.uncertainties, ...results.warnings].map((u, i) => (
                  <li key={i} className="flex gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" /><span>{u}</span></li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">Supporting regulatory evidence</CardTitle><CardDescription>Mandatory provisions the recommended plan satisfies.</CardDescription></CardHeader>
          <CardContent>
            {!supporting.length ? <p className="text-sm text-muted-foreground">No plan recommended.</p> : (
              <ul className="space-y-2 text-sm">
                {supporting.map((r) => {
                  const p = results.provisions[r.provision_id];
                  return (
                    <li key={r.id} className="rounded-lg border px-3 py-2">
                      <p><span className="font-mono text-xs">{r.requirement_code}</span> · {p?.title}</p>
                      <p className="text-xs text-muted-foreground">{p?.document_title}, {p?.section_ref ?? ""} p.{p?.page_number ?? "?"} — {r.reasoning.slice(0, 140)}</p>
                    </li>
                  );
                })}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle className="text-base">All evaluated plans</CardTitle></CardHeader>
        <CardContent>
          <Table>
            <TableHeader><TableRow><TableHead>Plan</TableHead><TableHead>Compliance</TableHead><TableHead className="text-right">Mandatory fail</TableHead><TableHead className="text-right">Insufficient</TableHead><TableHead>Eligible</TableHead><TableHead className="text-right">Total cost</TableHead><TableHead>Decision</TableHead></TableRow></TableHeader>
            <TableBody>
              {results.run.plans.map((p) => {
                const c = results.compliance[p.id];
                const cp = results.cost?.plans.find((x) => x.plan_id === p.id);
                const rej = rec.rejected.find((r) => r.plan_id === p.id);
                return (
                  <TableRow key={p.id} className={cn(p.id === rec.recommended_plan_id && "bg-pass-bg/60")}>
                    <TableCell className="font-medium">{p.name}</TableCell>
                    <TableCell>{c ? <ComplianceBadge status={c.overall_status} /> : "—"}</TableCell>
                    <TableCell className="text-right font-mono">{c?.mandatory_counts.FAIL ?? "—"}</TableCell>
                    <TableCell className="text-right font-mono">{c?.mandatory_counts.INSUFFICIENT_INFORMATION ?? "—"}</TableCell>
                    <TableCell>{p.eligible ? <Pill tone="pass">Yes</Pill> : <Pill tone="fail">No</Pill>}</TableCell>
                    <TableCell className="text-right font-mono">{formatMoney(cp?.total_cost, cur)}</TableCell>
                    <TableCell className="max-w-xs whitespace-normal text-xs">{p.id === rec.recommended_plan_id ? <strong>Recommended</strong> : rej ? `${rej.stage}: ${rej.reasons[0] ?? ""}` : "—"}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
