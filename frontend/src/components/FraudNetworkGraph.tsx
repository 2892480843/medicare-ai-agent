import { useEffect, useState, useMemo } from 'react'
import { Empty, Spin, Tooltip, Space, Slider, Typography } from 'antd'

interface GNode {
  id: string; label: string; type: 'org' | 'doctor' | 'drug'
  risk: number; meta: Record<string, unknown>
}
interface GEdge { source: string; target: string; weight: number; type: string }
interface GraphData { nodes: GNode[]; edges: GEdge[]; summary: Record<string, number>; note?: string }

const TYPE_COLOR: Record<string, string> = { org: '#f0476a', doctor: '#f3a32a', drug: '#6d5ef0' }
const TYPE_LABEL: Record<string, string> = { org: '机构', doctor: '医生', drug: '药品' }
const W = 760, H = 560

export default function FraudNetworkGraph({ minRisk = 30 }: { minRisk?: number }) {
  const [data, setData] = useState<GraphData | null>(null)
  const [loading, setLoading] = useState(false)
  const [threshold, setThreshold] = useState(minRisk)

  const load = (risk: number) => {
    setLoading(true)
    fetch(`/api/v1/regulation/graph/fraud-network?min_risk=${risk}`)
      .then((r) => r.json())
      .then((d) => setData(d))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load(threshold) }, [threshold])

  // layout: cluster orgs on a circle, doctors around their org, drugs around doctor
  const { positions, edges } = useMemo(() => {
    if (!data || data.nodes.length === 0) return { positions: {}, edges: [] }
    const pos: Record<string, { x: number; y: number }> = {}
    const orgs = data.nodes.filter((n) => n.type === 'org')
    const doctors = data.nodes.filter((n) => n.type === 'doctor')
    const drugs = data.nodes.filter((n) => n.type === 'drug')

    const cx = W / 2, cy = H / 2
    // orgs on an outer ring
    const orgRingR = Math.min(W, H) / 2 - 70
    orgs.forEach((n, i) => {
      const a = (i / Math.max(orgs.length, 1)) * 2 * Math.PI - Math.PI / 2
      pos[n.id] = { x: cx + orgRingR * Math.cos(a), y: cy + orgRingR * Math.sin(a) }
    })
    // doctors clustered near their org
    const orgOfDoctor: Record<string, string> = {}
    data.edges.filter((e) => e.type === 'employs').forEach((e) => {
      orgOfDoctor[e.target] = e.source
    })
    let di = 0
    doctors.forEach((n) => {
      const org = orgOfDoctor[n.id]
      const op = org ? pos[org] : { x: cx, y: cy }
      if (!op) return
      const a = (di / Math.max(doctors.length, 1)) * 2 * Math.PI
      di++
      pos[n.id] = { x: op.x + 96 * Math.cos(a), y: op.y + 96 * Math.sin(a) }
    })
    // drugs near their doctor
    const docOfDrug: Record<string, string> = {}
    data.edges.filter((e) => e.type === 'prescribes').forEach((e) => {
      docOfDrug[e.target] = e.source
    })
    let dri = 0
    drugs.forEach((n) => {
      const doc = docOfDrug[n.id]
      const dp = doc ? pos[doc] : { x: cx, y: cy }
      if (!dp) return
      const a = (dri / Math.max(drugs.length, 1)) * 2 * Math.PI + (dri % 2) * 0.5
      dri++
      pos[n.id] = { x: dp.x + 66 * Math.cos(a), y: dp.y + 66 * Math.sin(a) }
    })

    const edges = data.edges.filter((e) => pos[e.source] && pos[e.target])
    return { positions: pos, edges }
  }, [data])

  return (
    <div>
      <Space style={{ marginBottom: 12 }} direction="vertical">
        <Space>
          <Typography.Text>风险阈值：</Typography.Text>
          <Slider
            min={0} max={80} value={threshold} onChange={setThreshold}
            style={{ width: 200 }} tipFormatter={(v) => `≥${v}`}
          />
          <span style={{ display: 'inline-flex', gap: 14, fontSize: 12.5, color: 'var(--ink-2)', marginLeft: 4 }}>
            {([['机构', '#f0476a'], ['医生', '#f3a32a'], ['药品', '#6d5ef0']] as const).map(([t, c]) => (
              <span key={t} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <i style={{ width: 9, height: 9, borderRadius: '50%', background: c, display: 'inline-block' }} />{t}
              </span>
            ))}
          </span>
        </Space>
        {data?.summary && (
          <Typography.Text type="secondary">
            共 {data.summary.orgs} 机构 · {data.summary.doctors} 医生 · {data.summary.drugs} 药品 · {data.summary.edges} 关系
          </Typography.Text>
        )}
      </Space>

      <Spin spinning={loading}>
        {!data || data.nodes.length === 0 ? (
          <Empty description={data?.note || '暂无高风险关系。请先到「基金监管」运行骗保筛查。'} />
        ) : (
          <svg width="100%" viewBox={`0 0 ${W} ${H}`} style={{ background: 'var(--surface-2)', borderRadius: 16, border: '1px solid var(--border)', maxHeight: 560 }}>
            {/* edges */}
            {edges.map((e, i) => {
              const s = positions[e.source], t = positions[e.target]
              if (!s || !t) return null
              const isRisk = e.type === 'employs'
              return (
                <line key={i} x1={s.x} y1={s.y} x2={t.x} y2={t.y}
                  stroke={isRisk ? '#f0476a' : '#d6dae6'}
                  strokeWidth={Math.max(1, Math.min(e.weight / 3, 4))}
                  strokeOpacity={isRisk ? 0.5 : 0.35}
                />
              )
            })}
            {/* nodes */}
            {data.nodes.map((n) => {
              const p = positions[n.id]
              if (!p) return null
              const r = n.type === 'org' ? 22 : n.type === 'doctor' ? 14 : 9
              const color = TYPE_COLOR[n.type]
              return (
                <Tooltip key={n.id} title={
                  <div>
                    <b>{TYPE_LABEL[n.type]}：{n.label}</b><br />
                    风险分：{n.risk}<br />
                    {n.meta && 'prescriptions' in n.meta && `处方${n.meta.prescriptions}次`}
                  </div>
                }>
                  <g style={{ cursor: 'pointer' }}>
                    {n.risk > 50 && (
                      <circle cx={p.x} cy={p.y} r={r + 6} fill="none"
                        stroke={color} strokeOpacity={0.3} strokeWidth={2} strokeDasharray="3 2" />
                    )}
                    <circle cx={p.x} cy={p.y} r={r} fill={color}
                      fillOpacity={n.type === 'org' ? 0.85 : 0.7}
                      stroke="#fff" strokeWidth={2} />
                    {n.type !== 'drug' && (
                      <text x={p.x} y={p.y + r + 13} textAnchor="middle"
                        fontSize={n.type === 'org' ? 11 : 9.5} fill="#1b1e2b" fontWeight={n.type === 'org' ? 600 : 500}>
                        {n.label.length > 9 ? n.label.slice(0, 8) + '…' : n.label}
                      </text>
                    )}
                  </g>
                </Tooltip>
              )
            })}
          </svg>
        )}
      </Spin>
    </div>
  )
}
