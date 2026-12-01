"use client";

import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Calculator, TriangleAlert } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState } from "@/components/domain/common";
import { ComplianceBadge, Pill } from "@/components/domain/status";
import { formatMoney, formatNumber } from "@/lib/format";
import type { Results } from "@/lib/types";

const crore = (v: number | null | undefined) => (v === null || v === undefined ? null : Number((v / 1e7).toFixed(2)));

export function CostView({ results }: { results: Results }) {
  const cost = results.cost;
  const excluded = results.run.plans.filter((p) => p.eligible === false);
  const cur = cost?.currency ?? "INR";
  const toUnit = (v: number | null | undefined) => (cur === "INR" ? crore(v) : v ?? null);
  const unitLabel = cur === "INR" ? "₹ crore" : cur;

  const chart = (cost?.plans ?? []).filter((p) => p.complete).map((p) => ({
    name: p.plan_name, "Total cost (ranked)": toUnit(p.total_cost), Capex: toUnit(p.capex),
  }));

  return (
    <div className="space-y-6">
      {!cost ? (
        <EmptyState icon={Calculator} title="No cost comparison"
          description={results.run.status === "completed" ? "No plan passed the mandatory compliance gate, so cost was not compared." : "Cost comparison runs after the compliance gate."} />
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Eligible candidates</CardTitle>
              <CardDescription>{cost.ranking_basis}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {chart.length > 0 && (
                <div className="h-72 w-full" role="img" aria-label="Cost comparison chart">
                  <ResponsiveContainer>
                    <BarChart data={chart} margin={{ left: 8, right: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
                      <XAxis dataKey="name" tick={{ fontSize: 12, fill: "var(--muted-foreground)" }} />
                      <YAxis tick={{ fontSize: 12, fill: "var(--muted-foreground)" }} label={{ value: unitLabel, angle: -90, position: "insideLeft", fontSize: 11, fill: "var(--muted-foreground)" }} />
                      <Tooltip cursor={{ fill: "var(--muted)", opacity: 0.6 }} contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }} formatter={(v) => `${v} ${unitLabel}`} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="Total cost (ranked)" fill="var(--chart-1)" maxBarSize={72} radius={[4, 4, 0, 0]} />
                      <Bar dataKey="Capex" fill="var(--chart-2)" maxBarSize={72} radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Rank</TableHead><TableHead>Plan</TableHead>
                    <TableHead className="text-right">Capex</TableHead><TableHead className="text-right">Opex / yr</TableHead>
                    <TableHead className="text-right">Total cost</TableHead><TableHead className="text-right">Cost / tonne</TableHead>
                    <TableHead className="text-right">Capacity (tpa)</TableHead><TableHead className="text-right">Water (KLD)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {cost.plans.map((p) => (
                    <TableRow key={p.plan_id} className="align-top">
                      <TableCell className="font-mono">{p.rank ?? "—"}</TableCell>
                      <TableCell>
                        <p className="font-medium">{p.plan_name}</p>
                        {!p.complete && <p className="mt-1 flex gap-1 text-xs text-warn"><TriangleAlert className="mt-0.5 size-3 shrink-0" />Incomplete: {p.missing_items.join("; ")}</p>}
                        {cost.tied_plan_ids.includes(p.plan_id) && <Pill tone="info" className="mt-1">Cost tie</Pill>}
                        {p.cost_basis === "stated_total" && <Pill tone="info" icon={false} className="mt-1">Plan&apos;s stated total</Pill>}
                        {p.cost_basis === "computed" && <Pill tone="info" icon={false} className="mt-1">Capex + opex × {cost.horizon_years}y</Pill>}
                        {p.notes.map((n, i) => <p key={i} className="mt-1 text-[11px] text-muted-foreground">{n}</p>)}
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{formatMoney(p.capex, cur)}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{formatMoney(p.opex_annual, cur)}</TableCell>
                      <TableCell className="text-right font-mono font-semibold tabular-nums">{formatMoney(p.total_cost, cur)}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{p.cost_per_tonne ? formatNumber(p.cost_per_tonne, 0) : "—"}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{formatNumber(p.technical_metrics.annual_production_capacity_tpa as number | null, 0)}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{formatNumber(p.technical_metrics.water_consumption_kld as number | null, 1)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {cost.tie_break_explanation && <p className="text-xs text-muted-foreground">{cost.tie_break_explanation}</p>}
              {cost.commentary && (
                <div className="rounded-lg bg-muted/60 p-4 text-sm">
                  <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Agent commentary (interprets the computed figures)</p>
                  {cost.commentary}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">Technical comparison</CardTitle></CardHeader>
            <CardContent>
              <Table>
                <TableHeader><TableRow><TableHead>Plan</TableHead><TableHead>Method</TableHead><TableHead className="text-right">Mine life (y)</TableHead><TableHead className="text-right">Water (L / tonne)</TableHead><TableHead className="text-right">Power (kW)</TableHead><TableHead className="text-right">Workforce</TableHead><TableHead className="text-right">Lease (ha)</TableHead></TableRow></TableHeader>
                <TableBody>
                  {cost.plans.map((p) => (
                    <TableRow key={p.plan_id}>
                      <TableCell className="font-medium">{p.plan_name}</TableCell>
                      <TableCell className="text-xs">{(p.technical_metrics.mining_method as string) ?? "—"}</TableCell>
                      <TableCell className="text-right font-mono">{formatNumber(p.technical_metrics.mine_life_years as number | null, 1)}</TableCell>
                      <TableCell className="text-right font-mono">{formatNumber(p.technical_metrics.water_intensity_litres_per_tonne as number | null, 0)}</TableCell>
                      <TableCell className="text-right font-mono">{formatNumber(p.technical_metrics.energy_requirement_kw as number | null, 0)}</TableCell>
                      <TableCell className="text-right font-mono">{formatNumber(p.technical_metrics.workforce_total as number | null, 0)}</TableCell>
                      <TableCell className="text-right font-mono">{formatNumber(p.technical_metrics.lease_area_ha as number | null, 2)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}

      {excluded.length > 0 && (
        <Card className="border-fail/30">
          <CardHeader>
            <CardTitle className="text-base">Excluded by the compliance gate</CardTitle>
            <CardDescription>These plans were never considered for cost optimisation, regardless of price.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {excluded.map((p) => {
              const rej = results.recommendation?.rejected.find((r) => r.plan_id === p.id);
              return (
                <div key={p.id} className="rounded-lg border p-3">
                  <div className="flex items-center gap-2"><span className="font-medium">{p.name}</span>{p.overall_status && <ComplianceBadge status={p.overall_status} />}</div>
                  <ul className="mt-1.5 list-disc pl-5 text-xs text-muted-foreground">{(rej?.reasons ?? []).slice(0, 8).map((r, i) => <li key={i}>{r}</li>)}</ul>
                </div>
              );
            })}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
