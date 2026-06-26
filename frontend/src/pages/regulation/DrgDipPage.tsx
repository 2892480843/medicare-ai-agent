/* 方向四 · DRG/DIP 监管（原 RegulationPage 的 drg 标签页）。 */
import { useEffect, useState } from 'react'
import { Button, Space, Table, message } from 'antd'
import { BankOutlined, ReloadOutlined } from '@ant-design/icons'
import LeadTable from '../../components/LeadTable'
import { getDrgHealth, listLeads, runDipAudit, runDrgAudit } from '../../api'
import type { Lead } from '../../types'
import { PageHeader, Panel } from '../../ui'
import { SeedGate, useRegulation } from './shared'

type DrgHealth = Awaited<ReturnType<typeof getDrgHealth>>

export default function DrgDipPage() {
  const reg = useRegulation()
  const [drgLeads, setDrgLeads] = useState<Lead[]>([])
  const [dipLeads, setDipLeads] = useState<Lead[]>([])
  const [health, setHealth] = useState<DrgHealth | null>(null)

  const load = async () => {
    const [d, dip] = await Promise.all([
      listLeads('drg_auditor').catch(() => []),
      listLeads('dip_auditor').catch(() => []),
    ])
    setDrgLeads(d); setDipLeads(dip)
    getDrgHealth().then(setHealth).catch(() => {})
  }
  useEffect(() => { if (!reg.needSeed) load() }, [reg.needSeed])

  const audit = async (kind: 'drg' | 'dip') => {
    reg.setBusy(true)
    try {
      if (kind === 'drg') { await runDrgAudit(); setDrgLeads(await listLeads('drg_auditor')); setHealth(await getDrgHealth()) }
      else { await runDipAudit(); setDipLeads(await listLeads('dip_auditor')) }
      message.success('稽核完成')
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
        eyebrow={<><BankOutlined /> 专项与研判</>}
        title="DRG/DIP 监管"
        desc="从 CMI 权重与病种分值结余双视角，识别高编 / 低标入院 / 推诿重症 / 分值套高等付费方式下的违规行为。"
        actions={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={load}>刷新</Button>
            <Button type="primary" icon={<BankOutlined />} loading={reg.busy} onClick={() => audit('drg')}>DRG 稽核</Button>
            <Button icon={<BankOutlined />} loading={reg.busy} onClick={() => audit('dip')}>DIP 稽核</Button>
          </Space>
        }
      />
      <SeedGate reg={reg}>
        {health?.orgs?.length ? (
          <Panel title="机构 DRG 健康度" icon={<BankOutlined />} sub={`整体 CMI ${health.overall_cmi}`} style={{ marginBottom: 16 }}>
            <Table
              size="small" rowKey="org_id" pagination={false} dataSource={health.orgs}
              columns={[
                { title: '机构', dataIndex: 'org_name' },
                { title: '住院例数', dataIndex: 'inpatient_cases', width: 90, align: 'right' as const },
                { title: 'CMI', dataIndex: 'cmi', width: 80, align: 'right' as const },
                { title: '医保支付', dataIndex: 'insurance_paid_cny', align: 'right' as const, render: (v: number) => `¥${v.toLocaleString()}` },
                { title: '健康度', dataIndex: 'health_score', width: 100, align: 'right' as const, render: (v: number) => <span style={{ color: v < 70 ? 'var(--red)' : 'var(--green)', fontWeight: 600 }}>{v}</span> },
              ]}
            />
          </Panel>
        ) : null}
        <Panel title="DRG 违规线索" icon={<BankOutlined />} sub="高编 / 低标入院 / 推诿（CMI 权重视角）" style={{ marginBottom: 16 }}>
          <LeadTable leads={drgLeads} loading={reg.busy} />
        </Panel>
        <Panel title="DIP 违规线索" icon={<BankOutlined />} sub="分值套高 / 结余冲动入院 / 推诿重症（病种分值视角）">
          <LeadTable leads={dipLeads} loading={reg.busy} />
        </Panel>
      </SeedGate>
    </>
  )
}
