/* 方向五 · 新型欺诈手段防范（原 RegulationPage 的 anomaly 自进化标签页）。
   发现未归类的新模式 → 稽核员确认 → 沉淀为监控规则。 */
import { useState } from 'react'
import { Alert, Button, Table, message } from 'antd'
import { ExperimentOutlined } from '@ant-design/icons'
import { discoverAnomalies, promoteRule } from '../../api'
import type { Lead } from '../../types'
import { PageHeader, Panel } from '../../ui'
import { SeedGate, useRegulation } from './shared'

export default function NewFraudPage() {
  const reg = useRegulation()
  const [leads, setLeads] = useState<Lead[]>([])

  const discover = async () => {
    reg.setBusy(true)
    try {
      const r = await discoverAnomalies()
      setLeads(r.leads)
      message.success(`发现 ${r.discovered} 个新模式候选`)
    } catch (e: any) {
      message.error(`失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      reg.setBusy(false)
    }
  }

  const promote = async (l: Lead) => {
    try {
      await promoteRule({
        lead_type: l.lead_type,
        org_id: l.org_id || undefined,
        drug: l.drug || undefined,
        description: l.description.slice(0, 60),
      })
      message.success('已沉淀为监控规则')
    } catch (e: any) {
      message.error(`失败：${e?.response?.data?.detail || e?.message}`)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={<><ExperimentOutlined /> 线索与筛查</>}
        title="新型欺诈防范"
        desc="对历史结算做无监督异常挖掘，发现规则库尚未覆盖的新型骗保模式；经稽核员确认后一键沉淀为监控规则，形成自进化闭环。"
      />
      <SeedGate reg={reg}>
        <Alert
          type="info" showIcon style={{ marginBottom: 14 }}
          message="自进化闭环：发现未归类的新模式 → 稽核员确认 → 沉淀为监控规则，下一轮自动拦截。"
        />
        <Panel
          title="新模式候选"
          icon={<ExperimentOutlined />}
          sub={`共 ${leads.length} 个`}
          extra={<Button type="primary" icon={<ExperimentOutlined />} loading={reg.busy} onClick={discover}>发现新模式</Button>}
        >
          <Table<Lead>
            size="small" rowKey="id" pagination={{ pageSize: 8 }} dataSource={leads}
            locale={{ emptyText: '点击右上「发现新模式」开始无监督异常挖掘' }}
            columns={[
              { title: '风险分', dataIndex: 'risk_score', width: 80, align: 'right' as const },
              { title: '机构', dataIndex: 'org_name', width: 160 },
              { title: '药品', dataIndex: 'drug', width: 140 },
              { title: '描述', dataIndex: 'description' },
              {
                title: '操作', width: 110,
                render: (_, l) => <Button size="small" type="link" onClick={() => promote(l)}>沉淀为规则</Button>,
              },
            ]}
          />
        </Panel>
      </SeedGate>
    </>
  )
}
