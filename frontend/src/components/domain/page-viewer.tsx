"use client";

import { useEffect, useRef, useState } from "react";
import { ScanText } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import type { Page } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Shows the stored, extracted text of a document page by page (the exact text agents and evidence checks used). */
export function PageViewer({ title, load, trigger, focusPage, highlight }: {
  title: string; load: () => Promise<Page[]>; trigger: React.ReactNode; focusPage?: number | null; highlight?: string | null;
}) {
  const [pages, setPages] = useState<Page[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const focusRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open || pages) return;
    load().then(setPages).catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [open, pages, load]);

  useEffect(() => {
    if (pages && focusRef.current) focusRef.current.scrollIntoView({ block: "start" });
  }, [pages]);

  const render = (text: string) => {
    if (!highlight) return text;
    const idx = text.toLowerCase().indexOf(highlight.toLowerCase().slice(0, 60));
    if (idx < 0) return text;
    const end = idx + highlight.length;
    return (<>{text.slice(0, idx)}<mark className="rounded bg-warn-bg px-0.5 text-foreground">{text.slice(idx, end)}</mark>{text.slice(end)}</>);
  };

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>{trigger}</SheetTrigger>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>{title}</SheetTitle>
          <SheetDescription>Extracted text as stored and used by the agents{focusPage ? ` — page ${focusPage}` : ""}.</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {error && <p className="text-sm text-fail">{error}</p>}
          {!pages && !error && <Skeleton className="h-64 w-full" />}
          {pages?.length === 0 && <p className="text-sm text-muted-foreground">No text stored for this document.</p>}
          {pages?.map((p) => (
            <div key={p.page_number} ref={p.page_number === focusPage ? focusRef : undefined}
              className={cn("rounded-lg border p-4", p.page_number === focusPage && "border-teal ring-2 ring-teal/20")}>
              <p className="mb-2 flex items-center gap-2 text-xs font-medium text-muted-foreground">
                Page {p.page_number}{p.ocr && <span className="inline-flex items-center gap-1"><ScanText className="size-3" /> OCR</span>}
              </p>
              <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">{p.page_number === focusPage ? render(p.text) : p.text}</pre>
            </div>
          ))}
        </div>
      </SheetContent>
    </Sheet>
  );
}
