"use client";

import { useState } from "react";
import { FileText, RotateCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Dropzone } from "@/components/domain/dropzone";
import { EmptyState } from "@/components/domain/common";
import { ProcessingBadge } from "@/components/domain/status";
import { PageViewer } from "@/components/domain/page-viewer";
import { api } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";
import type { MiningPlan } from "@/lib/types";

interface UploadItem { name: string; progress: number; error?: string; done?: boolean }

export function PlanUploader({ projectId, onUploaded }: { projectId: string; onUploaded: () => void }) {
  const [items, setItems] = useState<UploadItem[]>([]);
  const upload = async (files: File[]) => {
    setItems((prev) => [...prev, ...files.map((f) => ({ name: f.name, progress: 0 }))]);
    await Promise.all(files.map(async (file) => {
      const update = (patch: Partial<UploadItem>) => setItems((prev) => prev.map((i) => (i.name === file.name ? { ...i, ...patch } : i)));
      try {
        await api.uploadPlan(projectId, file, (p) => update({ progress: p }));
        update({ progress: 100, done: true });
        onUploaded();
      } catch (e) {
        update({ error: e instanceof Error ? e.message : "Upload failed" });
      }
    }));
  };
  return (
    <div className="space-y-3">
      <Dropzone onFiles={upload} hint="PDF or DOCX mining plans — several at once is fine" />
      {items.length > 0 && (
        <ul className="space-y-2">
          {items.map((i) => (
            <li key={i.name} className="rounded-lg border px-3 py-2 text-sm">
              <div className="flex items-center justify-between gap-3">
                <span className="truncate">{i.name}</span>
                <span className={i.error ? "text-xs text-fail" : "text-xs text-muted-foreground"}>
                  {i.error ? i.error : i.done ? "Uploaded — processing on server" : `${i.progress}%`}
                </span>
              </div>
              {!i.error && !i.done && <Progress value={i.progress} className="mt-2 h-1" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function PlansTable({ plans, onChanged }: { plans: MiningPlan[]; onChanged: () => void }) {
  if (!plans.length) return <EmptyState icon={FileText} title="No mining plans" description="Upload the mining plan documents you want to compare." />;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Plan</TableHead>
          <TableHead>Status</TableHead>
          <TableHead className="text-right">Pages</TableHead>
          <TableHead className="text-right">Size</TableHead>
          <TableHead>Uploaded</TableHead>
          <TableHead className="w-28" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {plans.map((p) => (
          <TableRow key={p.id}>
            <TableCell>
              <p className="font-medium">{p.name}</p>
              <p className="text-xs text-muted-foreground">{p.file_name}</p>
              {p.processing_error && <p className="mt-1 max-w-md text-xs text-warn">{p.processing_error}</p>}
            </TableCell>
            <TableCell><ProcessingBadge status={p.processing_status} /></TableCell>
            <TableCell className="text-right font-mono tabular-nums">{p.page_count ?? "—"}</TableCell>
            <TableCell className="text-right font-mono tabular-nums">{formatBytes(p.file_size)}</TableCell>
            <TableCell className="text-xs text-muted-foreground">{formatDate(p.created_at)}</TableCell>
            <TableCell>
              <div className="flex justify-end gap-1">
                {p.processing_status === "processed" && (
                  <PageViewer title={p.name} load={() => api.planPages(p.id)} trigger={<Button size="icon-sm" variant="ghost" aria-label="Preview text"><FileText /></Button>} />
                )}
                {(p.processing_status === "failed" || p.processing_status === "ocr_required") && (
                  <Button size="icon-sm" variant="ghost" aria-label="Reprocess" onClick={async () => { await api.reprocessPlan(p.id); toast.info("Reprocessing started"); onChanged(); }}>
                    <RotateCw />
                  </Button>
                )}
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button size="icon-sm" variant="ghost" className="text-fail hover:text-fail" aria-label="Delete plan"><Trash2 /></Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Delete {p.name}?</AlertDialogTitle>
                      <AlertDialogDescription>The file and its extracted text will be removed. Plans used in past evaluations cannot be deleted.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancel</AlertDialogCancel>
                      <AlertDialogAction className="bg-destructive text-white hover:bg-destructive/90" onClick={async () => {
                        try { await api.deletePlan(p.id); toast.success("Plan deleted"); onChanged(); } catch (e) { toast.error(e instanceof Error ? e.message : "Delete failed"); }
                      }}>Delete</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </div>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
