import { useEffect, useState } from 'react'
import {
  Button, Card, Col, Empty, Row, Space, Statistic, Tabs, Tag, Table,
  message, Alert, Tooltip,
} from 'antd'
import {
  ThunderboltOutlined, ReloadOutlined, AlertOutlined, DollarOutlined,
  BankOutlined, SearchOutlined, SafetyCertificateOutlined, ExperimentOutlined,
} from '@ant-design/icons'
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer,
  Tooltip as RTooltip, XAxis, YAxis,
} from 'recharts'
import LeadTable from '../components/LeadTable'
import {
  discoverAnomalies, getDrgHealth, getFundRisk, getOrgRisk, getRegulationOverview,
  listLeads, promoteRule, runDrgAudit, runDipAudit, runFraudScan, runFullPipeline,
  runLeadMining, runRiskAssess, seedRegulation,
} from '../api'
import type { FundRisk, Lead, OrgCard, PipelineSummary } from '../types'
import { PageHeader } from '../ui'

const LEVEL_COLOR: Record<string, string> = { red: 'red', yellow: 'orange', blue: 'blue' }
const LEVEL_TEXT: Record<string, string> = { red: '红牌', yellow: '黄牌', blue: '蓝牌（正常）' }

export default function RegulationPage() {
  const [tab, setTab] = useState('pipeline')
  const [overview, setOverview] = useState<Awaited<ReturnType<typeof getRegulationOverview>> | null>(null)
  const [pipeline, setPipeline] = useState<PipelineSummary | null>(null)
  const [leads, setLeads] = useState<Lead[]>([])
  const [fraudLeads, setFraudLeads] = useState<Lead[]>([])
  const [drgLeads, setDrgLeads] = useState<Lead[]>([])
  const [dipLeads, setDipLeads] = useState<Lead[]>([])
  const [anomalyLeads, setAnomalyLeads] = useState<Lead[]>([])
  const [fund, setFund] = useState<FundRisk | null>(null)
  const [orgs, setOrgs] = useState<OrgCard[]>([])
  const [drgHealth, setDrgHealth] = useState<Awaited<ReturnType<typeof getDrgHealth>> | null>(null)
  const [busy, setBusy] = useState(false)

  const refreshOverview = async () => {
    const ov = await getRegulationOverview().catch(() => null)
    setOverview(ov)
    // if data already exists, pre-load each tab's saved results so the page
    // is populated on first visit instead of blank-until-button-clicked.
    if (ov && ov.claims_total > 0) {
      const [l, f, d, dip] = await Promise.all([
        listLeads('lead_miner').catch(() => []),
        listLeads('fraud_detector').catch(() => []),
        listLeads('drg_auditor').catch(() => []),
        listLeads('dip_auditor').catch(() => []),
      ])
      setLeads(l); setFraudLeads(f); setDrgLeads(d); setDipLeads(dip)
      // restore a pipeline summary if leads already exist
      if (ov.leads_total > 0) {
        setPipeline({
          claims_total: ov.claims_total,
          stages: {
            proactive_mining: { leads: l.length, label: '事前·线索挖掘' },
            concurrent_audit: { fraud_leads: f.length, drg_issues: d.length, label: '事中·稽核拦截' },
            post_risk: { fund_level: 'blue', red_yellow_orgs: 0, risk_flags: ov.risk_flags_total, label: '事后·风险研判' },
          },
          fund_solvency_months: 0,
          total_estimated_exposure_cny: 0,
        })
      }
    }
  }

  useEffect(() => { refreshOverview() }, [])

  const needSeed = !overview || overview.claims_total === 0

  const doSeed = async () => {
    setBusy(true)
    try {
      await seedRegulation()
      message.success('结算数据已生成')
      await refreshOverview()
    } catch (e: any) { message.error(`生成失败：${e?.message}`) }
    finally { setBusy(false) }
  }

  const doPipeline = async () => {
    setBusy(true)
    try {
      const s = await runFullPipeline()
      setPipeline(s)
      message.success(`全流程完成：${s.stages.proactive_mining.leads}线索 / ${s.stages.concurrent_audit.fraud_leads}骗保 / ${s.stages.concurrent_audit.drg_issues} DRG问题`)
      await refreshOverview()
    } catch (e: any) { message.error(`运行失败：${e?.response?.data?.detail || e?.message}`) }
    finally { setBusy(false) }
  }

  const loadLeads = async (module: string) => {
    try { return await listLeads(module) } catch { return [] }
  }

  const doScan = async (kind: 'lead' | 'fraud' | 'drg' | 'dip' | 'risk') => {
    setBusy(true)
    try {
      if (kind === 'lead') { await runLeadMining(); setLeads(await loadLeads('lead_miner')) }
      else if (kind === 'fraud') { await runFraudScan(); setFraudLeads(await loadLeads('fraud_detector')) }
      else if (kind === 'drg') { await runDrgAudit(); setDrgLeads(await loadLeads('drg_auditor')); setDrgHealth(await getDrgHealth()) }
      else if (kind === 'dip') { await runDipAudit(); setDipLeads(await loadLeads('dip_auditor')) }
      else { await runRiskAssess(); setFund(await getFundRisk()); setOrgs(await getOrgRisk()) }
      message.success('扫描完成')
      await refreshOverview()
    } catch (e: any) { message.error(`失败：${e?.response?.data?.detail || e?.message}`) }
    finally { setBusy(false) }
  }

  const doDiscover = async () => {
    setBusy(true)
    try {
      const r = await discoverAnomalies()
      setAnomalyLeads(r.leads)
      message.success(`发现 ${r.discovered} 个新模式候选`)
    } catch (e: any) { message.error(`失败：${e?.message}`) }
    finally { setBusy(false) }
  }

  const doPromote = async (l: Lead) => {
    try {
      await promoteRule({ lead_type: l.lead_type, org_id: l.org_id || undefined, drug: l.drug || undefined, description: l.description.slice(0, 60) })
      message.success('已沉淀为监控规则')
    } catch (e: any) { message.error(`失败：${e?.message}`) }
  }

  return (
    <>
      <PageHeader
        eyebrow={<><SafetyCertificateOutlined /> 全流程监管闭环</>}
        module="F9–F14 基金监管中心"
        title="基金监管中心"
        desc="对结算数据做违规线索挖掘、骗保筛查、DRG/DIP 监管、基金风险研判与异常自进化，串成事前—事中—事后监管闭环。"
        actions={<Button icon={<ReloadOutlined />} onClick={refreshOverview}>刷新</Button>}
      />
      <Card>
      {needSeed ? (
        <Empty description={<Space direction="vertical" align="center">
          <span>暂无结算数据。这是 F9-F13 的分析基础。</span>
          <span>点击生成演示结算数据（含埋点的骗保/高编/分解住院案例）：</span>
        </Space>}>
          <Button type="primary" size="large" icon={<ThunderboltOutlined />} loading={busy} onClick={doSeed}>
            生成演示结算数据
          </Button>
        </Empty>
      ) : (
        <>
          {overview && (
            <Row gutter={12} style={{ marginBottom: 16 }}>
              <Col span={4}><Card size="small"><Statistic title="结算总数" value={overview.claims_total} /></Card></Col>
              <Col span={5}><Card size="small"><Statistic title="埋点异常案例" value={Object.values(overview.planted_anomalies).reduce((a, b) => a + b, 0)} valueStyle={{ color: '#dc2626' }} /></Card></Col>
              <Col span={5}><Card size="small"><Statistic title="已挖线索" value={overview.leads_total} valueStyle={{ color: '#d97706' }} /></Card></Col>
              <Col span={5}><Card size="small"><Statistic title="风险标记" value={overview.risk_flags_total} valueStyle={{ color: '#dc2626' }} /></Card></Col>
              <Col span={5}><Card size="small"><Statistic title="机构数" value={overview.top_orgs.length} /></Card></Col>
            </Row>
          )}

          <Tabs
            activeKey={tab}
            onChange={setTab}
            items={[
              // F14 pipeline
              {
                key: 'pipeline',
                label: <span><ThunderboltOutlined /> 全流程闭环</span>,
                children: <PipelineTab pipeline={pipeline} busy={busy} onRun={doPipeline} />,
              },
              // F9
              {
                key: 'leads',
                label: <span><SearchOutlined /> 违规线索挖掘</span>,
                children: (
                  <>
                    <Space style={{ marginBottom: 12 }}>
                      <Button type="primary" icon={<SearchOutlined />} loading={busy} onClick={() => doScan('lead')}>挖掘线索（F9）</Button>
                      <Button onClick={() => loadLeads('lead_miner').then(setLeads)}>刷新列表</Button>
                    </Space>
                    <LeadTable leads={leads} loading={busy} />
                  </>
                ),
              },
              // F10
              {
                key: 'fraud',
                label: <span><AlertOutlined /> 骗保筛查</span>,
                children: (
                  <>
                    <Space style={{ marginBottom: 12 }}>
                      <Button type="primary" danger icon={<AlertOutlined />} loading={busy} onClick={() => doScan('fraud')}>扫描骗保（F10）</Button>
                      <Button onClick={() => loadLeads('fraud_detector').then(setFraudLeads)}>刷新列表</Button>
                    </Space>
                    <LeadTable leads={fraudLeads} loading={busy} />
                  </>
                ),
              },
              // F11
              {
                key: 'drg',
                label: <span><BankOutlined /> DRG/DIP 监管</span>,
                children: (
                  <>
                    <Space style={{ marginBottom: 12 }}>
                      <Button type="primary" icon={<BankOutlined />} loading={busy} onClick={() => doScan('drg')}>DRG 审核（F11）</Button>
                      <Button icon={<BankOutlined />} loading={busy} onClick={() => doScan('dip')}>DIP 审核（病种分值）</Button>
                    </Space>
                    {drgHealth && (
                      <Card size="small" title={`机构 DRG 健康度（整体 CMI ${drgHealth.overall_cmi}）`} style={{ marginBottom: 12 }}>
                        <Table size="small" rowKey="org_id" pagination={false} dataSource={drgHealth.orgs}
                          columns={[
                            { title: '机构', dataIndex: 'org_name' },
                            { title: '住院例数', dataIndex: 'inpatient_cases', width: 90, align: 'right' as const },
                            { title: 'CMI', dataIndex: 'cmi', width: 80, align: 'right' as const },
                            { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                            { title: '健康度', dataIndex: 'health_score', width: 100, align: 'right' as const, render: (v: number) => <span style={{ color: v < 70 ? '#dc2626' : '#059669', fontWeight: 600 }}>{v}</span> },
                          ]} />
                      </Card>
                    )}
                    <div style={{ fontSize: 12, color: 'var(--ink-3)', margin: '2px 0 6px' }}>
                      DRG 高编 / 低标入院 / 推诿（CMI 权重视角）
                    </div>
                    <LeadTable leads={drgLeads} loading={busy} />
                    <div style={{ fontSize: 12, color: 'var(--ink-3)', margin: '16px 0 6px' }}>
                      DIP 分值套高 / 结余冲动入院 / 推诿重症（病种分值结余视角）
                    </div>
                    <LeadTable leads={dipLeads} loading={busy} />
                  </>
                ),
              },
              // F13
              {
                key: 'risk',
                label: <span><DollarOutlined /> 基金风险预警</span>,
                children: <RiskTab fund={fund} orgs={orgs} busy={busy} onScan={() => doScan('risk')} />,
              },
              // F12
              {
                key: 'anomaly',
                label: <span><ExperimentOutlined /> 自进化</span>,
                children: (
                  <>
                    <Alert type="info" showIcon style={{ marginBottom: 12 }}
                      message="F12 异常模式自进化：发现未归类的新模式 → 稽核员确认 → 沉淀为监控规则" />
                    <Space style={{ marginBottom: 12 }}>
                      <Button type="primary" icon={<ExperimentOutlined />} loading={busy} onClick={doDiscover}>发现新模式</Button>
                    </Space>
                    <Table<Lead> size="small" rowKey="id" pagination={{ pageSize: 8 }} dataSource={anomalyLeads}
                      columns={[
                        { title: '风险分', dataIndex: 'risk_score', width: 80, align: 'right' as const },
                        { title: '机构', dataIndex: 'org_name', width: 150 },
                        { title: '药品', dataIndex: 'drug', width: 140 },
                        { title: '描述', dataIndex: 'description' },
                        {
                          title: '操作', width: 120,
                          render: (_, l) => <Button size="small" type="link" onClick={() => doPromote(l)}>沉淀为规则</Button>,
                        },
                      ]} />
                  </>
                ),
              },
            ]}
          />
        </>
      )}
      </Card>
    </>
  )
}

function PipelineTab({ pipeline, busy, onRun }: { pipeline: PipelineSummary | null; busy: boolean; onRun: () => void }) {
  return (
    <>
      <Space style={{ marginBottom: 16 }}>
        <Button type="primary" size="large" icon={<ThunderboltOutlined />} loading={busy} onClick={onRun}>
          一键运行全流程监管（F9→F10→F11→F13）
        </Button>
      </Space>
      {!pipeline ? (
        <Empty description="点击上方按钮运行全流程监管闭环（事前挖掘 → 事中拦截 → 事后研判）" />
      ) : (
        <>
          <Row gutter={12} style={{ marginBottom: 16 }}>
            <Col span={6}><Card size="small" className="stat-card stat-card-blue"><Statistic title={pipeline.stages.proactive_mining.label} value={pipeline.stages.proactive_mining.leads} suffix="线索" /></Card></Col>
            <Col span={6}><Card size="small" className="stat-card stat-card-red"><Statistic title={pipeline.stages.concurrent_audit.label} value={pipeline.stages.concurrent_audit.fraud_leads + pipeline.stages.concurrent_audit.drg_issues} suffix="问题" /></Card></Col>
            <Col span={6}><Card size="small" className="stat-card stat-card-orange"><Statistic title="风险敞口估算" value={pipeline.total_estimated_exposure_cny} prefix="¥" precision={0} /></Card></Col>
            <Col span={6}><Card size="small" className="stat-card stat-card-green"><Statistic title="基金可支付月数" value={pipeline.fund_solvency_months} precision={0} /></Card></Col>
          </Row>
          <Card size="small" title="监管闭环三阶段">
            <Table size="small" pagination={false} rowKey="k" showHeader={false}
              dataSource={[
                { k: '事前', v: `${pipeline.stages.proactive_mining.label}：自动挖掘 ${pipeline.stages.proactive_mining.leads} 条线索` },
                { k: '事中', v: `${pipeline.stages.concurrent_audit.label}：骗保 ${pipeline.stages.concurrent_audit.fraud_leads} + DRG ${pipeline.stages.concurrent_audit.drg_issues}` },
                { k: '事后', v: `${pipeline.stages.post_risk.label}：基金${({ red: '红', yellow: '黄', blue: '蓝' })[pipeline.stages.post_risk.fund_level] ?? '蓝'}牌 / ${pipeline.stages.post_risk.red_yellow_orgs} 家红黄牌机构 / ${pipeline.stages.post_risk.risk_flags} 条风险标记` },
              ]}
              columns={[
                { dataIndex: 'k', width: 80, render: (t: string) => <Tag color="blue">{t}</Tag> },
                { dataIndex: 'v' },
              ]} />
          </Card>
        </>
      )}
    </>
  )
}

function RiskTab({ fund, orgs, busy, onScan }: { fund: FundRisk | null; orgs: OrgCard[]; busy: boolean; onScan: () => void }) {
  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Button type="primary" danger icon={<DollarOutlined />} loading={busy} onClick={onScan}>评估基金风险（F13）</Button>
      </Space>
      {!fund ? (
        <Empty description="点击上方按钮评估基金运行风险与机构红黄牌" />
      ) : (
        <>
          <Row gutter={12} style={{ marginBottom: 16 }}>
            <Col span={6}><Card size="small"><Statistic title="基金额度" value={fund.fund_endowment_cny} prefix="¥" precision={0} /></Card></Col>
            <Col span={6}><Card size="small"><Statistic title="月均支出" value={fund.avg_monthly_spend_cny} prefix="¥" /></Card></Col>
            <Col span={6}><Card size="small"><Statistic title="可支付月数" value={fund.solvency_months} precision={1} valueStyle={{ color: fund.solvency_months < 6 ? '#dc2626' : '#059669' }} /></Card></Col>
            <Col span={6}><Card size="small"><Statistic title="支出环比" value={fund.mom_growth * 100} precision={1} suffix="%" valueStyle={{ color: fund.mom_growth > 0.1 ? '#dc2626' : '#059669' }} /></Card></Col>
          </Row>
          <Row gutter={12} style={{ marginBottom: 16 }}>
            <Col span={12}>
              <Card size="small" title="基金月度支出趋势">
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={fund.monthly_series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <RTooltip />
                    <Line type="monotone" dataKey="spend" stroke="#dc2626" strokeWidth={2} name="支出(¥)" />
                  </LineChart>
                </ResponsiveContainer>
              </Card>
            </Col>
            <Col span={12}>
              <Card size="small" title="机构红黄牌名单">
                <Table size="small" rowKey="org_id" pagination={{ pageSize: 6 }} dataSource={orgs.filter(o => o.level !== 'blue')}
                  locale={{ emptyText: <span style={{ color: '#059669' }}>✓ 无红黄牌机构</span> }}
                  columns={[
                    { title: '等级', dataIndex: 'level', width: 70, render: (l: string) => <Tag color={LEVEL_COLOR[l]}>{LEVEL_TEXT[l]}</Tag> },
                    { title: '机构', dataIndex: 'org_name' },
                    { title: '综合分', dataIndex: 'risk_score', width: 80, align: 'right' as const, render: (v: number) => <b style={{ color: '#dc2626' }}>{v.toFixed(0)}</b> },
                    { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                  ]} />
              </Card>
            </Col>
          </Row>
          <Card size="small" title="全部机构风险排名">
            <Table size="small" rowKey="org_id" pagination={{ pageSize: 8 }} dataSource={orgs}
              columns={[
                { title: '等级', dataIndex: 'level', width: 70, render: (l: string) => <Tag color={LEVEL_COLOR[l]}>{LEVEL_TEXT[l]}</Tag> },
                { title: '机构', dataIndex: 'org_name' },
                { title: '结算数', dataIndex: 'claim_count', width: 80, align: 'right' as const },
                { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                { title: '涉案线索分', dataIndex: 'lead_risk_score', width: 100, align: 'right' as const },
                { title: '综合风险分', dataIndex: 'risk_score', width: 100, align: 'right' as const, sorter: (a, b) => a.risk_score - b.risk_score, render: (v: number) => <b>{v.toFixed(0)}</b> },
              ]} />
          </Card>
        </>
      )}
    </>
  )
}
