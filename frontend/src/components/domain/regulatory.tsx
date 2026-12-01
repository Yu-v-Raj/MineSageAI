"use client";

import { useState } from "react";
import { BookOpen, FileText, Plus, RotateCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { EmptyState, Field } from "@/components/domain/common";
import { Dropzone } from "@/components/domain/dropzone";
import { PageViewer } from "@/components/domain/page-viewer";
import { Pill, ProcessingBadge } from "@/components/domain/status";
import { api } from "@/lib/api";
import { formatBytes, formatDate, humanize } from "@/lib/format";
import type { KnowledgeBase, RegulatoryDocument } from "@/lib/types";

export function KnowledgeBaseSelect({ kbs, value, onChange }: { kbs: KnowledgeBase[]; value: string | undefined; onChange: (v: string) => void }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="w-full sm:w-80"><SelectValue placeholder="Select a knowledge base" /></SelectTrigger>
      <SelectContent>
        {kbs.map((kb) => (
          <SelectItem key={kb.id} value={kb.id}>{kb.name}{kb.is_test ? " (synthetic test)" : ""} <span className="text-muted-foreground">· {kb.approved_provisions} approved</span></SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function CreateKnowledgeBaseDialog({ onCreated }: { onCreated: (kb: KnowledgeBase) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", jurisdiction: "", is_test: false });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline"><Plus /> New knowledge base</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Create knowledge base</DialogTitle>
          <DialogDescription>A named set of official regulatory documents that evaluations are run against (e.g. one jurisdiction and edition).</DialogDescription>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={async (e) => {
          e.preventDefault();
          try { const kb = await api.createKnowledgeBase(form); toast.success("Knowledge base created"); setOpen(false); onCreated(kb); }
          catch (err) { toast.error(err instanceof Error ? err.message : "Failed"); }
        }}>
          <Field label="Name"><Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Jurisdiction"><Input value={form.jurisdiction} onChange={(e) => setForm({ ...form, jurisdiction: e.target.value })} placeholder="e.g. State / national" /></Field>
          <Field label="Description"><Textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <label className="flex items-start gap-2 text-sm">
            <Checkbox className="mt-0.5" checked={form.is_test} onCheckedChange={(c) => setForm({ ...form, is_test: c === true })} />
            <span>Synthetic test knowledge base<span className="block text-xs text-muted-foreground">Evaluations and reports against it are labelled as tests, not real regulatory determinations.</span></span>
          </label>
          <DialogFooter><Button type="submit" disabled={!form.name.trim()}>Create</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function RegDocumentUpload({ kbId, documents, onUploaded }: { kbId: string; documents: RegulatoryDocument[]; onUploaded: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [meta, setMeta] = useState({ title: "", authority: "", document_type: "regulation", version_label: "", effective_date: "", supersedes_document_id: "" });
  const [progress, setProgress] = useState<number | null>(null);

  const submit = async () => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    Object.entries(meta).forEach(([k, v]) => v && form.append(k, v));
    setProgress(0);
    try {
      await api.uploadRegDocument(kbId, form, setProgress);
      toast.success("Uploaded. Text extraction and provision extraction are running on the server.");
      setFile(null);
      setMeta({ ...meta, title: "", version_label: "", effective_date: "", supersedes_document_id: "" });
      onUploaded();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  };

  return (
    <div className="grid gap-4">
      {file ? (
        <div className="flex items-center justify-between rounded-lg border px-3 py-2 text-sm">
          <span className="truncate">{file.name} · {formatBytes(file.size)}</span>
          <Button size="sm" variant="ghost" onClick={() => setFile(null)}>Change</Button>
        </div>
      ) : (
        <Dropzone multiple={false} onFiles={([f]) => { setFile(f); setMeta((m) => ({ ...m, title: m.title || f.name.replace(/\.(pdf|docx)$/i, "") })); }}
          hint="Official regulation, notification, guideline or amendment (PDF/DOCX)" />
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Title"><Input value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} required /></Field>
        <Field label="Issuing authority"><Input value={meta.authority} onChange={(e) => setMeta({ ...meta, authority: e.target.value })} /></Field>
        <Field label="Document type">
          <Select value={meta.document_type} onValueChange={(v) => setMeta({ ...meta, document_type: v })}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{["regulation", "notification", "guideline", "standard", "amendment"].map((t) => <SelectItem key={t} value={t}>{humanize(t)}</SelectItem>)}</SelectContent>
          </Select>
        </Field>
        <Field label="Version"><Input value={meta.version_label} onChange={(e) => setMeta({ ...meta, version_label: e.target.value })} placeholder="e.g. 2024 consolidated" /></Field>
        <Field label="Effective date"><Input type="date" value={meta.effective_date} onChange={(e) => setMeta({ ...meta, effective_date: e.target.value })} /></Field>
        <Field label="Supersedes (optional)">
          <Select value={meta.supersedes_document_id || "none"} onValueChange={(v) => setMeta({ ...meta, supersedes_document_id: v === "none" ? "" : v })}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Nothing</SelectItem>
              {documents.map((d) => <SelectItem key={d.id} value={d.id}>{d.title} {d.version_label && `(${d.version_label})`}</SelectItem>)}
            </SelectContent>
          </Select>
        </Field>
      </div>
      {progress !== null && <Progress value={progress} className="h-1" />}
      <div><Button onClick={submit} disabled={!file || !meta.title.trim() || progress !== null}>Upload regulation</Button></div>
    </div>
  );
}

export function RegDocumentsTable({ documents, canReview, onChanged }: { documents: RegulatoryDocument[]; canReview: boolean; onChanged: () => void }) {
  if (!documents.length) return <EmptyState icon={BookOpen} title="No regulatory documents" description="Upload official regulatory documents to build this knowledge base." />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Document</TableHead>
          <TableHead>Version / effective</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Processing</TableHead>
          <TableHead>Provisions</TableHead>
          <TableHead className="w-24" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {documents.map((d) => (
          <TableRow key={d.id}>
            <TableCell className="max-w-xs">
              <p className="font-medium">{d.title}</p>
              <p className="text-xs text-muted-foreground">{d.authority || "Authority not set"} · {humanize(d.document_type)} · {d.page_count ?? "?"} pages</p>
              {(d.processing_error || d.extraction_error) && <p className="mt-1 text-xs text-warn">{d.processing_error || d.extraction_error}</p>}
            </TableCell>
            <TableCell className="text-sm">
              <p>{d.version_label || "—"}</p>
              <p className="text-xs text-muted-foreground">{d.effective_date ? formatDate(d.effective_date, false) : "No date"}</p>
            </TableCell>
            <TableCell><Pill tone={d.status === "active" ? "pass" : "na"}>{humanize(d.status)}</Pill></TableCell>
            <TableCell className="space-y-1">
              <div><ProcessingBadge status={d.processing_status} /></div>
              <div><ProcessingBadge status={d.extraction_status} /></div>
            </TableCell>
            <TableCell className="text-xs">
              <p><span className="font-mono font-medium text-pass">{d.provision_counts.approved ?? 0}</span> approved</p>
              <p><span className="font-mono font-medium text-warn">{d.provision_counts.pending ?? 0}</span> pending</p>
              <p><span className="font-mono">{d.provision_counts.rejected ?? 0}</span> rejected</p>
            </TableCell>
            <TableCell>
              <div className="flex justify-end gap-1">
                <PageViewer title={d.title} load={() => api.regPages(d.id)} trigger={<Button size="icon-sm" variant="ghost" aria-label="View source text"><FileText /></Button>} />
                {canReview && (
                  <>
                    <Button size="icon-sm" variant="ghost" aria-label="Re-run extraction" onClick={async () => { await api.reextract(d.id); toast.info("Re-extraction started (pending provisions will be replaced)"); onChanged(); }}><RotateCw /></Button>
                    <AlertDialog>
                      <AlertDialogTrigger asChild><Button size="icon-sm" variant="ghost" className="text-fail hover:text-fail" aria-label="Delete document"><Trash2 /></Button></AlertDialogTrigger>
                      <AlertDialogContent>
                        <AlertDialogHeader>
                          <AlertDialogTitle>Delete “{d.title}”?</AlertDialogTitle>
                          <AlertDialogDescription>All provisions extracted from it will be deleted. Documents already used in evaluations cannot be deleted — mark them superseded or repealed instead.</AlertDialogDescription>
                        </AlertDialogHeader>
                        <AlertDialogFooter>
                          <AlertDialogCancel>Cancel</AlertDialogCancel>
                          <AlertDialogAction className="bg-destructive text-white hover:bg-destructive/90" onClick={async () => {
                            try { await api.deleteRegDocument(d.id); toast.success("Document deleted"); onChanged(); } catch (e) { toast.error(e instanceof Error ? e.message : "Delete failed"); }
                          }}>Delete</AlertDialogAction>
                        </AlertDialogFooter>
                      </AlertDialogContent>
                    </AlertDialog>
                  </>
                )}
              </div>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
