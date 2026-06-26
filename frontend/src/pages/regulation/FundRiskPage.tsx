/* 方向六 · 基金动态监测与风险研判（原 RegulationPage 的 risk 标签页）。 */
import { useEffect, useState } from 'react'
import { Button, Table, Tag, message } from 'antd'
import { DollarOutlined, ReloadOutlined } from '@ant-design/icons'
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis,
} from 'recharts'
import { getFundRisk, getOrgRisk, runRiskAssess } from '../../api'
import type { FundRisk, OrgCard } from '../../types'
import { AXIS, GRID, LINE_CURSOR, tooltip } from '../../chart'
import { PageHeader, Panel, StatCard } from '../../ui'
import { LEVEL_COLOR, LEVEL_TEXT, SeedGate, useRegulation } from './shared'

export default function FundRiskPage() {
  const reg = useRegulation()
  const [fund, setFund] = useState<FundRisk | null>(null)
  const [orgs, setOrgs] = useState<OrgCard[]>([])

  const load = async () => {
    getFundRisk().then(setFund).catch(() => {})
    getOrgRisk().then(setOrgs).catch(() => {})
  }
  useEffect(() => { if (!reg.needSeed) load() }, [reg.needSeed])

  const assess = async () => {
    reg.setBusy(true)
    try {
      await runRiskAssess()
      setFund(await getFundRisk())
      setOrgs(await getOrgRisk())
      message.success('基金风险评估完成')
      await reg.refresh()
    } catch (e: any) {
      message.error(`失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      reg.setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={<><DollarOutlined /> 专项与研判</>}
        title="基金风险研判"
        desc="动态监测基金月度支出趋势与可支付月数，研判运行风险，并对机构亮红黄牌、给出综合风险排名。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={load}>刷新</Button>
            <Button type="primary" danger icon={<DollarOutlined />} loading={reg.busy} onClick={assess}>评估基金风险</Button>
          </>
        }
      />
      <SeedGate reg={reg}>
        {!fund?.monthly_series ? (
          <Panel><div style={{ padding: '8px 0', color: 'var(--ink-2)', textAlign: 'center' }}>点击右上「评估基金风险」生成基金运行研判与机构红黄牌。</div></Panel>
        ) : (
          <>
            <div className="grid grid-4" style={{ marginBottom: 16 }}>
              <StatCard label="基金额度" value={`¥${Math.round(fund.fund_endowment_cny).toLocaleString()}`} icon={<DollarOutlined />} />
              <StatCard label="月均支出" value={`¥${Math.round(fund.avg_monthly_spend_cny).toLocaleString()}`} icon={<DollarOutlined />} color="amber" />
              <StatCard
                label="可支付月数" value={fund.solvency_months.toFixed(1)} unit="月" color={fund.solvency_months < 6 ? 'red' : 'green'}
              />
              <StatCard
                label="支出环比" value={(fund.mom_growth * 100).toFixed(1)} unit="%" color={fund.mom_growth > 0.1 ? 'red' : 'green'}
              />
            </div>
            <div className="grid grid-2" style={{ marginBottom: 16 }}>
              <Panel title="基金月度支出趋势" icon={<DollarOutlined />}>
                <ResponsiveContainer width="100%" height={250}>
                  <AreaChart data={fund.monthly_series} margin={{ top: 8, right: 8, left: -10, bottom: 0 }}>
                    <defs>
                      <linearGradient id="gFund" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#6d5ef0" stopOpacity={0.28} />
                        <stop offset="100%" stopColor="#6d5ef0" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid {...GRID} />
                    <XAxis dataKey="month" {...AXIS} />
                    <YAxis {...AXIS} />
                    <RTooltip {...tooltip(LINE_CURSOR)} />
                    <Area type="monotone" dataKey="spend" stroke="#6d5ef0" strokeWidth={2.5} fill="url(#gFund)" name="支出(¥)" />
                  </AreaChart>
                </ResponsiveContainer>
              </Panel>
              <Panel title="机构红黄牌名单" icon={<DollarOutlined />}>
                <Table
                  size="small" rowKey="org_id" pagination={{ pageSize: 6 }}
                  dataSource={orgs.filter((o) => o.level !== 'blue')}
                  locale={{ emptyText: <span style={{ color: 'var(--green)' }}>✓ 无红黄牌机构</span> }}
                  columns={[
                    { title: '等级', dataIndex: 'level', width: 70, render: (l: string) => <Tag color={LEVEL_COLOR[l]}>{LEVEL_TEXT[l]}</Tag> },
                    { title: '机构', dataIndex: 'org_name' },
                    { title: '综合分', dataIndex: 'risk_score', width: 80, align: 'right' as const, render: (v: number) => <b style={{ color: 'var(--red)' }}>{v.toFixed(0)}</b> },
                    { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                  ]}
                />
              </Panel>
            </div>
            <Panel title="全部机构风险排名" icon={<DollarOutlined />}>
              <Table
                size="small" rowKey="org_id" pagination={{ pageSize: 8 }} dataSource={orgs}
                columns={[
                  { title: '等级', dataIndex: 'level', width: 70, render: (l: string) => <Tag color={LEVEL_COLOR[l]}>{LEVEL_TEXT[l]}</Tag> },
                  { title: '机构', dataIndex: 'org_name' },
                  { title: '结算数', dataIndex: 'claim_count', width: 80, align: 'right' as const },
                  { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                  { title: '涉案线索分', dataIndex: 'lead_risk_score', width: 100, align: 'right' as const },
                  { title: '综合风险分', dataIndex: 'risk_score', width: 100, align: 'right' as const, sorter: (a, b) => a.risk_score - b.risk_score, render: (v: number) => <b>{v.toFixed(0)}</b> },
                ]}
              />
            </Panel>
          </>
        )}
      </SeedGate>
    </>
  )
}
