# MineSage AI — Evaluation Workflow (LangGraph)

Implementation: `backend/app/workflows/` — `state.py` (typed state), `nodes.py` (node functions),
`edges.py` (routing), `mining_evaluation.py` (graph assembly), `runner.py` (background execution + resume).

## Graph

```mermaid
flowchart TD
    START([start]) --> INIT[orchestrator.initialize<br/>validate inputs]
    INIT -->|ok| REG[regulatory_research<br/>load approved, active provisions<br/>detect conflicts]
    INIT -->|ok| DOC[document_analysis<br/>extract PlanProfile per plan · parallel]
    INIT -->|invalid| FAIL([finalize: FAILED])
    REG --> JOIN[orchestrator.validate_inputs<br/>join barrier]
    DOC --> JOIN
    JOIN -->|regulatory context missing| FAIL
    JOIN --> COMP[compliance_scrutiny<br/>every plan × every provision]
    COMP --> GATE{{orchestrator.compliance_gate<br/>deterministic}}
    GATE -->|≥1 eligible| COST[technical_cost_evaluation<br/>eligible plans only]
    GATE -->|none eligible| DEC[decision_recommendation]
    COST --> DEC
    DEC --> FIN([orchestrator.finalize<br/>persist · COMPLETED])
```

`regulatory_research` and `document_analysis` are fan-out branches from `initialize`; LangGraph runs them
concurrently and `validate_inputs` is the join (it waits for both). Inside `document_analysis` each plan
is processed concurrently in a thread pool.

## Shared state (`EvaluationState`)

| key | type | written by |
|---|---|---|
| `run_id`, `project_id`, `knowledge_base_id`, `plan_ids`, `preferences` | ids / `EvaluationPreferences` | runner |
| `plan_names` | `dict[str, str]` | initialize |
| `regulatory_context` | `RegulatoryContext` | regulatory_research |
| `plan_profiles` | `dict[plan_id, PlanProfile]` | document_analysis |
| `extraction_failures` | `dict[plan_id, str]` | document_analysis |
| `compliance` | `dict[plan_id, PlanComplianceReport]` | compliance_scrutiny |
| `gate` | `GateResult` | compliance_gate |
| `cost` | `CostComparison` | technical_cost_evaluation |
| `recommendation` | `Recommendation` | decision_recommendation |
| `fatal_error` | `str?` | any orchestrator node |
| `warnings` | `list[str]` (reducer: append) | any node |

Values are Pydantic models; LangGraph's state is a `TypedDict` with an `operator.add` reducer on `warnings` so
the parallel branches can both append.

## Persistence, events, resume

Every node records its work through `workflows/recorder.py`:

1. insert `agent_executions(status=running)` and `workflow_events(agent_started)`;
2. run the agent; each LLM call is retried on `LLMTransientError` up to 3 attempts with backoff (1s, 2s, 4s);
3. on success store `output` JSON + `summary`, emit `agent_completed` (or `agent_awaiting_review`);
4. on failure store `error`, emit `agent_failed`, and either set `fatal_error` (routes to `finalize`) or
   return a degraded result (e.g. one plan's extraction failed → that plan is ineligible).

Resume (`POST /evaluations/{id}/resume`): the graph is re-run with `resume=True`. The regulatory research
stage and each plan's document analysis reuse their last completed stored output instead of calling the LLM
again; later stages (compliance, gate, cost, decision) are recomputed and their tables are rewritten
idempotently. On server start, runs left `running` are marked `failed` with a message explaining they can be resumed.

## Compliance gate (deterministic)

```python
eligible(plan) = not extraction_failed(plan) and all(
    r.status == PASS
    for r in results(plan)
    if r.mandatory and r.status != NOT_APPLICABLE
)
```
NOT_APPLICABLE is only produced with a recorded justification. Ineligible reasons list every mandatory FAIL
and INSUFFICIENT_INFORMATION by requirement code.

## Recommendation selection (deterministic)

1. No eligible plans → `NO_ELIGIBLE_PLAN`.
2. Eligible plans with complete cost → sort by `total_cost` ascending.
3. Plans within `cost_tie_tolerance_pct` of the cheapest are tied → apply tie-breakers in order.
4. None complete → `INSUFFICIENT_COST_DATA`.
5. Eligible plans with incomplete cost are reported as uncertainties (they might be cheaper).

## Failure matrix

| Failure | Behaviour |
|---|---|
| LLM not configured | `initialize` fails the run with an explicit message |
| KB has no approved provisions | run fails: nothing to evaluate against |
| One plan's extraction fails | that plan → extraction_failed, all its results INSUFFICIENT_INFORMATION, ineligible; others continue |
| Qualitative LLM call fails after retries | affected results INSUFFICIENT_INFORMATION + needs_review; run continues |
| Cost commentary LLM fails | numbers unaffected; commentary omitted, warning recorded |
| Decision narrative LLM fails | template narrative, `narrative_source = template` |
| Unexpected exception in orchestrator | run FAILED, error stored, events emitted |
