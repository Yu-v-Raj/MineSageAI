"use client";

import { useRef, useState } from "react";
import { FileUp } from "lucide-react";
import { cn } from "@/lib/utils";

const ACCEPT = ".pdf,.docx";

export function Dropzone({ onFiles, multiple = true, disabled, hint }: {
  onFiles: (files: File[]) => void; multiple?: boolean; disabled?: boolean; hint?: string;
}) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const accept = (list: FileList | null) => {
    if (!list) return;
    const files = Array.from(list).filter((f) => /\.(pdf|docx)$/i.test(f.name));
    if (files.length) onFiles(multiple ? files : files.slice(0, 1));
  };

  return (
    <div
      role="button"
      tabIndex={0}
      aria-disabled={disabled}
      onClick={() => !disabled && input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !disabled && input.current?.click()}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) accept(e.dataTransfer.files); }}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
        over ? "border-teal bg-accent/60" : "border-border hover:border-teal/60 hover:bg-muted/50",
        disabled && "pointer-events-none opacity-50",
      )}
    >
      <span className="rounded-full bg-accent p-3 text-accent-foreground"><FileUp className="size-5" /></span>
      <p className="text-sm font-medium">Drag and drop {multiple ? "files" : "a file"} here, or click to browse</p>
      <p className="text-xs text-muted-foreground">{hint ?? "PDF or DOCX"}</p>
      <input ref={input} type="file" accept={ACCEPT} multiple={multiple} className="hidden"
        onChange={(e) => { accept(e.target.files); e.target.value = ""; }} />
    </div>
  );
}
