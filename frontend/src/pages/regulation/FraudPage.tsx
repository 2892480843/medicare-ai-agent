/* 方向三 · 欺诈骗保行为智能筛查（原 RegulationPage 的 fraud 标签页）。 */
import { useEffect, useState } from 'react'
import { Button, message } from 'antd'
import { AlertOutlined, ReloadOutlined } from '@ant-design/icons'
import LeadTable from '../../components/LeadTable'
import { listLeads, runFraudScan } from '../../api'
import type { Lead } from '../../types'
import { PageHeader, Panel } from '../../ui'
import { SeedGate, useRegulation } from './shared'

export default function FraudPage() {
  const reg = useRegulation()
  const [leads, setLeads] = useState<Lead[]>([])

  const load = () => listLeads('fraud_detector').then(setLeads).catch(() => {})
  useEffect(() => { if (!reg.needSeed) load() }, [reg.needSeed])

  const scan = async () => {
    reg.setBusy(true)
    try {
      await runFraudScan()
      await load()
      message.success('骗保筛查完成')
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
        eyebrow={<><AlertOutlined /> 线索与筛查</>}
        title="骗保行为筛查"
        desc="识别串换高价药、虚记/多记费用、分解住院、挂床住院、转诊回流等典型骗保行为，按风险分排序输出线索。"
        actions={<Button icon={<ReloadOutlined />} onClick={load}>刷新</Button>}
      />
      <SeedGate reg={reg}>
        <Panel
          title="骗保线索"
          icon={<AlertOutlined />}
          sub={`共 ${leads.length} 条`}
          extra={<Button type="primary" danger icon={<AlertOutlined />} loading={reg.busy} onClick={scan}>扫描骗保</Button>}
        >
          <LeadTable leads={leads} loading={reg.busy} />
        </Panel>
      </SeedGate>
    </>
  )
}
