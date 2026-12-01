"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Play } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Disclaimer, ErrorState, Field, LoadingBlock, PageHeader } from "@/components/domain/common";
import { PlanUploader } from "@/components/domain/plans";
import { ProcessingBadge } from "@/components/domain/status";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useQuery } from "@/lib/hooks";
import type { EvaluationPreferences } from "@/lib/types";
import { cn } from "@/lib/utils";

const STEPS = ["Project", "Mining plans", "Knowledge base", "Preferences", "Review", "Start"];
const TIE_OPTIONS = [
  ["annual_production_capacity:desc", "Higher production capacity"],
  ["water_consumption:asc", "Lower water consumption"],
  ["energy_requirement:asc", "Lower power requirement"],
  ["workforce_total:desc", "Larger workforce (employment)"],
  ["mine_life:desc", "Longer mine life"],
];

function Wizard() {
  const router = useRouter();
  const search = useSearchParams();
  const [step, setStep] = useState(0);
  const [projectId, setProjectId] = useState<string | undefined>(search.get("project") ?? undefined);
  const [chosenPlanIds, setPlanIds] = useState<string[]>([]);
  const [kbId, setKbId] = useState<string>();
  const [name, setName] = useState("");
  const [prefs, setPrefs] = useState<EvaluationPreferences>({
    currency: "INR", horizon_years: 10, discount_rate_pct: 0, cost_tie_tolerance_pct: 2, cost_basis: "stated_total",
    tie_breakers: [{ parameter_key: "annual_production_capacity", direction: "desc" }, { parameter_key: "water_consumption", direction: "asc" }],
    exchange_rates: {},
  });
  const [starting, setStarting] = useState(false);

  const projects = useQuery(() => api.projects(), []);
  const plans = useQuery(() => (projectId ? api.plans(projectId) : Promise.resolve([])), [projectId], { enabled: !!projectId, pollMs: 3000 });
  const kbs = useQuery(() => api.knowledgeBases(), []);
  const system = useQuery(() => api.systemStatus(), []);
  // Only processed plans of the current project can be evaluated.
  const planIds = chosenPlanIds.filter((id) => plans.data?.some((p) => p.id === id && p.processing_status === "processed"));

  const project = projects.data?.find((p) => p.id === projectId);
  const kb = kbs.data?.find((k) => k.id === kbId);
  const selectedPlans = plans.data?.filter((p) => planIds.includes(p.id)) ?? [];
  const canNext = [!!projectId, planIds.length > 0, !!kb && kb.approved_provisions > 0, prefs.horizon_years > 0, true, true][step];

  const start = async () => {
    if (!projectId || !kbId) return;
    setStarting(true);
    try {
      const run = await api.createEvaluation({ project_id: projectId, knowledge_base_id: kbId, plan_ids: planIds, name: name || `${project?.name ?? "Evaluation"} — ${new Date().toLocaleDateString("en-IN")}`, preferences: prefs });
      toast.success("Evaluation started");
      router.push(`/evaluations/${run.id}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not start evaluation");
      setStarting(false);
    }
  };

  const tieValue = (i: number) => (prefs.tie_breakers[i] ? `${prefs.tie_breakers[i].parameter_key}:${prefs.tie_breakers[i].direction}` : "none");
  const setTie = (i: number, v: string) => {
    const list = [...prefs.tie_breakers];
    if (v === "none") list.splice(i, 1);
    else { const [parameter_key, direction] = v.split(":"); list[i] = { parameter_key, direction: direction as "asc" | "desc" }; }
    setPrefs({ ...prefs, tie_breakers: list });
  };

  return (
    <div className="space-y-6">
      <PageHeader title="New mining plan evaluation" description="Six agents will extract requirements, analyse each plan, check compliance, and rank only the eligible plans by cost." />

      <ol className="grid grid-cols-3 gap-2 sm:grid-cols-6" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button type="button" onClick={() => i < step && setStep(i)} disabled={i > step}
              className={cn("flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors",
                i === step ? "border-teal bg-accent text-accent-foreground" : i < step ? "bg-card hover:bg-muted" : "bg-card text-muted-foreground")}>
              <span className={cn("flex size-5 shrink-0 items-center justify-center rounded-full text-[10px] font-semibold",
                i < step ? "bg-teal text-white" : i === step ? "bg-primary text-primary-foreground" : "bg-muted")}>
                {i < step ? <Check className="size-3" /> : i + 1}
              </span>
              <span className="truncate font-medium">{s}</span>
            </button>
          </li>
        ))}
      </ol>

      <Card>
        <CardHeader>
          <CardTitle>{STEPS[step]}</CardTitle>
          <CardDescription>
            {[
              "Choose the project whose plans you want to compare.",
              "Select processed plans (upload more if needed). Each plan is evaluated independently.",
              "Pick the regulatory knowledge base. Only approved, in-force provisions are applied.",
              "Cost comparison settings. All eligible plans are compared on the same basis.",
              "Check everything before starting.",
              "Start the multi-agent evaluation.",
            ][step]}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {step === 0 && (projects.loading ? <LoadingBlock rows={1} /> : (
            <div className="grid gap-3 sm:grid-cols-2">
              {projects.data?.map((p) => (
                <button key={p.id} type="button" onClick={() => { setProjectId(p.id); setPlanIds([]); }}
                  className={cn("rounded-xl border p-4 text-left transition-colors hover:bg-muted/60", projectId === p.id && "border-teal ring-2 ring-teal/25")}>
                  <p className="font-medium">{p.name}</p>
                  <p className="text-xs text-muted-foreground">{p.plan_count} plan(s) · created {formatDate(p.created_at, false)}</p>
                </button>
              ))}
              {!projects.data?.length && <ErrorState message="No projects yet. Create one on the Projects page first." />}
            </div>
          ))}

          {step === 1 && projectId && (
            <div className="grid gap-6 lg:grid-cols-5">
              <div className="space-y-2 lg:col-span-3">
                {!plans.data?.length && <p className="text-sm text-muted-foreground">No plans uploaded yet.</p>}
                {plans.data?.map((p) => {
                  const ready = p.processing_status === "processed";
                  return (
                    <label key={p.id} className={cn("flex items-center gap-3 rounded-lg border px-3 py-2.5", !ready && "opacity-60")}>
                      <Checkbox disabled={!ready} checked={planIds.includes(p.id)}
                        onCheckedChange={(c) => setPlanIds(c ? [...planIds, p.id] : planIds.filter((x) => x !== p.id))} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{p.name}</p>
                        <p className="truncate text-xs text-muted-foreground">{p.file_name} · {p.page_count ?? "?"} pages</p>
                      </div>
                      <ProcessingBadge status={p.processing_status} />
                    </label>
                  );
                })}
              </div>
              <div className="lg:col-span-2"><PlanUploader projectId={projectId} onUploaded={plans.reload} /></div>
            </div>
          )}

          {step === 2 && (
            <div className="grid gap-3 sm:grid-cols-2">
              {kbs.data?.map((k) => (
                <button key={k.id} type="button" onClick={() => setKbId(k.id)} disabled={k.approved_provisions === 0}
                  className={cn("rounded-xl border p-4 text-left transition-colors hover:bg-muted/60 disabled:cursor-not-allowed disabled:opacity-60", kbId === k.id && "border-teal ring-2 ring-teal/25")}>
                  <p className="font-medium">{k.name}{k.is_test && <span className="ml-2 rounded-full bg-warn-bg px-2 py-0.5 text-[11px] text-warn">Synthetic test</span>}</p>
                  <p className="text-xs text-muted-foreground">{k.jurisdiction || "No jurisdiction"} · {k.document_count} document(s)</p>
                  <p className="mt-2 text-xs"><span className="font-mono font-semibold text-pass">{k.approved_provisions}</span> approved ·{" "}
                    <span className="font-mono text-warn">{k.pending_provisions}</span> pending review</p>
                  {k.approved_provisions === 0 && <p className="mt-1 text-xs text-fail">No approved provisions — cannot be used yet.</p>}
                </button>
              ))}
              {!kbs.data?.length && <ErrorState message="No knowledge base available. A reviewer must upload and approve regulations first." />}
            </div>
          )}

          {step === 3 && (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Evaluation name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Optional" /></Field>
              <Field label="Currency" hint="All costs are normalised to this currency.">
                <Select value={prefs.currency} onValueChange={(v) => setPrefs({ ...prefs, currency: v })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>{["INR", "USD", "EUR"].map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent>
                </Select>
              </Field>
              <Field label="Cost basis for ranking" hint="The other figure is still shown as a cross-check.">
                <Select value={prefs.cost_basis} onValueChange={(v) => setPrefs({ ...prefs, cost_basis: v as EvaluationPreferences["cost_basis"] })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="stated_total">Plan&apos;s stated total cost</SelectItem>
                    <SelectItem value="computed">Capex + opex over the horizon</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Comparison horizon (years)" hint="Used for capex + opex totals (cross-check, or ranking when that basis is chosen).">
                <Input type="number" min={1} max={100} value={prefs.horizon_years} onChange={(e) => setPrefs({ ...prefs, horizon_years: Number(e.target.value) })} />
              </Field>
              <Field label="Discount rate (%)" hint="0 = undiscounted.">
                <Input type="number" min={0} max={50} step="0.5" value={prefs.discount_rate_pct} onChange={(e) => setPrefs({ ...prefs, discount_rate_pct: Number(e.target.value) })} />
              </Field>
              <Field label="Cost tie tolerance (%)" hint="Plans within this margin of the cheapest are compared on technical tie-breakers.">
                <Input type="number" min={0} max={25} step="0.5" value={prefs.cost_tie_tolerance_pct} onChange={(e) => setPrefs({ ...prefs, cost_tie_tolerance_pct: Number(e.target.value) })} />
              </Field>
              {[0, 1].map((i) => (
                <Field key={i} label={`Tie-breaker ${i + 1}`}>
                  <Select value={tieValue(i)} onValueChange={(v) => setTie(i, v)}>
                    <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      {TIE_OPTIONS.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </Field>
              ))}
            </div>
          )}

          {(step === 4 || step === 5) && (
            <div className="space-y-4">
              <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
                <div><dt className="text-muted-foreground">Project</dt><dd className="font-medium">{project?.name}</dd></div>
                <div><dt className="text-muted-foreground">Knowledge base</dt><dd className="font-medium">{kb?.name} ({kb?.approved_provisions} approved provisions)</dd></div>
                <div className="sm:col-span-2"><dt className="text-muted-foreground">Mining plans ({selectedPlans.length})</dt><dd className="font-medium">{selectedPlans.map((p) => p.name).join(", ")}</dd></div>
                <div className="sm:col-span-2"><dt className="text-muted-foreground">Cost basis</dt>
                  <dd>{prefs.cost_basis === "stated_total" ? "Ranked on each plan's stated total cost" : "Ranked on capex + opex over the horizon"}; {prefs.currency}, {prefs.horizon_years}-year horizon, {prefs.discount_rate_pct}% discount, ties within {prefs.cost_tie_tolerance_pct}% broken by{" "}
                    {prefs.tie_breakers.map((t) => TIE_OPTIONS.find(([v]) => v === `${t.parameter_key}:${t.direction}`)?.[1]).join(", then ") || "nothing"}</dd></div>
              </dl>
              {system.data && !system.data.llm_configured && <ErrorState message="The server has no LLM configured; the run will fail at initialisation." />}
              <Disclaimer />
            </div>
          )}
        </CardContent>
      </Card>

      <div className="flex justify-between">
        <Button variant="outline" onClick={() => setStep(step - 1)} disabled={step === 0}><ArrowLeft /> Back</Button>
        {step < 5 ? (
          <Button onClick={() => setStep(step + 1)} disabled={!canNext}>Next <ArrowRight /></Button>
        ) : (
          <Button size="lg" onClick={start} disabled={starting}><Play /> {starting ? "Starting…" : "Start evaluation"}</Button>
        )}
      </div>
    </div>
  );
}

export default function NewEvaluationPage() {
  return <Suspense fallback={<LoadingBlock />}><Wizard /></Suspense>;
}
