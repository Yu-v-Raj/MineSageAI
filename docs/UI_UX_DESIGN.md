# MineSage AI — UI/UX Design

## Design system

| Token | Light | Dark | Use |
|---|---|---|---|
| `--primary` | navy `#0f2a4a` | `#cbd9ee` | primary actions, brand |
| `--accent` | teal `#0d9488` | `#2dd4bf` | progress, highlights |
| `--background` | `#f6f7f9` | `#0b1220` | app canvas |
| `--card` | `#ffffff` | `#111a2b` | surfaces |
| `--muted-foreground` | slate `#5b6577` | `#94a3b8` | secondary text |
| status PASS / eligible | emerald `#047857` on `#ecfdf5` | | verified passes only |
| status FAIL / ineligible | red `#b91c1c` on `#fef2f2` | | violations |
| status INSUFFICIENT / review | amber `#b45309` on `#fffbeb` | | missing evidence, warnings |
| status NOT_APPLICABLE | slate | | |

Typography: Inter (UI) + JetBrains Mono (codes, numbers in tables). Spacing on a 4px grid; cards `rounded-xl`,
1px borders, no heavy shadows. Motion: 150–200ms fades, a pulsing dot only on agents whose backend status is
`running`. Every status is conveyed by text + icon, not colour alone (WCAG AA contrast).

Components: shadcn/ui (Button, Card, Badge, Table, Dialog, AlertDialog, Tabs, Input, Textarea, Select,
Progress, Sheet, Tooltip, Separator, Skeleton, Sonner toasts) + domain components: `StatusBadge`,
`AgentCard`, `Timeline`, `Dropzone`, `EvidenceSheet`, `KpiTile`, `Disclaimer`.

## Navigation

```
┌──────────────┬────────────────────────────────────────────────────────┐
│ ◆ MineSage AI│  Breadcrumb / page title                   ☾  user ▾   │
│              ├────────────────────────────────────────────────────────┤
│ ▣ Dashboard  │                                                        │
│ ▤ Projects   │                     page content                       │
│ ⇪ Documents  │                                                        │
│ ✚ New eval.  │                                                        │
│ ⟳ Evaluations│                                                        │
│ ⚖ Regulations│  (admin/reviewer)                                      │
│              │                                                        │
└──────────────┴────────────────────────────────────────────────────────┘
```
Evaluation detail has tabs: **Live agents · Compliance · Cost & technical · Recommendation · Report**.

## Pages

| # | Route | Content |
|---|---|---|
| 1 | `/` Dashboard | brand header + one-line description; KPI tiles (projects, mining plans, completed evaluations, pending/running evaluations) from `GET /dashboard/summary`; "New evaluation" CTA; recent activity (workflow + audit events); recent project cards |
| 2 | `/projects`, `/projects/[id]` | create dialog (name, description), card grid, project detail with plans list and evaluation history; delete via AlertDialog that requires typing the project name |
| 3 | `/documents` | two tabs: **Mining plans** (pick project, drag-and-drop multi-upload with per-file progress, table with status, pages, size, errors, delete) and **Regulatory documents** (KB selector; title, authority, version, effective date, processing + extraction status, provision counts, approval summary) |
| 4 | `/evaluations/new` | 6-step stepper: project → plans (select existing / upload more) → knowledge base (shows approved provision count; blocks if zero) → preferences (currency, horizon, discount rate, tie tolerance, tie-breakers) → review summary → start; redirects to live monitor |
| 5 | `/evaluations/[id]` Live agents | overall progress bar from completed stages; six `AgentCard`s (status, current task, start/finish, duration, summary, error) — data from SSE `/evaluations/{id}/events` + `/agents`; execution timeline list; per-plan sub-executions expandable |
| 6 | Compliance tab | plan selector chips with overall status; counts (mandatory passed / failed / insufficient / N/A); compliance % labelled "informational — not proof of legal compliance"; table `Requirement ID · Government rule · Plan evidence · Status · Source`; row click opens `EvidenceSheet` with exact regulatory text, plan quotes with page refs, verification flags, and a link to view the source page text |
| 7 | Cost & technical tab | eligible candidates vs. excluded (separate section, reasons); grouped bar chart capex/opex/total; stacked cost breakdown; production capacity and cost-per-tonne table; missing-data callouts |
| 8 | Recommendation tab | hero card: recommended plan or a large **NO ELIGIBLE PLAN** state; rationale, compliance summary, total cost, savings vs other eligible plans, strengths, supporting provisions, risks/uncertainties; all-plans comparison table |
| 9 | `/evaluations` History | table of runs (project, KB, status, outcome, dates), reopen, download PDF, select two runs → side-by-side outcome comparison |
| 10 | `/regulations` Knowledge management | KB list/create; upload regulation with metadata; ingestion status; provisions table with filters (review status, category, mandatory, ambiguous); edit sheet (all structured fields, exact text read-only once approved unless re-extracted); approve / reject with notes; supersede links; source page viewer |

## States

Every data view has loading (Skeleton), empty (illustrative icon + next action), and error (message + retry)
states. Failed agents show the stored error verbatim. Nothing in the UI is simulated: if the backend has no
event, the card says "Pending".
