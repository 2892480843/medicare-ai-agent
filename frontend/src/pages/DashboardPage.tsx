import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Button, Card, Col, Empty, Popconfirm, Row, Space, Statistic,
  Table, message,
} from 'antd'
import {
  DashboardOutlined, DeleteOutlined, ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { HeroCard, PageHeader } from '../ui'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend,
  Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { AXIS, GRID, LINE_CURSOR, tooltip } from '../chart'
import { clearAllData, getRegulationStats, getStats, initDemo } from '../api'
import type { RegulationStats } from '../api'
import type { Stats } from '../types'

const COLORS = ['#7c6cf6', '#18bfc4', '#f3a32a', '#1fb673', '#ec5e9e',
                '#5b8def', '#a78bfa', '#f0476a', '#34d399', '#fbbf24']

const TYPE_LABEL: Record<string, string> = {
  off_label_use: '超适应症',
  overdose: '超剂量',
  wrong_route: '途径错误',
  wrong_frequency: '频次错误',
  duration_too_long: '疗程过长',
  duration_too_short: '疗程过短',
  interaction: '联合用药禁忌',
  duplicate: '重复用药',
  contraindicated_population: '人群禁忌',
  not_first_line: '非一线方案',
  lack_of_evidence: '缺循证支持',
}

const SEV_LABEL: Record<string, string> = {
  high: '高',
  medium: '中',
  low: '低',
}

const fmtCny = (n: number) => (n >= 10000 ? `${(n / 10000).toFixed(1)}万` : n.toFixed(0))

type Day = { date: string; violations: number; audits: number; amount: number }

/** 把日序列折成「近半段 vs 前半段」的趋势差，给指标卡一个真实的环比角标 */
function trend(data: Day[], key: keyof Day): { cls: string; arrow: string; text: string } {
  if (data.length < 2) return { cls: 'flat', arrow: '', text: '—' }
  const mid = Math.ceil(data.length / 2)
  const earlier = data.slice(0, mid).reduce((s, d) => s + (Number(d[key]) || 0), 0)
  const recent = data.slice(mid).reduce((s, d) => s + (Number(d[key]) || 0), 0)
  if (earlier === 0) return recent > 0 ? { cls: 'up', arrow: '▲', text: '新增' } : { cls: 'flat', arrow: '', text: '—' }
  const pct = Math.round(((recent - earlier) / earlier) * 100)
  if (pct === 0) return { cls: 'flat', arrow: '', text: '持平' }
  return pct > 0
    ? { cls: 'up', arrow: '▲', text: `${pct}%` }
    : { cls: 'down', arrow: '▼', text: `${Math.abs(pct)}%` }
}

/** 指标卡：大数 + 真实环比角标 + 迷你折线 */
function SparkCard({
  label, value, unit, data, dataKey, stroke, fill,
}: {
  label: string; value: ReactNode; unit?: string; data: Day[]
  dataKey: keyof Day; stroke: string; fill: string
}) {
  const t = trend(data, dataKey)
  return (
    <div className="mcard">
      <div className="mcard-top">
        <span className="mcard-label">{label}</span>
        <span className={`mcard-delta ${t.cls}`}>{t.arrow ? `${t.arrow} ${t.text}` : t.text}</span>
      </div>
      <div className="mcard-val">{value}{unit && <span className="u">{unit}</span>}</div>
      <div className="mcard-spark">
        <ResponsiveContainer width="100%" height={48}>
          <AreaChart data={data} margin={{ top: 3, right: 2, left: 2, bottom: 0 }}>
            <Area type="monotone" dataKey={dataKey} stroke={stroke} strokeWidth={2} fill={fill} dot={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [regStats, setRegStats] = useState<RegulationStats | null>(null)
  const [seeding, setSeeding] = useState(false)

  const refreshStats = async () => {
    const s = await getStats().catch(() => null)
    if (s) setStats(s)
    const rs = await getRegulationStats().catch(() => null)
    if (rs) setRegStats(rs)
  }

  useEffect(() => {
    refreshStats()
    const id = setInterval(refreshStats, 5000)
    return () => clearInterval(id)
  }, [])

  const handleSeed = async () => {
    setSeeding(true)
    try {
      const r = await initDemo()
      if (r.ok) {
        message.success('演示数据一键初始化完成：稽核案例 + 结算数据 + 监管全流程')
      } else {
        const failed = r.steps.filter((s) => !s.ok).map((s) => s.step).join('、')
        message.warning(`部分成功，失败步骤：${failed}`)
      }
      await refreshStats()
    } catch (e: any) {
      message.error(`初始化失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      setSeeding(false)
    }
  }

  const handleClear = async () => {
    try {
      const r = await clearAllData()
      message.success(`已清空 ${r.audits_removed} 条稽核 / ${r.batches_removed} 批次 / ${r.settlements_removed} 结算`)
      await refreshStats()
    } catch (e: any) {
      message.error(`清空失败：${e?.message}`)
    }
  }

  if (!stats) {
    return <Card><Empty description="加载中…" /></Card>
  }

  const noData = stats.total_audits === 0 && (!regStats || regStats.claims_total === 0)

  if (noData) {
    return (
      <Card>
        <Empty
          description={
            <Space direction="vertical" align="center" size="middle">
              <span>暂无数据。一键初始化可载入：稽核案例 + 结算数据 + 监管全流程（不消耗 LLM）</span>
              <span style={{ color: '#94a3b8', fontSize: 12 }}>演示路演前点此即可让全系统就绪</span>
            </Space>
          }
        >
          <Space>
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={seeding}
              onClick={handleSeed}
              size="large"
            >
              一键初始化演示数据
            </Button>
          </Space>
        </Empty>
      </Card>
    )
  }

  return (
    <>
      <PageHeader
        eyebrow={<><DashboardOutlined /> 监管态势</>}
        module="F8 监管运行看板"
        title="监管运行看板"
        desc="稽核与基金监管的实时态势总览：违规类型与金额、严重程度、TOP 违规药品与高风险机构一屏掌握。"
        actions={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={refreshStats}>刷新</Button>
            <Button icon={<ThunderboltOutlined />} onClick={handleSeed} loading={seeding}>一键初始化</Button>
            <Popconfirm
              title="清空所有数据（稽核/结算/线索/风险）？"
              onConfirm={handleClear}
              okText="确定"
              cancelText="取消"
            >
              <Button icon={<DeleteOutlined />} danger>清空数据</Button>
            </Popconfirm>
          </Space>
        }
      />
      <div style={{ marginBottom: 16 }}>
        <HeroCard
          title="稽核运行总览"
          value={stats.total_audits}
          unit="笔稽核"
          delta={<>命中 {stats.total_violations} 项违规</>}
          sub={`实时单笔稽核 + 基金监管全流程态势 · 每 5 秒刷新${
            regStats ? ` · 涉案风险敞口 ¥${fmtCny(regStats.suspect_exposure_cny)}` : ''
          }`}
          items={[
            { label: '估算违规金额', value: `¥${fmtCny(stats.total_amount_cny)}` },
            { label: '平均稽核耗时', value: `${Math.round(stats.avg_duration_ms)} ms` },
            { label: '违规线索', value: regStats ? regStats.leads_total : '—' },
            { label: '红黄牌机构', value: regStats ? regStats.red_yellow_orgs : '—' },
          ]}
          aside={
            stats.by_day.length > 1 ? (
              <>
                <div className="hero-spark-cap">近 {stats.by_day.length} 日违规趋势</div>
                <ResponsiveContainer width="100%" height={92}>
                  <AreaChart data={stats.by_day} margin={{ top: 6, right: 4, left: 4, bottom: 0 }}>
                    <Area type="monotone" dataKey="violations" stroke="#fff" strokeWidth={2.4}
                      fill="url(#gHeroSpark)" dot={false} activeDot={{ r: 3, stroke: '#fff', fill: '#fff' }} />
                  </AreaChart>
                </ResponsiveContainer>
              </>
            ) : undefined
          }
        />
      </div>
      <div className="metric-row">
        <SparkCard label="每日稽核量" value={stats.total_audits} unit="笔"
          data={stats.by_day} dataKey="audits" stroke="#7c6cf6" fill="url(#gAreaPurple)" />
        <SparkCard label="每日违规数" value={stats.total_violations} unit="项"
          data={stats.by_day} dataKey="violations" stroke="#ec5e9e" fill="url(#gAreaPink)" />
        <SparkCard label="每日违规金额" value={`¥${fmtCny(stats.total_amount_cny)}`}
          data={stats.by_day} dataKey="amount" stroke="#f3a32a" fill="url(#gAreaAmber)" />
      </div>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={12}>
          <Card title="违规类型分布" size="small">
            {stats.by_type.length === 0 ? (
              <Empty />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart
                  data={stats.by_type.map((d) => ({
                    name: TYPE_LABEL[d.type] || d.type,
                    count: d.count,
                  }))}
                  margin={{ top: 8, right: 8, left: 0, bottom: 50 }}
                >
                  <CartesianGrid {...GRID} />
                  <XAxis dataKey="name" {...AXIS} tick={{ fill: '#9aa3b2', fontSize: 11 }} angle={-25} textAnchor="end" interval={0} />
                  <YAxis allowDecimals={false} {...AXIS} width={34} />
                  <Tooltip {...tooltip()} />
                  <Bar dataKey="count" fill="url(#gBarV)" radius={[6, 6, 0, 0]} barSize={30} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </Card>
        </Col>
        <Col span={12}>
          <Card title="严重程度分布" size="small">
            {stats.by_severity.length === 0 ? (
              <Empty />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <PieChart>
                  <Pie
                    data={stats.by_severity.map((d) => ({
                      name: SEV_LABEL[d.severity] || d.severity,
                      value: d.count,
                    }))}
                    cx="50%" cy="50%" innerRadius={58} outerRadius={92}
                    paddingAngle={3} cornerRadius={6} dataKey="value" stroke="none"
                    label={{ fontSize: 12, fill: '#6b7180' }}
                  >
                    {stats.by_severity.map((_, i) => (
                      <Cell key={i} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip {...tooltip(false)} />
                  <Legend iconType="circle" />
                </PieChart>
              </ResponsiveContainer>
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col span={12}>
          <Card title="TOP10 违规药品" size="small">
            <Table
              size="small"
              dataSource={stats.top_drugs}
              rowKey="drug"
              pagination={false}
              columns={[
                { title: '药品', dataIndex: 'drug' },
                {
                  title: '违规次数', dataIndex: 'count', width: 100,
                  align: 'right',
                },
                {
                  title: '估算金额', dataIndex: 'amount', width: 120,
                  align: 'right',
                  render: (v: number) => `¥${(v || 0).toFixed(2)}`,
                },
              ]}
            />
          </Card>
        </Col>
        <Col span={12}>
          <Card title="违规数量趋势" size="small">
            {stats.by_day.length === 0 ? (
              <Empty />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <AreaChart data={stats.by_day} margin={{ top: 6, right: 8, left: -8, bottom: 0 }}>
                  <CartesianGrid {...GRID} />
                  <XAxis dataKey="date" {...AXIS} dy={4} />
                  <YAxis allowDecimals={false} {...AXIS} width={30} />
                  <Tooltip {...tooltip(LINE_CURSOR)} />
                  <Area type="monotone" dataKey="violations" stroke="#ec5e9e" strokeWidth={2.5} fill="url(#gAreaPink)" dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#fff' }} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </Card>
        </Col>
      </Row>

      {regStats && regStats.claims_total > 0 && (
        <>
          <div className="section-title" style={{ marginTop: 8 }}><span className="bar" />基金监管概览</div>
          <Row gutter={16} style={{ marginBottom: 16 }}>
            <Col span={4}><Card size="small"><Statistic title="结算记录" value={regStats.claims_total} /></Card></Col>
            <Col span={5}><Card size="small"><Statistic title="医保支付总额" value={regStats.insurance_paid_cny} prefix="¥" precision={0} /></Card></Col>
            <Col span={5}><Card size="small"><Statistic title="涉案风险敞口" value={regStats.suspect_exposure_cny} prefix="¥" precision={0} valueStyle={{ color: '#f0476a' }} /></Card></Col>
            <Col span={4}><Card size="small"><Statistic title="违规线索" value={regStats.leads_total} valueStyle={{ color: '#f3a32a' }} /></Card></Col>
            <Col span={3}><Card size="small"><Statistic title="风险标记" value={regStats.risk_flags_total} valueStyle={{ color: '#f0476a' }} /></Card></Col>
            <Col span={3}><Card size="small"><Statistic title="红黄牌机构" value={regStats.red_yellow_orgs} valueStyle={{ color: '#f0476a' }} /></Card></Col>
          </Row>
          <Row gutter={16}>
            <Col span={10}>
              <Card title="违规分类分布" size="small">
                {regStats.by_category.length === 0 ? <Empty /> : (
                  <ResponsiveContainer width="100%" height={260}>
                    <PieChart>
                      <Pie
                        data={regStats.by_category.map((d) => ({ name: d.category, value: d.count }))}
                        cx="50%" cy="50%" innerRadius={52} outerRadius={86}
                        paddingAngle={3} cornerRadius={6} dataKey="value" stroke="none"
                        label={{ fontSize: 12, fill: '#6b7180' }}
                      >
                        {regStats.by_category.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                      </Pie>
                      <Tooltip {...tooltip(false)} /><Legend iconType="circle" />
                    </PieChart>
                  </ResponsiveContainer>
                )}
              </Card>
            </Col>
            <Col span={14}>
              <Card title="高风险机构 Top" size="small">
                {regStats.top_risky_orgs.length === 0 ? <Empty /> : (
                  <Table
                    size="small" rowKey="org" pagination={false}
                    dataSource={regStats.top_risky_orgs}
                    columns={[
                      { title: '机构', dataIndex: 'org' },
                      {
                        title: '涉案风险分', dataIndex: 'score', width: 120, align: 'right' as const,
                        sorter: (a: any, b: any) => a.score - b.score,
                        render: (v: number) => <span style={{ color: v > 50 ? '#f0476a' : '#f3a32a', fontWeight: 600 }}>{v.toFixed(0)}</span>,
                      },
                    ]}
                  />
                )}
              </Card>
            </Col>
          </Row>
        </>
      )}
    </>
  )
}
