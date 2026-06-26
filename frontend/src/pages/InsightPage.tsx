import { useEffect, useMemo, useState } from 'react'
import {
  Alert, Button, Card, Empty, Select, Space, Spin, Table, Tag, message,
} from 'antd'
import {
  AlertOutlined, ApartmentOutlined, BankOutlined, DatabaseOutlined, DollarOutlined,
  MedicineBoxOutlined, RadarChartOutlined, ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { HeroCard, PageHeader, Panel, SectionTitle, StatCard } from '../ui'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer,
  Tooltip as RTooltip, XAxis, YAxis,
} from 'recharts'
import { AXIS, GRID, LINE_CURSOR, tooltip } from '../chart'
import FraudNetworkGraph from '../components/FraudNetworkGraph'
import HeatmapAlerts from '../components/HeatmapAlerts'
import { ErrorBoundary } from '../components/ErrorBoundary'
import {
  getFundRisk, getOrgRisk, getRegulationStats, getRiskFlags, listLeads,
  runFullPipeline,
} from '../api'
import type { RegulationStats } from '../api'
import type { FundRisk, Lead, OrgCard, RiskFlag } from '../types'

const LEAD_TYPE_CN: Record<string, string> = {
  drug_dx_anomaly: '药品-诊断异常', doctor_outlier: '医生用药离群',
  org_cost_outlier: '机构费用离群', drug_surge: '用量激增',
  swap_high_value_drug: '串换高价药', inflated_frequency: '虚记多记',
  split_hospitalization: '分解住院', bed_renting: '挂床住院',
  referral_kickback: '转诊回流', drg_upcoding: 'DRG高编',
  low_bar_admission: '低标入院', service_skimming: '服务推诿',
  novel_pattern: '新型异常(iForest)',
}
const PALETTE = ['#7c6cf6', '#18bfc4', '#f3a32a', '#1fb673', '#ec5e9e',
  '#5b8def', '#a78bfa', '#f0476a', '#34d399', '#fbbf24']
const LEVEL_COLOR: Record<string, string> = { red: 'red', yellow: 'orange', blue: 'blue' }
const LEVEL_TEXT: Record<string, string> = { red: '红牌', yellow: '黄牌', blue: '蓝牌' }

export default function InsightPage() {
  const [stats, setStats] = useState<RegulationStats | null>(null)
  const [fund, setFund] = useState<FundRisk | null>(null)
  const [orgs, setOrgs] = useState<OrgCard[]>([])
  const [leads, setLeads] = useState<Lead[]>([])
  const [flags, setFlags] = useState<RiskFlag[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [fundView, setFundView] = useState('6')

  const load = async () => {
    setLoading(true)
    const s = await getRegulationStats().catch(() => null)
    setStats(s)
    if (s && s.claims_total > 0) {
      const [o, l, f] = await Promise.all([
        getOrgRisk().catch(() => []),
        listLeads().catch(() => []),
        getRiskFlags().catch(() => []),
      ])
      setOrgs(o); setLeads(l); setFlags(f)
      setFund(await getFundRisk().catch(() => null))
    }
    setLoading(false)
  }
  useEffect(() => { load() }, [])

  const runAnalysis = async () => {
    setBusy(true)
    try {
      await runFullPipeline()
      message.success('态势分析已刷新')
      await load()
    } catch (e: any) {
      message.error(`失败：${e?.response?.data?.detail || e?.message}`)
    } finally { setBusy(false) }
  }

  const typeBar = useMemo(() => {
    const m = new Map<string, number>()
    for (const l of leads) m.set(l.lead_type, (m.get(l.lead_type) || 0) + 1)
    // fall back to server-side by_category when leads list is empty
    const src = m.size ? [...m].map(([type, count]) => ({ type, count }))
      : (stats?.by_category || []).map(c => ({ type: c.category, count: c.count }))
    return src.map(d => ({ name: LEAD_TYPE_CN[d.type] || d.type, count: d.count }))
      .sort((a, b) => b.count - a.count)
  }, [leads, stats])

  const drugBar = useMemo(() => {
    const m = new Map<string, number>()
    for (const l of leads) if (l.drug) m.set(l.drug, (m.get(l.drug) || 0) + 1)
    return [...m].map(([name, count]) => ({ name, count }))
      .sort((a, b) => b.count - a.count).slice(0, 8)
  }, [leads])

  const orgBar = useMemo(() =>
    orgs.slice().sort((a, b) => b.risk_score - a.risk_score).slice(0, 8)
      .map(o => ({ name: o.org_name, score: o.risk_score, level: o.level })),
    [orgs])

  const topLeads = useMemo(() =>
    leads.slice().sort((a, b) => b.risk_score - a.risk_score).slice(0, 8), [leads])
  const fundSeries = useMemo(() => {
    const s = fund?.monthly_series || []
    return fundView === '12' ? s.slice(-12) : s.slice(-6)
  }, [fund, fundView])

  if (loading) {
    return <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" tip="加载监管态势…" /></div>
  }
  if (!stats || stats.claims_total === 0) {
    return (
      <Card title={<Space><RadarChartOutlined style={{ color: '#f0476a' }} />监管态势洞察</Space>}>
        <Empty description="暂无结算数据。请先到『基金监管』页生成演示结算数据并运行全流程分析。" />
      </Card>
    )
  }
  const needRun = stats.leads_total === 0

  return (
    <>
      <PageHeader
        eyebrow={<><RadarChartOutlined /> 监管总览</>}
        title="监管态势洞察"
        desc="区域基金监管的一屏总览：违规线索类型与涉药分布、机构风险排名、基金支出趋势与骗保关系网络。"
        actions={
          <Space>
            <Button icon={<ThunderboltOutlined />} type="primary" loading={busy} onClick={runAnalysis}>运行全流程分析</Button>
            <Button icon={<ReloadOutlined />} onClick={load}>刷新</Button>
          </Space>
        }
      />

      <div className="page-stack">
        {needRun && (
          <Alert type="info" showIcon
            message="已生成结算数据，但尚未运行分析。点击右上角『运行全流程分析』以填充态势看板。" />
        )}
        {fund && (
          <HeroCard
            title="区域基金运行概览"
            value={fund.solvency_months.toFixed(1)}
            unit="个月可支付"
            delta={`支出环比 ${fund.mom_growth >= 0 ? '▲' : '▼'} ${Math.abs(fund.mom_growth * 100).toFixed(1)}%`}
            sub={`按当前月均支出 ¥${Math.round(fund.avg_monthly_spend_cny).toLocaleString()} 测算 · 统筹基金额度 ¥${Math.round(fund.fund_endowment_cny).toLocaleString()}`}
            items={[
              { label: '风险敞口估算', value: `¥${Math.round(stats.suspect_exposure_cny).toLocaleString()}` },
              { label: '已挖线索', value: stats.leads_total },
              { label: '红黄牌机构', value: stats.red_yellow_orgs },
              { label: '结算记录', value: stats.claims_total },
            ]}
          />
        )}
        <div className="grid grid-5">
          <StatCard color="blue" label="结算总数" value={stats.claims_total} icon={<DatabaseOutlined />} />
          <StatCard color="red" label="风险敞口估算" value={`¥${Math.round(stats.suspect_exposure_cny).toLocaleString()}`} icon={<DollarOutlined />} />
          <StatCard color="amber" label="已挖线索" value={stats.leads_total} icon={<AlertOutlined />} />
          <StatCard color="red" label="红黄牌机构" value={stats.red_yellow_orgs} icon={<BankOutlined />} />
          <StatCard color="green" label="基金可支付月数" value={fund ? fund.solvency_months.toFixed(1) : '—'} unit="月" icon={<DollarOutlined />} />
        </div>

        <div className="dash-section">
          <SectionTitle>基金运行与线索结构</SectionTitle>
          <div className="grid grid-2">
            <Panel title="基金月度支出趋势" icon={<DollarOutlined />}
              extra={<Select size="small" value={fundView} onChange={setFundView} style={{ width: 96 }}
                options={[{ value: '6', label: '近6月' }, { value: '12', label: '近12月' }]} />}>
              {fund && fundSeries.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <AreaChart data={fundSeries} margin={{ top: 6, right: 8, left: -6, bottom: 0 }}>
                    <CartesianGrid {...GRID} />
                    <XAxis dataKey="month" {...AXIS} dy={4} />
                    <YAxis {...AXIS} width={50} tickFormatter={(v: number) => (v >= 1000 ? `${Math.round(v / 1000)}k` : `${v}`)} />
                    <RTooltip {...tooltip(LINE_CURSOR)} formatter={(v: number) => [`¥${v.toLocaleString()}`, '医保支出']} />
                    <Area type="monotone" dataKey="spend" stroke="#6d5ef0" strokeWidth={2.5} fill="url(#gAreaPurple)" name="医保支出" dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#fff' }} />
                  </AreaChart>
                </ResponsiveContainer>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="运行分析后显示" />}
            </Panel>
            <Panel title="违规线索类型分布" icon={<AlertOutlined />}>
              {typeBar.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={typeBar} layout="vertical" margin={{ left: 8, right: 14, top: 2, bottom: 0 }}>
                    <CartesianGrid {...GRID} horizontal={false} vertical />
                    <XAxis type="number" {...AXIS} />
                    <YAxis type="category" dataKey="name" width={94} {...AXIS} />
                    <RTooltip {...tooltip()} />
                    <Bar dataKey="count" name="线索数" radius={[0, 6, 6, 0]} barSize={14}>
                      {typeBar.map((_, i) => <Cell key={i} fill={PALETTE[i % PALETTE.length]} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="运行分析后显示" />}
            </Panel>
          </div>
        </div>

        <div className="dash-section">
          <SectionTitle>机构与药品风险</SectionTitle>
          <div className="grid grid-2">
            <Panel title="高风险机构 TOP" icon={<BankOutlined />}>
              {orgBar.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={orgBar} margin={{ top: 6, right: 8, left: -6, bottom: 4 }}>
                    <CartesianGrid {...GRID} />
                    <XAxis dataKey="name" {...AXIS} tick={{ fill: '#9aa3b2', fontSize: 10 }} interval={0} angle={-15} textAnchor="end" height={60} />
                    <YAxis {...AXIS} width={42} />
                    <RTooltip {...tooltip()} />
                    <Bar dataKey="score" name="综合风险分" radius={[6, 6, 0, 0]} barSize={26}>
                      {orgBar.map((o, i) => <Cell key={i} fill={o.level === 'red' ? '#f0476a' : o.level === 'yellow' ? '#f3a32a' : '#6d5ef0'} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="运行分析后显示" />}
            </Panel>
            <Panel title="涉嫌违规药品 TOP" icon={<MedicineBoxOutlined />}>
              {drugBar.length ? (
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={drugBar} layout="vertical" margin={{ left: 8, right: 14, top: 2, bottom: 0 }}>
                    <CartesianGrid {...GRID} horizontal={false} vertical />
                    <XAxis type="number" {...AXIS} />
                    <YAxis type="category" dataKey="name" width={122} {...AXIS} tick={{ fill: '#9aa3b2', fontSize: 10 }} />
                    <RTooltip {...tooltip()} />
                    <Bar dataKey="count" name="涉及线索" fill="url(#gTealH)" radius={[0, 6, 6, 0]} barSize={16} />
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无涉药线索" />}
            </Panel>
          </div>
        </div>

        <div className="dash-section">
          <SectionTitle>高风险线索与基金预警</SectionTitle>
          <div className="grid-7-5">
            <Panel title="高风险线索 TOP" icon={<AlertOutlined />}>
              <Table<Lead> size="small" rowKey="id" pagination={false} dataSource={topLeads}
                locale={{ emptyText: '运行分析后显示' }}
                columns={[
                  { title: '风险分', dataIndex: 'risk_score', width: 70, align: 'right', render: (v: number) => <b style={{ color: v >= 70 ? '#f0476a' : '#f3a32a' }}>{v.toFixed(0)}</b> },
                  { title: '类型', dataIndex: 'lead_type', width: 110, render: (t: string) => <Tag>{LEAD_TYPE_CN[t] || t}</Tag> },
                  { title: '机构', dataIndex: 'org_name', width: 130, ellipsis: true },
                  { title: '描述', dataIndex: 'description', ellipsis: true },
                ]} />
            </Panel>
            <Panel title="基金风险预警" icon={<DollarOutlined />}>
              <Table<RiskFlag> size="small" rowKey="id" pagination={false}
                dataSource={flags.slice().sort((a, b) => b.risk_score - a.risk_score).slice(0, 8)}
                locale={{ emptyText: <span style={{ color: '#1fb673' }}>✓ 暂无风险标记</span> }}
                columns={[
                  { title: '牌', dataIndex: 'level', width: 56, render: (l: string) => <Tag color={LEVEL_COLOR[l]}>{LEVEL_TEXT[l]}</Tag> },
                  { title: '对象', dataIndex: 'target_name', width: 110, ellipsis: true },
                  { title: '指标', dataIndex: 'metric_name', width: 100, ellipsis: true },
                  { title: '值', dataIndex: 'metric_value', width: 70, align: 'right', render: (v: number) => v?.toLocaleString?.() ?? v },
                ]} />
            </Panel>
          </div>
        </div>

        <div className="dash-section">
          <SectionTitle>骗保关系网络</SectionTitle>
          <Panel title="骗保关系网络图谱" icon={<ApartmentOutlined />}
            extra={<span style={{ color: '#9aa3b2', fontSize: 12 }}>高风险机构 → 医生 → 药品 关系网</span>}>
            <ErrorBoundary label="关系网络图谱">
              <FraudNetworkGraph minRisk={30} />
            </ErrorBoundary>
          </Panel>
          <ErrorBoundary label="区域预警热力图">
            <HeatmapAlerts />
          </ErrorBoundary>
        </div>
      </div>
    </>
  )
}
