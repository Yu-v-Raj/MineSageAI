"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Mountain, ShieldCheck, Scale, Workflow } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Field } from "@/components/domain/common";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const { user, login, register } = useAuth();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ email: "", password: "", name: "" });

  useEffect(() => {
    if (user) router.replace("/");
  }, [user, router]);

  const submit = async (mode: "login" | "register") => {
    setBusy(true);
    try {
      if (mode === "login") await login(form.email, form.password);
      else await register(form.email, form.password, form.name);
      router.replace("/");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <section className="hidden flex-col justify-between bg-sidebar p-12 text-sidebar-foreground lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground"><Mountain className="size-5" /></span>
          <span className="text-lg font-semibold">MineSage AI</span>
        </div>
        <div className="max-w-md space-y-6">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight text-white">
            Evidence-based scrutiny of mining plans against government regulations.
          </h1>
          <ul className="space-y-4 text-sm text-sidebar-foreground/80">
            <li className="flex gap-3"><Scale className="size-5 shrink-0 text-sidebar-primary" /> Regulations become structured, human-approved requirements — never model guesses.</li>
            <li className="flex gap-3"><Workflow className="size-5 shrink-0 text-sidebar-primary" /> Six specialised agents analyse plans, check compliance and compare cost.</li>
            <li className="flex gap-3"><ShieldCheck className="size-5 shrink-0 text-sidebar-primary" /> Only plans passing every mandatory requirement are ranked by cost.</li>
          </ul>
        </div>
        <p className="text-xs text-sidebar-foreground/50">Outputs are preliminary assessments and require qualified human review.</p>
      </section>

      <section className="flex items-center justify-center p-6">
        <Card className="w-full max-w-sm">
          <CardHeader>
            <CardTitle className="text-xl">Welcome</CardTitle>
            <CardDescription>Sign in to MineSage AI. The first account created on a new installation becomes the administrator.</CardDescription>
          </CardHeader>
          <CardContent>
            <Tabs defaultValue="login">
              <TabsList className="mb-4 w-full">
                <TabsTrigger value="login" className="flex-1">Sign in</TabsTrigger>
                <TabsTrigger value="register" className="flex-1">Create account</TabsTrigger>
              </TabsList>
              <TabsContent value="login">
                <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); submit("login"); }}>
                  <Field label="Email"><Input type="email" autoComplete="email" required value={form.email} onChange={set("email")} /></Field>
                  <Field label="Password"><Input type="password" autoComplete="current-password" required value={form.password} onChange={set("password")} /></Field>
                  <Button type="submit" disabled={busy} className="mt-1">{busy ? "Signing in…" : "Sign in"}</Button>
                </form>
              </TabsContent>
              <TabsContent value="register">
                <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); submit("register"); }}>
                  <Field label="Full name"><Input autoComplete="name" value={form.name} onChange={set("name")} /></Field>
                  <Field label="Email"><Input type="email" autoComplete="email" required value={form.email} onChange={set("email")} /></Field>
                  <Field label="Password" hint="At least 10 characters"><Input type="password" autoComplete="new-password" minLength={10} required value={form.password} onChange={set("password")} /></Field>
                  <Button type="submit" disabled={busy} className="mt-1">{busy ? "Creating…" : "Create account"}</Button>
                </form>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
