/* 基金监管各专项页共用：「结算数据」上下文 + 数据接入闸门 + 数据源徽标 + 等级映射。
   把原 RegulationPage 巨页拆成按方向独立的页面后，这些是它们的公共底座。

   结算数据是 ②线索挖掘 / ③骗保筛查 / ④DRG·DIP / ⑤新型欺诈 / ⑥基金研判 五个方向的
   共同输入。它可以来自三处：手动录入 / 上传真实 CSV / 一键演示，统一由「数据接入」页管理。 */
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, message } from 'antd'
import {
  DatabaseOutlined, EditOutlined, ImportOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { getRegulationOverview, seedRegulation } from '../../api'
import { EmptyState, Panel, Pill } from '../../ui'

export type Overview = Awaited<ReturnType<typeof getRegulationOverview>>
export type RegulationCtx = ReturnType<typeof useRegulation>

export const LEVEL_COLOR: Record<string, string> = { red: 'red', yellow: 'orange', blue: 'blue' }
export const LEVEL_TEXT: Record<string, string> = { red: '红牌', yellow: '黄牌', blue: '蓝牌（正常）' }

/** 数据源 → 展示元信息。手动/真实 = 你自己的数据；演示 = 系统合成。 */
export const SOURCE_META: Record<string, { text: string; tone: 'gray' | 'green' | 'blue'; desc: string }> = {
  demo: { text: '演示数据', tone: 'gray', desc: '系统合成的埋点案例，仅供演示' },
  import: { text: '真实导入', tone: 'green', desc: '上传的真实 / 脱敏结算 CSV' },
  manual: { text: '手动录入', tone: 'blue', desc: '你逐条手动录入的结算记录' },
}

/** 概览 + 数据接入闸门 + busy 状态；各专项页 mount 时各自拉取，互不干扰。 */
export function useRegulation() {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [busy, setBusy] = useState(false)

  const refresh = async () => {
    const ov = await getRegulationOverview().catch(() => null)
    setOverview(ov)
    return ov
  }
  useEffect(() => { void refresh() }, [])

  const needSeed = !overview || overview.claims_total === 0

  const doSeed = async () => {
    setBusy(true)
    try {
      await seedRegulation()
      message.success('演示结算数据已生成')
      await refresh()
    } catch (e: any) {
      message.error(`生成失败：${e?.response?.data?.detail || e?.message || e}`)
    } finally {
      setBusy(false)
    }
  }

  return { overview, needSeed, busy, setBusy, doSeed, refresh }
}

/** 数据源徽标：一眼看出当前监管分析跑在「你的数据」还是「演示数据」上。 */
export function DataSourceBadge({ source }: { source?: string | null }) {
  const meta = (source && SOURCE_META[source]) || SOURCE_META.demo
  return <Pill tone={meta.tone} dot>数据源 · {meta.text}</Pill>
}

/** 有数据时显示在专项页顶部的细条：数据源 + 总量 + 跳转数据接入。 */
function DataSourceBar({ overview }: { overview: Overview | null }) {
  const nav = useNavigate()
  if (!overview) return null
  const meta = (overview.data_source && SOURCE_META[overview.data_source]) || SOURCE_META.demo
  return (
    <div className="datasource-bar">
      <DataSourceBadge source={overview.data_source} />
      <span className="ds-meta">{meta.desc} · 共 {overview.claims_total.toLocaleString()} 条结算</span>
      <Button type="link" size="small" icon={<DatabaseOutlined />} onClick={() => nav('/datasource')}>
        数据接入
      </Button>
    </div>
  )
}

/** 无结算数据时统一的接入引导闸门；有数据则渲染数据源细条 + children。 */
export function SeedGate({ reg, children }: { reg: RegulationCtx; children: ReactNode }) {
  const nav = useNavigate()
  if (!reg.needSeed) {
    return <><DataSourceBar overview={reg.overview} />{children}</>
  }
  return (
    <Panel>
      <EmptyState
        icon={<DatabaseOutlined />}
        title="暂无结算数据"
        desc="结算数据是违规线索挖掘 / 骗保筛查 / DRG·DIP / 基金研判的共同基础。请先手动录入或上传真实结算数据，也可一键生成演示数据。"
      />
      <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap', paddingBottom: 10 }}>
        <Button type="primary" size="large" icon={<EditOutlined />} onClick={() => nav('/datasource')}>
          手动录入 / 上传数据
        </Button>
        <Button size="large" icon={<ImportOutlined />} onClick={() => nav('/datasource?tab=upload')}>
          上传结算 CSV
        </Button>
        <Button size="large" icon={<ThunderboltOutlined />} loading={reg.busy} onClick={reg.doSeed}>
          一键演示数据
        </Button>
      </div>
    </Panel>
  )
}
