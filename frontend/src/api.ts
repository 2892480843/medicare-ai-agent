import axios from 'axios'
import type {
  AuditRecord, AuditReport, Batch, FeedbackRequest, FundRisk, Lead,
  OrgCard, PipelineSummary, PromotedRule, RiskFlag, Stats,
} from './types'

const client = axios.create({
  baseURL: '/api/v1',
  timeout: 60000,
})

// ===== Auth (P6/P12): JWT in localStorage, attached on every request =====
const TOKEN_KEY = 'el_token'
export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY)
}
// remember=true → 存 localStorage（跨会话保持登录）；false → sessionStorage（关闭页面即失效）
export function setToken(t: string | null, remember = true): void {
  localStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(TOKEN_KEY)
  if (t) (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, t)
}

client.interceptors.request.use((cfg) => {
  const t = getToken()
  if (t) cfg.headers.Authorization = `Bearer ${t}`
  return cfg
})
client.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err?.response?.status === 401) {
      setToken(null)
      window.dispatchEvent(new Event('el-unauthorized'))
    }
    return Promise.reject(err)
  },
)

export async function auditFromText(
  text: string,
  caseId?: string,
): Promise<AuditReport> {
  const { data } = await client.post('/audit/from-text', { text, case_id: caseId })
  return data as AuditReport
}

export async function extractFromImage(file: File): Promise<string> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await client.post('/ocr/extract', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data.text as string
}

export async function runGolden(limit = 10, concurrency = 4) {
  const { data } = await client.post('/batch/run-golden', { limit, concurrency })
  return data as { batch_id: string; total: number; status: string }
}

export async function uploadBatch(file: File, concurrency = 4) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await client.post(
    `/batch/upload?concurrency=${concurrency}`,
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data as { batch_id: string; total: number; status: string }
}

export async function listBatches(limit = 20): Promise<Batch[]> {
  const { data } = await client.get(`/batch?limit=${limit}`)
  return data as Batch[]
}

export async function getStats(): Promise<Stats> {
  const { data } = await client.get('/dashboard/stats')
  return data as Stats
}

export interface RegulationStats {
  claims_total: number
  insurance_paid_cny: number
  suspect_exposure_cny: number
  leads_total: number
  by_category: { category: string; count: number }[]
  top_risky_orgs: { org: string; score: number }[]
  risk_flags_total: number
  red_yellow_orgs: number
}

export async function getRegulationStats(): Promise<RegulationStats> {
  const { data } = await client.get('/dashboard/regulation-stats')
  return data as RegulationStats
}

export async function initDemo() {
  const { data } = await client.post('/dashboard/init-demo')
  return data as { ok: boolean; steps: { step: string; ok: boolean; count?: number; leads?: number; error?: string }[] }
}

export async function listAudits(opts: {
  limit?: number
  offset?: number
  violation_type?: string
  severity?: string
  batch_id?: string
} = {}) {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(opts)) {
    if (v !== undefined && v !== null && v !== '') {
      params.set(k, String(v))
    }
  }
  const { data } = await client.get(
    `/dashboard/audits?${params.toString()}`,
  )
  return data as {
    items: AuditRecord[]
    total: number
    limit: number
    offset: number
  }
}

export async function sendFeedback(req: FeedbackRequest) {
  const { data } = await client.post('/feedback', req)
  return data
}

export async function seedDemoData(limit = 40) {
  const { data } = await client.post(`/dashboard/seed?limit=${limit}`)
  return data as { seeded: number; batch_id: string }
}

export async function clearAllData() {
  const { data } = await client.delete('/dashboard/data')
  return data as {
    cleared: boolean
    audits_removed: number
    feedback_removed: number
    batches_removed: number
    settlements_removed: number
  }
}

export function batchExportUrl(batchId: string, format: 'csv' | 'pdf' | 'html' | 'zip' = 'csv'): string {
  return `/api/v1/batch/${batchId}/export?format=${format}`
}

// ===== Regulation (F9-F14) =====

export async function seedRegulation() {
  const { data } = await client.post('/regulation/seed')
  return data as { seeded: boolean; summary: { total_claims: number; planted: Record<string, number> } }
}

export interface SettlementImportResult {
  imported: number
  skipped: number
  errors: string[]
  mode: 'replace' | 'append'
  total?: number
}

/** 上传真实/脱敏结算 CSV（容忍中文表头）→ 监管层跑在真实数据上。replace=true 顶替现有，false 追加。 */
export async function importSettlementsCsv(file: File, replace = true): Promise<SettlementImportResult> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await client.post(
    `/regulation/settlements/import?replace=${replace}`,
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data as SettlementImportResult
}

/** 手动逐条录入结算记录 → 监管层跑在你录入的数据上。每条最少需总费用，其余自动兜底。 */
export async function addManualSettlements(
  records: Record<string, unknown>[], replace = false,
): Promise<SettlementImportResult> {
  const { data } = await client.post('/regulation/settlements/manual', { records, replace })
  return data as SettlementImportResult
}

export interface SettlementRow {
  claim_id: string
  org_id: string
  org_name: string
  department: string
  doctor_name: string
  visit_type: 'outpatient' | 'inpatient'
  visit_date: string
  diagnosis_icd10: string
  diagnosis_text: string
  drug_name: string
  drug_total_cost_cny: number
  total_cost_cny: number
  insurance_paid_cny: number
  drg_code?: string | null
  drg_weight?: number | null
  dip_score?: number | null
  los_days?: number | null
  fraud_tag?: string
}

/** 当前已接入的结算记录（用于数据接入页预览当前底座）。 */
export async function listSettlements(limit = 200): Promise<SettlementRow[]> {
  const { data } = await client.get(`/regulation/settlements?limit=${limit}`)
  return data.items as SettlementRow[]
}

export async function runLeadMining() {
  const { data } = await client.post('/regulation/leads/mine')
  return data as { mined: number; high: number; medium: number; leads: Lead[] }
}

export async function runFraudScan() {
  const { data } = await client.post('/regulation/fraud/scan')
  return data as { detected: number; high: number; patterns: string[]; leads: Lead[] }
}

export async function runDrgAudit() {
  const { data } = await client.post('/regulation/drg/audit')
  return data as { detected: number; high: number; issues: string[]; leads: Lead[] }
}

export async function runDipAudit() {
  const { data } = await client.post('/regulation/dip/audit')
  return data as { detected: number; high: number; issues: string[]; leads: Lead[] }
}

export async function runRiskAssess() {
  const { data } = await client.post('/regulation/risk/assess')
  return data as { fund: FundRisk; orgs: OrgCard[]; flags_total: number }
}

export async function runFullPipeline() {
  const { data } = await client.post('/regulation/pipeline/run-all')
  return data as PipelineSummary
}

export async function listLeads(module?: string, minScore = 0): Promise<Lead[]> {
  const params = new URLSearchParams()
  if (module) params.set('module', module)
  if (minScore) params.set('min_score', String(minScore))
  const { data } = await client.get(`/regulation/leads?${params}`)
  return data.items as Lead[]
}

export async function getFundRisk(): Promise<FundRisk> {
  const { data } = await client.get('/regulation/risk/fund')
  return data as FundRisk
}

export async function getOrgRisk(): Promise<OrgCard[]> {
  const { data } = await client.get('/regulation/risk/orgs')
  return data.cards as OrgCard[]
}

export async function getRiskFlags(): Promise<RiskFlag[]> {
  const { data } = await client.get('/regulation/risk/flags')
  return data.items as RiskFlag[]
}

export async function getDrgHealth() {
  const { data } = await client.get('/regulation/drg/health')
  return data as { overall_cmi: number; orgs: { org_id: string; org_name: string; inpatient_cases: number; cmi: number; insurance_paid_cny: number; health_score: number }[] }
}

export async function getRegulationOverview() {
  const { data } = await client.get('/regulation/overview')
  return data as {
    claims_total: number
    /** demo(演示) | import(上传CSV) | manual(手动录入) | null(无数据) */
    data_source: 'demo' | 'import' | 'manual' | null
    planted_anomalies: Record<string, number>
    top_orgs: [string, number][]
    leads_total: number
    risk_flags_total: number
  }
}

export async function discoverAnomalies() {
  const { data } = await client.post('/regulation/anomalies/discover')
  return data as { discovered: number; leads: Lead[] }
}

export async function promoteRule(params: { lead_type: string; org_id?: string; drug?: string; description?: string; threshold?: number }) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined) p.set(k, String(v))
  }
  const { data } = await client.post(`/regulation/rules/promote?${p}`)
  return data as { promoted: boolean; rule: PromotedRule }
}

export async function listRules(): Promise<PromotedRule[]> {
  const { data } = await client.get('/regulation/rules')
  return data.items as PromotedRule[]
}

/** URL for the GET /reports/audit/{case_id} export (opens in new tab / direct download).
 *  autoprint（仅 html）：页面加载后自动弹出打印对话框 → 浏览器「另存为 PDF」，中文最完整。 */
export function reportUrl(
  caseId: string, format: 'html' | 'pdf', opts?: { autoprint?: boolean },
): string {
  const qs = new URLSearchParams({ format })
  if (opts?.autoprint) qs.set('autoprint', 'true')
  return `/api/v1/reports/audit/${caseId}?${qs.toString()}`
}

/** POST a live AuditReport body to /reports/render (use before the audit is saved). */
export async function renderReport(
  report: AuditReport,
  format: 'html' | 'pdf',
): Promise<Blob> {
  const { data } = await client.post(
    `/reports/render?format=${format}`,
    report,
    { responseType: 'blob' },
  )
  return data as Blob
}

// ===== Auth / Agents / Archive (P6/P9/P12) =====

export interface AuthInfo {
  username: string
  role: string
  permissions: string[]
}

export async function login(username: string, password: string, remember = true): Promise<AuthInfo> {
  const { data } = await client.post('/auth/login', { username, password })
  setToken(data.access_token as string, remember)
  return { username: data.username, role: data.role, permissions: data.permissions }
}

export async function getMe(): Promise<AuthInfo> {
  const { data } = await client.get('/auth/me')
  return data as AuthInfo
}

export function logout(): void {
  setToken(null)
}

export interface AgentSpec {
  name: string
  role: string
  input: string
  output: string
  entrypoint: string
}

export async function listAgents(): Promise<AgentSpec[]> {
  const { data } = await client.get('/agents')
  return data.agents as AgentSpec[]
}

export interface ArchiveResult {
  case_id: string
  key: string
  url: string
  storage_uri: string
  bytes: number
}

export async function archiveReport(caseId: string): Promise<ArchiveResult> {
  const { data } = await client.post(`/reports/audit/${caseId}/archive`)
  return data as ArchiveResult
}

// ===== P14 实时预警流 (WebSocket /ws/alerts) =====
export function alertsSocketUrl(): string {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}/api/v1/ws/alerts`
}

// ===== P15 相似历史判例 (pgvector 飞轮 /dashboard/similar) =====
export interface SimilarCase {
  case_id: string
  text: string
  verdict: string | null
  similarity: number
}
export async function getSimilarCases(caseId: string, k = 5): Promise<SimilarCase[]> {
  const { data } = await client.get(
    `/dashboard/similar/${encodeURIComponent(caseId)}?k=${k}`,
  )
  return data.similar as SimilarCase[]
}

// ===== P16 转诊/回流链 (P5 递归 CTE /regulation/graph/referral) =====
export interface ReferralChain {
  org: string
  hops: number
  path: string[]
}
export async function getReferralChains(
  org: string,
  hops = 3,
): Promise<{ start: string; engine: string; edges_total: number; reachable: ReferralChain[] }> {
  const { data } = await client.get(
    `/regulation/graph/referral?org=${encodeURIComponent(org)}&hops=${hops}`,
  )
  return data
}
