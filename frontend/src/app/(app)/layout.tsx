import { Suspense } from "react";
import { AppShell } from "@/components/layout/app-shell";

// The whole authenticated area is client-rendered against the API; Suspense lets URL hooks stream in.
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div className="min-h-screen" />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
