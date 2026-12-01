// Mirrors backend/app/schemas/api.py and services/evaluation_service.py

export type Role = "admin" | "reviewer" | "analyst";
export interface User { id: string; email: string; full_name: string; role: Role; is_active: boolean }
export interface TokenOut { access_token: string; user: User }

export interface DashboardSummary {
  projects: number; mining_plans: number; completed_evaluations: number; pending_evaluations: number; failed_evaluations: number;
  recent_activity: { action: string; entity_type: string; entity_id: string | null; created_at: string }[];
}
export interface SystemStatus { llm_provider: string; llm_configured: boolean; model: string | null; ocr_available: boolean; max_upload_mb: number; environment: string }

export interface Project { id: string; name: string; description: string; owner_id: string; created_at: string; updated_at: string; plan_count: number; evaluation_count: number }

export type ProcessingStatus = "uploaded" | "processing" | "processed" | "failed" | "ocr_required";
export interface MiningPlan {
  id: string; project_id: string; name: string; file_name: string; mime_type: string; file_size: number; page_count: number | null;
  processing_status: ProcessingStatus; processing_error: string | null; created_at: string;
}
export interface Page { page_number: number; text: string; ocr: boolean }

export interface Parameter { key: string; label: string; dimension: string; value_type: string; category: string; canonical_unit: string }
export interface KnowledgeBase { id: string; name: string; description: string; jurisdiction: string; is_test: boolean; created_at: string; document_count: number; approved_provisions: number; pending_provisions: number }
export interface RegulatoryDocument {
  id: string; knowledge_base_id: string; title: string; authority: string; document_type: string; version_label: string;
  effective_date: string | null; supersedes_document_id: string | null; status: string; file_name: string; file_size: number;
  page_count: number | null; processing_status: ProcessingStatus; processing_error: string | null; extraction_status: string;
  extraction_error: string | null; created_at: string; provision_counts: Record<string, number>;
}
export interface ApplicabilityCondition { parameter_key: string; comparator: string; value: number | boolean; unit?: string | null }
export interface ProvisionWrite {
  title: string; exact_text: string; category: string; mandatory: boolean; requirement_type: string; parameter_key: string | null;
  comparator: string | null; threshold_value: number | null; threshold_value_max: number | null; unit: string | null;
  required_parameters: string[][] | null;
  applicability_text: string | null; applicability_condition: ApplicabilityCondition | null; section_ref: string | null;
  page_number: number | null; effective_date: string | null; status: string; supersedes_provision_id: string | null;
  interpretation_notes: string | null; ambiguous: boolean;
}
export interface Provision extends ProvisionWrite {
  id: string; document_id: string; knowledge_base_id: string; requirement_code: string; version: number; review_status: "pending" | "approved" | "rejected";
  extraction_confidence: number | null; source: string; reviewed_by: string | null; reviewed_at: string | null; review_notes: string | null;
  updated_at: string; document_title: string | null;
}

export interface EvaluationPreferences {
  currency: string; horizon_years: number; discount_rate_pct: number; cost_tie_tolerance_pct: number; cost_basis: "stated_total" | "computed";
  tie_breakers: { parameter_key: string; direction: "asc" | "desc" }[]; exchange_rates: Record<string, number>; evaluation_date?: string | null; notes?: string;
}
export interface EvaluationCreate { project_id: string; knowledge_base_id: string; plan_ids: string[]; name: string; preferences: EvaluationPreferences }
export interface RunPlan { id: string; name: string; file_name: string; eligible: boolean | null; overall_status: string | null; extraction_failed: boolean }
export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export interface Evaluation {
  id: string; project_id: string; knowledge_base_id: string; name: string; status: RunStatus; current_stage: string | null;
  preferences: EvaluationPreferences; outcome: string | null; error: string | null; started_at: string | null; completed_at: string | null;
  created_at: string; project_name: string | null; knowledge_base_name: string | null; knowledge_base_is_test: boolean; plans: RunPlan[]; recommended_plan_name: string | null;
}
export type AgentStatus = "pending" | "running" | "completed" | "failed" | "awaiting_review" | "skipped";
export interface AgentExecution {
  id: string; agent_name: string; plan_id: string | null; task: string; status: AgentStatus; attempt: number;
  started_at: string | null; completed_at: string | null; duration_ms: number | null; summary: string | null; error: string | null;
  output?: Record<string, unknown> | null;
}
export interface WorkflowEvent { seq: number; agent_name: string | null; event_type: string; message: string; payload: Record<string, unknown> | null; created_at: string }

export type ComplianceStatus = "PASS" | "FAIL" | "INSUFFICIENT_INFORMATION" | "NOT_APPLICABLE";
export interface Evidence { document: string; page: number | null; quote: string; verified: boolean }
export interface ComplianceRow {
  id: string; provision_id: string; requirement_code: string; status: ComplianceStatus; method: string; mandatory: boolean; reasoning: string;
  extracted_value: Record<string, unknown> | null; threshold: Record<string, unknown> | null; evidence: Evidence[]; needs_review: boolean; confidence: number | null;
}
export interface PlanCompliance {
  plan_id: string; plan_name: string; overall_status: "COMPLIANT" | "NON_COMPLIANT" | "INCOMPLETE";
  counts: Record<ComplianceStatus, number>; mandatory_counts: Record<ComplianceStatus, number>; compliance_percentage: number | null;
  needs_review: number; results: ComplianceRow[];
}
export interface ResultProvision {
  id: string; requirement_code: string; title: string; exact_text: string; category: string; mandatory: boolean; requirement_type: string;
  parameter_key: string | null; comparator: string | null; threshold_value: number | null; threshold_value_max: number | null; unit: string | null;
  required_parameters: string[][] | null; document_id: string; document_title: string; section_ref: string | null; page_number: number | null; version: number;
}
export interface ProfileField {
  parameter_key: string; label: string; category: string | null; value_number: number | null; value_text: string | null; value_bool: boolean | null;
  unit: string | null; normalized_value: number | null; normalized_unit: string | null; page: number | null; supporting_text: string | null;
  confidence: number | null; status: string;
}
export interface CostPlan {
  plan_id: string; plan_name: string; capex: number | null; opex_annual: number | null; total_cost: number | null; cost_per_tonne: number | null;
  cost_basis: "computed" | "stated_total" | null; stated_total_cost: number | null; computed_total_cost?: number | null;
  breakdown: Record<string, number | null>; technical_metrics: Record<string, number | string | null>; complete: boolean; missing_items: string[];
  rank: number | null; notes: string[]; opex_derived_from_components: boolean;
}
export interface CostResult {
  currency: string; horizon_years: number; discount_rate_pct: number | null; ranking_basis: string | null; tied_plan_ids: string[];
  tie_break_explanation: string | null; commentary: string | null; plans: CostPlan[];
}
export interface RecommendationResult {
  outcome: "RECOMMENDED" | "NO_ELIGIBLE_PLAN" | "INSUFFICIENT_COST_DATA"; recommended_plan_id: string | null; recommended_plan_name: string | null;
  rationale: string; rejected: { plan_id: string; plan_name: string; stage: string; reasons: string[] }[];
  savings: { vs_plan_id: string; vs_plan_name: string; amount: number; pct: number }[]; strengths: string[]; uncertainties: string[];
  narrative: string; narrative_source: "llm" | "template";
}
export interface Results {
  run: Evaluation;
  provisions: Record<string, ResultProvision>;
  compliance: Record<string, PlanCompliance>;
  profiles: Record<string, ProfileField[]>;
  cost: CostResult | null;
  recommendation: RecommendationResult | null;
  regulatory_context: { conflicts: { parameter_key: string; requirement_codes: string[]; description: string }[]; excluded: { requirement_code: string; reason: string }[]; provision_count: number };
  warnings: string[];
  disclaimer: string;
}
export interface ReportMeta { id: string; created_at: string; file_size: number }
