"use client";

import { useState } from "react";
import { Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

export function DeleteProjectButton({ project, onDeleted, iconOnly }: { project: Project; onDeleted: () => void; iconOnly?: boolean }) {
  const [confirm, setConfirm] = useState("");
  return (
    <AlertDialog onOpenChange={() => setConfirm("")}>
      <AlertDialogTrigger asChild>
        <Button size={iconOnly ? "icon-sm" : "sm"} variant="ghost" aria-label="Delete project" className="text-fail hover:text-fail">
          <Trash2 />{!iconOnly && "Delete project"}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete “{project.name}”?</AlertDialogTitle>
          <AlertDialogDescription>
            This permanently deletes the project, its {project.plan_count} mining plan(s), their files and {project.evaluation_count} evaluation(s).
            This cannot be undone. Type the project name to confirm.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <Input value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder={project.name} aria-label="Project name confirmation" />
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction disabled={confirm !== project.name} className="bg-destructive text-white hover:bg-destructive/90"
            onClick={async () => {
              try {
                await api.deleteProject(project.id);
                toast.success("Project deleted");
                onDeleted();
              } catch (e) {
                toast.error(e instanceof Error ? e.message : "Delete failed");
              }
            }}>
            Delete permanently
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
