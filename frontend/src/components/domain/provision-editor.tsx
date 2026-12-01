"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { Field } from "@/components/domain/common";
import { api } from "@/lib/api";
import { humanize } from "@/lib/format";
import type { Parameter, Provision, ProvisionWrite, RegulatoryDocument } from "@/lib/types";

const CATEGORIES = ["safety", "environment", "land_use", "water", "operations", "equipment", "reclamation", "financial", "other"];
const COMPARATORS = [["lte", "≤ at most"], ["lt", "< less than"], ["gte", "≥ at least"], ["gt", "> more than"], ["eq", "= equal"], ["between", "between"]];
const NONE = "__none";

const EMPTY: ProvisionWrite = {
  title: "", exact_text: "", category: "other", mandatory: true, requirement_type: "qualitative", parameter_key: null, comparator: null,
  threshold_value: null, threshold_value_max: null, unit: null, required_parameters: null, applicability_text: null, applicability_condition: null, section_ref: null,
  page_number: null, effective_date: null, status: "active", supersedes_provision_id: null, interpretation_notes: null, ambiguous: false,
};

export function formatGroups(groups: string[][] | null): string {
  return (groups ?? []).map((g) => g.join(" | ")).join("\n");
}

function parseGroups(text: string): string[][] | null {
  const groups = text.split("\n").map((l) => l.split("|").map((k) => k.trim()).filter(Boolean)).filter((g) => g.length);
  return groups.length ? groups : null;
}

function toWrite(p: Provision): ProvisionWrite {
  const w = { ...EMPTY };
  (Object.keys(EMPTY) as (keyof ProvisionWrite)[]).forEach((k) => { (w as Record<string, unknown>)[k] = p[k]; });
  return w;
}

export function ProvisionEditor({ provision, kbId, documents, parameters, allProvisions, trigger, onSaved }: {
  provision?: Provision; kbId: string; documents: RegulatoryDocument[]; parameters: Parameter[]; allProvisions: Provision[];
  trigger: React.ReactNode; onSaved: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [v, setV] = useState<ProvisionWrite>(provision ? toWrite(provision) : EMPTY);
  const [docId, setDocId] = useState<string>(documents[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [groupsText, setGroupsText] = useState(formatGroups(provision?.required_parameters ?? null));
  const set = <K extends keyof ProvisionWrite>(k: K, val: ProvisionWrite[K]) => setV((prev) => ({ ...prev, [k]: val }));
  const num = (s: string) => (s === "" ? null : Number(s));
  const params = parameters.filter((p) => (v.requirement_type === "boolean_requirement" ? p.value_type === "boolean" : p.value_type === "number"));
  const selectedParam = parameters.find((p) => p.key === v.parameter_key);

  const save = async () => {
    setBusy(true);
    try {
      const body = { ...v, comparator: v.requirement_type === "boolean_requirement" ? "is_true" : v.comparator };
      if (body.requirement_type === "qualitative" || body.requirement_type === "completeness_check")
        Object.assign(body, { parameter_key: null, comparator: null, threshold_value: null, threshold_value_max: null });
      if (body.requirement_type !== "completeness_check") body.required_parameters = null;
      if (provision) await api.updateProvision(provision.id, body);
      else await api.createProvision(kbId, { ...body, document_id: docId });
      toast.success(provision ? "Saved — provision returned to pending review" : "Provision created (pending review)");
      setOpen(false);
      onSaved();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet open={open} onOpenChange={(o) => {
      setOpen(o);
      if (o) { setV(provision ? toWrite(provision) : EMPTY); setGroupsText(formatGroups(provision?.required_parameters ?? null)); }
    }}>
      <SheetTrigger asChild>{trigger}</SheetTrigger>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{provision ? `Edit ${provision.requirement_code}` : "New provision"}</SheetTitle>
          <SheetDescription>
            {provision ? "Any edit increments the version and requires re-approval." : "Manually authored provisions must cite a source document and still need approval."}
          </SheetDescription>
        </SheetHeader>
        <div className="grid gap-4 px-4">
          {!provision && (
            <Field label="Source document">
              <Select value={docId} onValueChange={setDocId}>
                <SelectTrigger className="w-full"><SelectValue placeholder="Select document" /></SelectTrigger>
                <SelectContent>{documents.map((d) => <SelectItem key={d.id} value={d.id}>{d.title}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
          )}
          <Field label="Title"><Input value={v.title} onChange={(e) => set("title", e.target.value)} /></Field>
          <Field label="Exact text (verbatim from the official document)">
            <Textarea rows={4} value={v.exact_text} onChange={(e) => set("exact_text", e.target.value)} className="font-mono text-xs" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Section"><Input value={v.section_ref ?? ""} onChange={(e) => set("section_ref", e.target.value || null)} /></Field>
            <Field label="Page"><Input type="number" value={v.page_number ?? ""} onChange={(e) => set("page_number", num(e.target.value))} /></Field>
            <Field label="Category">
              <Select value={v.category} onValueChange={(x) => set("category", x)}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>{CATEGORIES.map((c) => <SelectItem key={c} value={c}>{humanize(c)}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
            <Field label="Status">
              <Select value={v.status} onValueChange={(x) => set("status", x)}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>{["active", "superseded", "repealed"].map((c) => <SelectItem key={c} value={c}>{humanize(c)}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm"><Checkbox checked={v.mandatory} onCheckedChange={(c) => set("mandatory", c === true)} /> Mandatory requirement (gates eligibility)</label>

          <Field label="Check type" hint="Numeric and yes/no checks are evaluated deterministically in Python; qualitative ones by the Compliance agent with verified quotes.">
            <Select value={v.requirement_type} onValueChange={(x) => set("requirement_type", x)}>
              <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="numeric_threshold">Numeric threshold (deterministic)</SelectItem>
                <SelectItem value="boolean_requirement">Required element present (deterministic)</SelectItem>
                <SelectItem value="completeness_check">Information must be stated (deterministic completeness check)</SelectItem>
                <SelectItem value="qualitative">Qualitative (AI-judged, evidence required)</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          {v.requirement_type === "completeness_check" && (
            <Field label="Required information" hint={`One line per required item; separate alternatives with "|". Keys: ${parameters.map((p) => p.key).join(", ")}`}>
              <Textarea rows={3} className="font-mono text-xs" value={groupsText}
                onChange={(e) => { setGroupsText(e.target.value); set("required_parameters", parseGroups(e.target.value)); }}
                placeholder={"annual_production_capacity\ntotal_project_cost | capex | opex_annual"} />
            </Field>
          )}
          {(v.requirement_type === "numeric_threshold" || v.requirement_type === "boolean_requirement") && (
            <div className="grid gap-3 rounded-lg border bg-muted/40 p-3">
              <Field label="Parameter">
                <Select value={v.parameter_key ?? NONE} onValueChange={(x) => set("parameter_key", x === NONE ? null : x)}>
                  <SelectTrigger className="w-full"><SelectValue placeholder="Select parameter" /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NONE}>—</SelectItem>
                    {params.map((p) => <SelectItem key={p.key} value={p.key}>{p.label} ({p.canonical_unit})</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              {v.requirement_type === "numeric_threshold" && (
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Comparator">
                    <Select value={v.comparator ?? NONE} onValueChange={(x) => set("comparator", x === NONE ? null : x)}>
                      <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                      <SelectContent><SelectItem value={NONE}>—</SelectItem>{COMPARATORS.map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
                    </Select>
                  </Field>
                  <Field label="Unit" hint={selectedParam ? `Canonical: ${selectedParam.canonical_unit}` : undefined}>
                    <Input value={v.unit ?? ""} onChange={(e) => set("unit", e.target.value || null)} />
                  </Field>
                  <Field label={v.comparator === "between" ? "Minimum" : "Threshold"}><Input type="number" step="any" value={v.threshold_value ?? ""} onChange={(e) => set("threshold_value", num(e.target.value))} /></Field>
                  {v.comparator === "between" && <Field label="Maximum"><Input type="number" step="any" value={v.threshold_value_max ?? ""} onChange={(e) => set("threshold_value_max", num(e.target.value))} /></Field>}
                </div>
              )}
            </div>
          )}
          <Field label="Applicability wording (verbatim, optional)"><Textarea rows={2} value={v.applicability_text ?? ""} onChange={(e) => set("applicability_text", e.target.value || null)} /></Field>
          <Field label="Supersedes provision (optional)">
            <Select value={v.supersedes_provision_id ?? NONE} onValueChange={(x) => set("supersedes_provision_id", x === NONE ? null : x)}>
              <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={NONE}>Nothing</SelectItem>
                {allProvisions.filter((p) => p.id !== provision?.id).map((p) => <SelectItem key={p.id} value={p.id}>{p.requirement_code} — {p.title}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Interpretation notes (not law)"><Textarea rows={2} value={v.interpretation_notes ?? ""} onChange={(e) => set("interpretation_notes", e.target.value || null)} /></Field>
          <label className="flex items-center gap-2 text-sm"><Checkbox checked={v.ambiguous} onCheckedChange={(c) => set("ambiguous", c === true)} /> Flag as ambiguous</label>
        </div>
        <SheetFooter>
          <Button onClick={save} disabled={busy || !v.title.trim() || !v.exact_text.trim() || (!provision && !docId)}>{busy ? "Saving…" : "Save"}</Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}
