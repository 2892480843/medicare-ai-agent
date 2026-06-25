import { useEffect, useMemo, useRef, useState } from 'react'
import { Empty, Spin, Slider, Button } from 'antd'
import {
  AimOutlined, CloseOutlined, ZoomInOutlined, ZoomOutOutlined,
} from '@ant-design/icons'

interface GNode {
  id: string; label: string; type: 'org' | 'doctor' | 'drug'
  risk: number; meta: Record<string, unknown>
}
interface GEdge { source: string; target: string; weight: number; type: string }
interface GraphData { nodes: GNode[]; edges: GEdge[]; summary: Record<string, number>; note?: string }

type XY = { x: number; y: number }
type Drag = { mode: 'node' | 'pan'; id?: string; sx: number; sy: number; ox: number; oy: number; moved: boolean }

const TYPE_COLOR: Record<string, string> = { org: '#f0476a', doctor: '#f3a32a', drug: '#6d5ef0' }
const TYPE_LABEL: Record<string, string> = { org: '机构', doctor: '医生', drug: '药品' }
const TYPE_TONE: Record<string, string> = { org: 'red', doctor: 'amber', drug: 'blue' }
const W = 900, H = 560
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))

function layout(data: GraphData): Record<string, XY> {
  const pos: Record<string, XY> = {}
  const orgs = data.nodes.filter((n) => n.type === 'org')
  const doctors = data.nodes.filter((n) => n.type === 'doctor')
  const drugs = data.nodes.filter((n) => n.type === 'drug')
  const cx = W / 2, cy = H / 2
  const ringR = Math.min(W, H) / 2 - 78
  orgs.forEach((n, i) => {
    const a = (i / Math.max(orgs.length, 1)) * 2 * Math.PI - Math.PI / 2
    pos[n.id] = { x: cx + ringR * Math.cos(a), y: cy + ringR * Math.sin(a) }
  })
  const orgOfDoc: Record<string, string> = {}
  data.edges.filter((e) => e.type === 'employs').forEach((e) => { orgOfDoc[e.target] = e.source })
  let di = 0
  doctors.forEach((n) => {
    const op = pos[orgOfDoc[n.id]] || { x: cx, y: cy }
    const a = (di / Math.max(doctors.length, 1)) * 2 * Math.PI
    di++
    pos[n.id] = { x: op.x + 98 * Math.cos(a), y: op.y + 98 * Math.sin(a) }
  })
  const docOfDrug: Record<string, string> = {}
  data.edges.filter((e) => e.type === 'prescribes').forEach((e) => { docOfDrug[e.target] = e.source })
  let ri = 0
  drugs.forEach((n) => {
    const dp = pos[docOfDrug[n.id]] || { x: cx, y: cy }
    const a = (ri / Math.max(drugs.length, 1)) * 2 * Math.PI + (ri % 2) * 0.5
    ri++
    pos[n.id] = { x: dp.x + 68 * Math.cos(a), y: dp.y + 68 * Math.sin(a) }
  })
  return pos
}

export default function FraudNetworkGraph({ minRisk = 30 }: { minRisk?: number }) {
  const [data, setData] = useState<GraphData | null>(null)
  const [loading, setLoading] = useState(false)
  const [threshold, setThreshold] = useState(minRisk)
  const [pos, setPos] = useState<Record<string, XY>>({})
  const [tf, setTf] = useState({ x: 0, y: 0, k: 1 })
  const [sel, setSel] = useState<string | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const drag = useRef<Drag | null>(null)
  const tfRef = useRef(tf); tfRef.current = tf

  useEffect(() => {
    setLoading(true)
    fetch(`/api/v1/regulation/graph/fraud-network?min_risk=${threshold}`)
      .then((r) => r.json()).then((d: GraphData) => setData(d))
      .finally(() => setLoading(false))
  }, [threshold])

  useEffect(() => {
    if (!data) return
    setPos(layout(data)); setSel(null); setTf({ x: 0, y: 0, k: 1 })
  }, [data])

  const edges = useMemo(
    () => (data?.edges || []).filter((e) => pos[e.source] && pos[e.target]),
    [data, pos],
  )
  const neighbors = useMemo(() => {
    if (!sel) return null
    const s = new Set<string>([sel])
    edges.forEach((e) => { if (e.source === sel) s.add(e.target); if (e.target === sel) s.add(e.source) })
    return s
  }, [sel, edges])

  // screen → viewBox helpers (handles letterboxing)
  const metrics = () => {
    const r = svgRef.current!.getBoundingClientRect()
    const scale = Math.min(r.width / W, r.height / H)
    return { r, scale, offX: (r.width - W * scale) / 2, offY: (r.height - H * scale) / 2 }
  }

  // wheel zoom (non-passive)
  useEffect(() => {
    const el = svgRef.current; if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const { r, scale, offX, offY } = metrics()
      const mx = (e.clientX - r.left - offX) / scale
      const my = (e.clientY - r.top - offY) / scale
      const cur = tfRef.current
      const k = clamp(cur.k * (e.deltaY < 0 ? 1.12 : 0.89), 0.45, 3)
      setTf({ k, x: mx - (mx - cur.x) / cur.k * k, y: my - (my - cur.y) / cur.k * k })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const onMove = (e: React.MouseEvent) => {
    const d = drag.current; if (!d) return
    const { scale } = metrics()
    const dx = (e.clientX - d.sx) / scale, dy = (e.clientY - d.sy) / scale
    if (Math.abs(e.clientX - d.sx) + Math.abs(e.clientY - d.sy) > 3) d.moved = true
    if (d.mode === 'pan') setTf((t) => ({ ...t, x: d.ox + dx, y: d.oy + dy }))
    else setPos((p) => ({ ...p, [d.id!]: { x: d.ox + dx / tf.k, y: d.oy + dy / tf.k } }))
  }
  const onUp = () => {
    const d = drag.current; drag.current = null
    if (d && !d.moved) setSel((s) => (d.mode === 'node' ? (s === d.id ? null : d.id!) : null))
  }
  const zoom = (f: number) => setTf((t) => {
    const k = clamp(t.k * f, 0.45, 3)
    return { k, x: W / 2 - (W / 2 - t.x) / t.k * k, y: H / 2 - (H / 2 - t.y) / t.k * k }
  })
  const reset = () => { if (data) { setPos(layout(data)); setTf({ x: 0, y: 0, k: 1 }); setSel(null) } }

  const selNode = data?.nodes.find((n) => n.id === sel) || null
  const legend = [['机构', '#f0476a'], ['医生', '#f3a32a'], ['药品', '#6d5ef0']] as const

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 12, flexWrap: 'wrap' }}>
        <span className="muted" style={{ fontSize: 13 }}>风险阈值</span>
        <Slider min={0} max={80} value={threshold} onChange={setThreshold}
          style={{ width: 160 }} tooltip={{ formatter: (v) => `≥${v}` }} />
        <span style={{ display: 'inline-flex', gap: 13, fontSize: 12.5, color: 'var(--ink-2)' }}>
          {legend.map(([t, c]) => (
            <span key={t} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <i style={{ width: 9, height: 9, borderRadius: '50%', background: c, display: 'inline-block' }} />{t}
            </span>
          ))}
        </span>
        <span style={{ flex: 1 }} />
        {data?.summary && (
          <span className="tertiary" style={{ fontSize: 12 }}>
            {data.summary.orgs} 机构 · {data.summary.doctors} 医生 · {data.summary.drugs} 药品 · {data.summary.edges} 关系
          </span>
        )}
        <Button.Group size="small">
          <Button icon={<ZoomOutOutlined />} onClick={() => zoom(0.83)} />
          <Button icon={<AimOutlined />} onClick={reset} />
          <Button icon={<ZoomInOutlined />} onClick={() => zoom(1.2)} />
        </Button.Group>
      </div>

      <Spin spinning={loading}>
        {!data || data.nodes.length === 0 ? (
          <Empty description={data?.note || '暂无高风险关系。请先到「基金监管」运行骗保筛查。'} />
        ) : (
          <div style={{ position: 'relative' }}>
            <svg
              ref={svgRef} viewBox={`0 0 ${W} ${H}`}
              style={{
                width: '100%', height: 500, display: 'block', userSelect: 'none',
                background: 'var(--surface-2)', borderRadius: 16, border: '1px solid var(--border)',
                cursor: 'grab', touchAction: 'none',
              }}
              onMouseDown={(e) => { drag.current = { mode: 'pan', sx: e.clientX, sy: e.clientY, ox: tf.x, oy: tf.y, moved: false } }}
              onMouseMove={onMove}
              onMouseUp={onUp}
              onMouseLeave={() => { drag.current = null }}
            >
              <defs>
                <filter id="nodeShadow" x="-40%" y="-40%" width="180%" height="180%">
                  <feDropShadow dx="0" dy="2" stdDeviation="3" floodColor="#1b1e2b" floodOpacity="0.18" />
                </filter>
              </defs>
              <g transform={`translate(${tf.x},${tf.y}) scale(${tf.k})`}>
                {edges.map((e, i) => {
                  const s = pos[e.source], t = pos[e.target]
                  const touch = sel != null && (e.source === sel || e.target === sel)
                  const op = sel ? (touch ? 0.75 : 0.05) : (e.type === 'employs' ? 0.5 : 0.3)
                  const col = touch ? '#6d5ef0' : e.type === 'employs' ? '#f0476a' : '#c9cfdd'
                  return (
                    <line key={i} x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke={col}
                      strokeWidth={touch ? 2.4 : clamp(e.weight / 3, 1, 4)} strokeOpacity={op} strokeLinecap="round" />
                  )
                })}
                {data.nodes.map((n) => {
                  const p = pos[n.id]; if (!p) return null
                  const r = n.type === 'org' ? 23 : n.type === 'doctor' ? 15 : 9
                  const isSel = sel === n.id
                  const dim = neighbors ? !neighbors.has(n.id) : false
                  const color = TYPE_COLOR[n.type]
                  const showLabel = n.type !== 'drug' || isSel || hover === n.id || (neighbors?.has(n.id) ?? false)
                  return (
                    <g key={n.id} opacity={dim ? 0.16 : 1} style={{ cursor: 'pointer' }}
                      onMouseDown={(e) => { e.stopPropagation(); drag.current = { mode: 'node', id: n.id, sx: e.clientX, sy: e.clientY, ox: p.x, oy: p.y, moved: false } }}
                      onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                      {(n.risk > 50 || isSel) && (
                        <circle cx={p.x} cy={p.y} r={r + 6} fill="none" stroke={color}
                          strokeOpacity={isSel ? 0.6 : 0.3} strokeWidth={isSel ? 2.5 : 2} strokeDasharray={isSel ? undefined : '3 2'} />
                      )}
                      <circle cx={p.x} cy={p.y} r={r} fill={color} fillOpacity={n.type === 'org' ? 0.92 : 0.8}
                        stroke="#fff" strokeWidth={isSel ? 3 : 2} filter="url(#nodeShadow)" />
                      {showLabel && (
                        <text x={p.x} y={p.y + r + 13} textAnchor="middle"
                          fontSize={n.type === 'org' ? 11.5 : 10} fill="#1b1e2b" fontWeight={n.type === 'org' ? 600 : 500}>
                          {n.label.length > 10 ? n.label.slice(0, 9) + '…' : n.label}
                        </text>
                      )}
                    </g>
                  )
                })}
              </g>
            </svg>

            <div style={{ position: 'absolute', left: 12, bottom: 12, fontSize: 11.5, color: 'var(--ink-3)' }}>
              点击节点聚焦关联 · 拖拽节点排布 · 滚轮缩放 · 拖背景平移
            </div>

            {selNode && (
              <div style={{
                position: 'absolute', top: 12, right: 12, width: 232, background: '#fff',
                border: '1px solid var(--border)', borderRadius: 14, boxShadow: 'var(--shadow-pop)', padding: 15,
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                  <span className={`pill ${TYPE_TONE[selNode.type]}`}>{TYPE_LABEL[selNode.type]}</span>
                  <span style={{ flex: 1 }} />
                  <CloseOutlined style={{ color: 'var(--ink-3)', cursor: 'pointer' }} onClick={() => setSel(null)} />
                </div>
                <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--ink)', lineHeight: 1.3 }}>{selNode.label}</div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, margin: '10px 0' }}>
                  <span style={{ fontSize: 26, fontWeight: 800, color: TYPE_COLOR[selNode.type], fontVariantNumeric: 'tabular-nums' }}>{selNode.risk}</span>
                  <span className="tertiary" style={{ fontSize: 12 }}>风险分</span>
                </div>
                <div style={{ height: 1, background: 'var(--line)', margin: '4px 0 10px' }} />
                <div style={{ fontSize: 12.5, color: 'var(--ink-2)', lineHeight: 1.9 }}>
                  <div>关联节点：{(neighbors?.size ?? 1) - 1} 个</div>
                  {Object.entries(selNode.meta || {}).slice(0, 4).map(([k, v]) => (
                    <div key={k} style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                      <span className="tertiary">{k}</span><span style={{ fontWeight: 600 }}>{String(v)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Spin>
    </div>
  )
}
