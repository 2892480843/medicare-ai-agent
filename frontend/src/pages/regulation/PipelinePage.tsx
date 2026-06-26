/* 监管总览 · 全流程闭环（原 RegulationPage 的 pipeline 标签页 + 概览指标）。
   一键串联事前—事中—事后，给出监管闭环总体态势。 */
import { useState } from 'react'
import { Button, Table, Tag, message } from 'antd'
import {
  AlertOutlined, BankOutlined, FileSearchOutlined, FlagOutlined,
  ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { runFullPipeline } from '../../api'
import type { PipelineSummary } from '../../types'
import { EmptyState, PageHeader, Panel, StatCard } from '../../ui'
import { SeedGate, useRegulation } from './shared'

const STAGE_TAG: Record<string, string> = { red: '红', yellow: '黄', blue: '蓝' }

export default function PipelinePage() {
  const reg = useRegulation()
  const [pipeline, setPipeline] = useState<PipelineSummary | null>(null)

  const run = async () => {
    reg.setBusy(true)
    try {
      const s = await runFullPipeline()
      setPipeline(s)
      message.success(`全流程完成：${s.stages.proactive_mining.leads} 线索 / ${s.stages.concurrent_audit.fraud_leads} 骗保 / ${s.stages.concurrent_audit.drg_issues} DRG`)
      await reg.refresh()
    } catch (e: any) {
      message.error(`运行失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      reg.setBusy(false)
    }
  }

  const ov = reg.overview
  return (
    <>
      <PageHeader
        eyebrow={<><ThunderboltOutlined /> 监管总览</>}
        title="全流程闭环"
        desc="一键串联事前线索挖掘 → 事中骗保 / DRG 拦截 → 事后基金风险研判，呈现监管闭环的总体态势。"
        actions={<Button icon={<ReloadOutlined />} onClick={reg.refresh}>刷新</Button>}
      />
      <SeedGate reg={reg}>
        {ov && (
          <div className="grid grid-5" style={{ marginBottom: 16 }}>
            <StatCard label="结算总数" value={ov.claims_total.toLocaleString()} icon={<FileSearchOutlined />} />
            <StatCard label="埋点异常案例" color="red" value={Object.values(ov.planted_anomalies).reduce((a, b) => a + b, 0)} icon={<AlertOutlined />} />
            <StatCard label="已挖线索" color="amber" value={ov.leads_total} icon={<FlagOutlined />} />
            <StatCard label="风险标记" color="red" value={ov.risk_flags_total} icon={<AlertOutlined />} />
            <StatCard label="覆盖机构" color="teal" value={ov.top_orgs.length} icon={<BankOutlined />} />
          </div>
        )}
        <Panel
          title="一键全流程监管"
          icon={<ThunderboltOutlined />}
          sub="F9 线索 → F10 骗保 → F11 DRG → F13 基金研判"
          extra={<Button type="primary" icon={<ThunderboltOutlined />} loading={reg.busy} onClick={run}>运行全流程</Button>}
        >
          {!pipeline ? (
            <EmptyState icon={<ThunderboltOutlined />} title="尚未运行全流程" desc="点击右上「运行全流程」串联事前—事中—事后监管闭环。" />
          ) : (
            <>
              <div className="grid grid-4" style={{ marginBottom: 16 }}>
                <StatCard label={pipeline.stages.proactive_mining.label} value={pipeline.stages.proactive_mining.leads} unit="线索" />
                <StatCard label={pipeline.stages.concurrent_audit.label} color="red" value={pipeline.stages.concurrent_audit.fraud_leads + pipeline.stages.concurrent_audit.drg_issues} unit="问题" />
                <StatCard label="风险敞口估算" color="amber" value={`¥${Math.round(pipeline.total_estimated_exposure_cny).toLocaleString()}`} />
                <StatCard label="基金可支付月数" color="green" value={Math.round(pipeline.fund_solvency_months)} unit="月" />
              </div>
              <Table
                size="small" pagination={false} rowKey="k" showHeader={false}
                dataSource={[
                  { k: '事前', v: `${pipeline.stages.proactive_mining.label}：自动挖掘 ${pipeline.stages.proactive_mining.leads} 条线索` },
                  { k: '事中', v: `${pipeline.stages.concurrent_audit.label}：骗保 ${pipeline.stages.concurrent_audit.fraud_leads} + DRG ${pipeline.stages.concurrent_audit.drg_issues}` },
                  { k: '事后', v: `${pipeline.stages.post_risk.label}：基金${STAGE_TAG[pipeline.stages.post_risk.fund_level] ?? '蓝'}牌 / ${pipeline.stages.post_risk.red_yellow_orgs} 家红黄牌 / ${pipeline.stages.post_risk.risk_flags} 条风险标记` },
                ]}
                columns={[
                  { dataIndex: 'k', width: 70, render: (t: string) => <Tag color="blue">{t}</Tag> },
                  { dataIndex: 'v' },
                ]}
              />
            </>
          )}
        </Panel>
      </SeedGate>
    </>
  )
}
