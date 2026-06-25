import { useEffect, useState } from 'react'
import { Card, Col, Row, Empty, Tag, Timeline, Typography, Spin } from 'antd'
import { AlertOutlined, FireOutlined } from '@ant-design/icons'

interface District {
  district: string; claims: number; insurance_paid_cny: number
  max_lead_score: number; risk_score: number; level: string
}
interface AlertEvent {
  id: string; ts: string; kind: string; level: string
  title: string; desc: string; score: number
}

const LEVEL_COLOR: Record<string, string> = {
  red: '#dc2626', yellow: '#d97706', blue: '#3b82f6',
}
const LEVEL_TEXT: Record<string, string> = { red: '红牌', yellow: '黄牌', blue: '正常' }

export default function HeatmapAlerts() {
  const [districts, setDistricts] = useState<District[]>([])
  const [events, setEvents] = useState<AlertEvent[]>([])
  const [loading, setLoading] = useState(false)

  const load = () => {
    setLoading(true)
    Promise.all([
      fetch('/api/v1/regulation/heatmap/districts').then((r) => r.json()),
      fetch('/api/v1/regulation/alerts/feed').then((r) => r.json()),
    ]).then(([h, a]) => {
      setDistricts(h.districts || [])
      setEvents(a.events || [])
    }).finally(() => setLoading(false))
  }

  useEffect(() => { load(); const id = setInterval(load, 8000); return () => clearInterval(id) }, [])

  // max risk for color scaling
  const maxRisk = Math.max(1, ...districts.map((d) => d.risk_score))

  return (
    <Row gutter={16}>
      <Col span={11}>
        <Card title={<span><FireOutlined style={{ color: '#dc2626' }} /> 区域风险热力图</span>} size="small">
          <Spin spinning={loading}>
            {districts.length === 0 ? (
              <Empty description="无数据，请先运行监管扫描" />
            ) : (
              <>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                  {districts.map((d) => {
                    const intensity = d.risk_score / maxRisk
                    const bg = `rgba(${d.level === 'red' ? '220,38,38' : d.level === 'yellow' ? '217,119,6' : '59,130,246'}, ${0.15 + intensity * 0.7})`
                    return (
                      <div key={d.district} style={{
                        background: bg, borderRadius: 8, padding: '12px 8px',
                        textAlign: 'center', border: `1px solid ${LEVEL_COLOR[d.level]}33`,
                        minHeight: 92, display: 'flex', flexDirection: 'column', justifyContent: 'center',
                      }}>
                        <div style={{ fontWeight: 600, fontSize: 13, color: '#0f172a' }}>{d.district}</div>
                        <div style={{ fontSize: 20, fontWeight: 700, color: LEVEL_COLOR[d.level], lineHeight: 1.3 }}>
                          {d.risk_score.toFixed(0)}
                        </div>
                        <Tag color={d.level} style={{ margin: '2px auto 0', fontSize: 10 }}>{LEVEL_TEXT[d.level]}</Tag>
                        <div style={{ fontSize: 10, color: '#64748b', marginTop: 2 }}>¥{(d.insurance_paid_cny / 1000).toFixed(1)}k</div>
                      </div>
                    )
                  })}
                </div>
                <Typography.Text type="secondary" style={{ fontSize: 11, marginTop: 8, display: 'block' }}>
                  色块越深 / 数值越高 = 区域综合风险越大（医保支付规模 × 线索风险）
                </Typography.Text>
              </>
            )}
          </Spin>
        </Card>
      </Col>
      <Col span={13}>
        <Card
          title={<span><AlertOutlined style={{ color: '#d97706' }} /> 实时风险预警流</span>}
          size="small"
          extra={<Tag color="processing">每8秒刷新</Tag>}
        >
          <Spin spinning={loading}>
            {events.length === 0 ? (
              <Empty description="暂无预警事件" />
            ) : (
              <div style={{ maxHeight: 380, overflow: 'auto', paddingRight: 4 }}>
                <Timeline
                  items={events.slice(0, 25).map((e) => ({
                    color: e.level === 'red' ? 'red' : e.level === 'yellow' ? 'orange' : 'gray',
                    children: (
                      <div style={{ paddingBottom: 4 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontWeight: 600, color: '#0f172a', fontSize: 13 }}>
                            {e.level === 'red' && <Tag color="red" style={{ marginRight: 4 }}>高危</Tag>}
                            {e.level === 'yellow' && <Tag color="orange" style={{ marginRight: 4 }}>中危</Tag>}
                            {e.title}
                          </span>
                          {e.score > 0 && <Tag color={e.level}>风险 {e.score.toFixed(0)}</Tag>}
                        </div>
                        <div style={{ color: '#64748b', fontSize: 12, marginTop: 2 }}>{e.desc}</div>
                        {e.ts && <div style={{ color: '#94a3b8', fontSize: 11 }}>{new Date(e.ts).toLocaleString('zh-CN')}</div>}
                      </div>
                    ),
                  }))}
                />
              </div>
            )}
          </Spin>
        </Card>
      </Col>
    </Row>
  )
}
