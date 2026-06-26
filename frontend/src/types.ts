export interface PatientLabs {
  creatinine_umol_l: number | null
  eGFR: number | null
  alt: number | null
  ast: number | null
  weight_kg: number | null
  potassium_mmol_l: number | null
}

export interface Patient {
  age: number
  gender: 'M' | 'F'
  special: string[]
  labs: PatientLabs
}

export interface Diagnosis {
  icd10: string
  text: string
  order: number
}

export interface Medication {
  name_cn: string
  name_en: string | null
  atc_code: string | null
  spec: string | null
  dose: string
  frequency: string
  route: string
  duration_days: number
  total_amount: number | null
}

export interface Prescription {
  case_id: string
  patient: Patient
  diagnosis: Diagnosis[]
  medications: Medication[]
}

export interface Evidence {
  source: string
  title: string
  snippet: string
  url: string | null
  relevance: number
}

export type Severity = 'low' | 'medium' | 'high'
export type Verdict = 'violation' | 'suspicious' | 'compliant' | 'needs_review'

export interface Violation {
  type: string
  drug: string
  description: string
  severity: Severity
  verdict: Verdict
  reasoning_chain: string[]
  evidences: Evidence[]
  suggested_action: string
  estimated_amount_cny: number | null
}

export interface AuditReport {
  case_id: string
  prescription: Prescription
  violations: Violation[]
  total_estimated_amount_cny: number
  audit_duration_ms: number
}

export interface AuditRecord {
  case_id: string
  audited_at: string
  violations_count: number
  total_amount_cny: number
  duration_ms: number
  batch_id: string | null
  violations: Violation[]
  prescription: Prescription
}

export interface Batch {
  id: string
  total: number
  processed: number
  failed: number
  status: 'queued' | 'running' | 'done' | 'failed'
  source: string
  created_at: string
  completed_at: string | null
}

export interface Stats {
  total_audits: number
  total_violations: number
  total_amount_cny: number
  avg_duration_ms: number
  by_type: { type: string; count: number }[]
  by_severity: { severity: string; count: number }[]
  top_drugs: { drug: string; count: number; amount: number }[]
  by_day: { date: string; violations: number; audits: number; amount: number }[]
}

export interface FeedbackRequest {
  case_id: string
  violation_index: number
  verdict: 'correct' | 'false_positive' | 'needs_review'
  comment?: string
}

// ===== Regulation (F9-F14) =====

export type LeadModule = 'lead_miner' | 'fraud_detector' | 'drg_auditor' | 'anomaly'
export type RiskLevel = 'red' | 'yellow' | 'blue'

export interface LeadEvidence {
  kind: string
  description: string
  metrics: Record<string, unknown>
}

export interface Lead {
  id: string
  module: LeadModule
  lead_type: string
  org_id: string | null
  org_name: string | null
  doctor_id: string | null
  doctor_name: string | null
  drug: string | null
  risk_score: number
  severity: Severity
  description: string
  evidence: LeadEvidence[]
  related_claims: string[]
  suggested_action: string
  detected_at: string
}

export interface RiskFlag {
  id: string
  dimension: string
  target_id: string
  target_name: string
  level: RiskLevel
  risk_score: number
  metric_name: string
  metric_value: number
  threshold: number
  description: string
  detected_at: string
}

export interface FundRisk {
  fund_endowment_cny: number
  avg_monthly_spend_cny: number
  forecast_annual_spend_cny: number
  solvency_months: number
  mom_growth: number
  fund_level: RiskLevel
  monthly_series: { month: string; spend: number }[]
  flags: RiskFlag[]
}

export interface OrgCard {
  org_id: string
  org_name: string
  insurance_paid_cny: number
  claim_count: number
  lead_risk_score: number
  risk_score: number
  level: RiskLevel
}

export interface PipelineSummary {
  claims_total: number
  stages: {
    proactive_mining: { leads: number; label: string }
    concurrent_audit: { fraud_leads: number; drg_issues: number; label: string }
    post_risk: { fund_level: RiskLevel; red_yellow_orgs: number; risk_flags: number; label: string }
  }
  fund_solvency_months: number
  total_estimated_exposure_cny: number
}

export interface PromotedRule {
  id: string
  source_lead_type: string
  org_id: string | null
  drug: string | null
  description: string
  threshold: Record<string, unknown>
  created_at: string
  status: string
}
