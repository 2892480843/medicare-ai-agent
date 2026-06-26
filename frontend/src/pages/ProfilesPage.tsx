import { useEffect, useState } from 'react'
import { Card, Row, Col, Table, Tag, Empty, Select, Space, Statistic } from 'antd'
import {
  Radar, RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
  ResponsiveContainer, Tooltip,
} from 'recharts'
import { UserOutlined, BankOutlined, TeamOutlined, ApartmentOutlined } from '@ant-design/icons'
import { PageHeader } from '../ui'
import { tooltip } from '../chart'
import { getReferralChains, type ReferralChain } from '../api'

interface RadarItem { dim: string; score: number }
interface OrgProfile {
  org_id: string; org_name: string; claim_count: number
  insurance_paid_cny: number; radar: RadarItem[]; lead_count: number
}
interface DoctorRow {
  doctor_id: string; doctor_name: string; org_name: string
  claim_count: number; drug_count: number; insurance_paid_cny: number
  lead_risk_score: number; top_drugs: { drug: string; count: number }[]
}

const COLORS = ['#7c6cf6', '#18bfc4', '#f3a32a', '#1fb673', '#ec5e9e', '#5b8def']

export default function ProfilesPage() {
  const [orgs, setOrgs] = useState<OrgProfile[]>([])
  const [doctors, setDoctors] = useState<DoctorRow[]>([])
  const [selOrg, setSelOrg] = useState<string>()
  const [chains, setChains] = useState<ReferralChain[]>([])
  const [hops, setHops] = useState(3)
  const [chainEngine, setChainEngine] = useState('')

  const load = () => {
    fetch('/api/v1/regulation/profiles/orgs').then((r) => r.json()).then((d) => {
      setOrgs(d.profiles || [])
      if (!selOrg && d.profiles?.length) setSelOrg(d.profiles[0].org_id)
    }).catch(() => {})
    fetch('/api/v1/regulation/profiles/doctors').then((r) => r.json()).then((d) => setDoctors(d.doctors || [])).catch(() => {})
  }

  useEffect(() => { load() }, [])

  // P16: 转诊/回流链(多跳·共享医生) — P5 递归 CTE
  useEffect(() => {
    if (!selOrg) return
    getReferralChains(selOrg, hops)
      .then((r) => { setChains(r.reachable); setChainEngine(r.engine) })
      .catch(() => { setChains([]); setChainEngine('') })
  }, [selOrg, hops])

  const current = orgs.find((o) => o.org_id === selOrg)
  const orgName = (id: string) => orgs.find((o) => o.org_id === id)?.org_name || id
  // pick top 3 orgs for the radar overlay comparison
  const top3 = orgs.slice(0, 3)
  const radarDims = current?.radar.map((r) => r.dim) || []

  return (
    <>
      <PageHeader
        eyebrow={<><TeamOutlined /> 违规线索挖掘</>}
        module="F9 机构 / 医生风险画像"
        title="风险画像"
        desc="按统计画像刻画机构与医生的违规风险：多维风险雷达、机构横向对比、医生开药画像与涉案风险排序。"
      />
      <Card title={<Space><BankOutlined style={{ color: 'var(--primary)' }} />机构风险画像</Space>} style={{ marginBottom: 16 }}>
        {orgs.length === 0 ? (
          <Empty description="暂无数据，请先到「基金监管」生成数据并运行全流程" />
        ) : (
          <>
            <Space style={{ marginBottom: 16 }}>
              <span>选择机构：</span>
              <Select
                style={{ width: 220 }}
                value={selOrg}
                onChange={setSelOrg}
                options={orgs.map((o) => ({ value: o.org_id, label: `${o.org_name}（${o.claim_count}笔）` }))}
              />
            </Space>
            <Row gutter={16}>
              <Col span={10}>
                {current && (
                  <Card size="small" title={`${current.org_name} 风险雷达`}>
                    <ResponsiveContainer width="100%" height={300}>
                      <RadarChart data={current.radar}>
                        <PolarGrid stroke="#eef0f5" />
                        <PolarAngleAxis dataKey="dim" tick={{ fill: '#6b7180', fontSize: 12 }} />
                        <PolarRadiusAxis domain={[0, 100]} tick={{ fill: '#9aa3b2', fontSize: 10 }} axisLine={false} />
                        <Radar dataKey="score" stroke="#6d5ef0" strokeWidth={2} fill="#6d5ef0" fillOpacity={0.22} />
                        <Tooltip {...tooltip(false)} />
                      </RadarChart>
                    </ResponsiveContainer>
                  </Card>
                )}
              </Col>
              <Col span={14}>
                <Card size="small" title="机构间风险对比（Top 3）">
                  <ResponsiveContainer width="100%" height={300}>
                    <RadarChart data={radarDims.map((dim) => {
                      const row: Record<string, string | number> = { dim }
                      top3.forEach((o) => { row[o.org_name] = o.radar.find((r) => r.dim === dim)?.score || 0 })
                      return row
                    })}>
                      <PolarGrid stroke="#eef0f5" />
                      <PolarAngleAxis dataKey="dim" tick={{ fill: '#6b7180', fontSize: 12 }} />
                      <PolarRadiusAxis domain={[0, 100]} tick={{ fill: '#9aa3b2', fontSize: 10 }} axisLine={false} />
                      {top3.map((o, i) => (
                        <Radar key={o.org_id} dataKey={o.org_name}
                          stroke={COLORS[i]} fill={COLORS[i]} fillOpacity={0.15} />
                      ))}
                      <Tooltip {...tooltip(false)} />
                    </RadarChart>
                  </ResponsiveContainer>
                </Card>
              </Col>
            </Row>
            {current && (
              <Row gutter={12} style={{ marginTop: 12 }}>
                <Col span={8}><Statistic title="结算笔数" value={current.claim_count} /></Col>
                <Col span={8}><Statistic title="医保支付" value={current.insurance_paid_cny} prefix="¥" /></Col>
                <Col span={8}><Statistic title="涉案线索" value={current.lead_count} valueStyle={{ color: '#dc2626' }} /></Col>
              </Row>
            )}
          </>
        )}
      </Card>

      <Card
        title={<Space><ApartmentOutlined style={{ color: '#0ea5e9' }} />转诊 / 回流网络（多跳 · 共享医生）</Space>}
        extra={
          <Space size={6}>
            <span style={{ fontSize: 12, color: 'var(--ink-3)' }}>跳数</span>
            <Select
              size="small" value={hops} onChange={setHops} style={{ width: 92 }}
              options={[{ value: 2, label: '2 跳' }, { value: 3, label: '3 跳' }]}
            />
          </Space>
        }
        style={{ marginBottom: 16 }}
      >
        {!selOrg ? (
          <Empty description="请先在上方选择机构" />
        ) : chains.length === 0 ? (
          <Empty description="该机构无「共享医生」转诊链（或数据不足）" />
        ) : (
          <>
            <div style={{ fontSize: 12, color: 'var(--ink-3)', marginBottom: 10 }}>
              从 <b>{current?.org_name || selOrg}</b> 出发，经「同一医生执业于多家机构」的边可达的机构链
              （{chainEngine === 'pg_recursive_cte' ? 'PostgreSQL 递归 CTE' : '内存 BFS'}）—— 识别转诊回流 / 患者引流网络
            </div>
            <Table<ReferralChain>
              size="small" rowKey={(r) => `${r.org}-${r.hops}`} pagination={false} dataSource={chains}
              columns={[
                { title: '可达机构', dataIndex: 'org', width: 160, render: (v: string) => orgName(v) },
                {
                  title: '跳数', dataIndex: 'hops', width: 90,
                  render: (h: number) => <Tag color={h === 1 ? 'green' : h === 2 ? 'gold' : 'red'}>{h} 跳</Tag>,
                },
                {
                  title: '转诊链路', dataIndex: 'path',
                  render: (p: string[]) => p.map(orgName).join('  →  '),
                },
              ]}
            />
          </>
        )}
      </Card>

      <Card title={<Space><UserOutlined style={{ color: '#d97706' }} />医生开药画像（按涉案风险排序）</Space>}>
        <Table<DoctorRow>
          size="small" rowKey="doctor_id" pagination={{ pageSize: 10 }} dataSource={doctors}
          columns={[
            { title: '医生', dataIndex: 'doctor_name', width: 120 },
            { title: '机构', dataIndex: 'org_name', width: 140 },
            { title: '处方笔数', dataIndex: 'claim_count', width: 90, align: 'right' as const, sorter: (a, b) => a.claim_count - b.claim_count },
            { title: '药品数', dataIndex: 'drug_count', width: 80, align: 'right' as const },
            { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
            {
              title: '涉案风险分', dataIndex: 'lead_risk_score', width: 110, align: 'right' as const,
              sorter: (a, b) => a.lead_risk_score - b.lead_risk_score,
              render: (v: number) => v > 0 ? <Tag color="red">{v.toFixed(0)}</Tag> : <Tag>—</Tag>,
            },
            {
              title: '高频药品', dataIndex: 'top_drugs',
              render: (drugs: DoctorRow['top_drugs']) => (
                <Space wrap size={4}>
                  {drugs.map((d) => <Tag key={d.drug} color="blue">{d.drug} ×{d.count}</Tag>)}
                </Space>
              ),
            },
          ]}
        />
      </Card>
    </>
  )
}
