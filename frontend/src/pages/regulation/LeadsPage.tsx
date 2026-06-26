/* 方向二 · 违规线索自动挖掘（原 RegulationPage 的 leads 标签页）。 */
import { useEffect, useState } from 'react'
import { Button, message } from 'antd'
import { ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import LeadTable from '../../components/LeadTable'
import { listLeads, runLeadMining } from '../../api'
import type { Lead } from '../../types'
import { PageHeader, Panel } from '../../ui'
import { SeedGate, useRegulation } from './shared'

export default function LeadsPage() {
  const reg = useRegulation()
  const [leads, setLeads] = useState<Lead[]>([])

  const load = () => listLeads('lead_miner').then(setLeads).catch(() => {})
  useEffect(() => { if (!reg.needSeed) load() }, [reg.needSeed])

  const mine = async () => {
    reg.setBusy(true)
    try {
      await runLeadMining()
      await load()
      message.success('线索挖掘完成')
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
        eyebrow={<><SearchOutlined /> 线索与筛查</>}
        title="违规线索挖掘"
        desc="对结算数据做药-诊断关联、医生用药离群、机构费用离群等多维扫描，自动产出可核查的违规线索。"
        actions={<Button icon={<ReloadOutlined />} onClick={load}>刷新</Button>}
      />
      <SeedGate reg={reg}>
        <Panel
          title="违规线索"
          icon={<SearchOutlined />}
          sub={`共 ${leads.length} 条`}
          extra={<Button type="primary" icon={<SearchOutlined />} loading={reg.busy} onClick={mine}>挖掘线索</Button>}
        >
          <LeadTable leads={leads} loading={reg.busy} />
        </Panel>
      </SeedGate>
    </>
  )
}
