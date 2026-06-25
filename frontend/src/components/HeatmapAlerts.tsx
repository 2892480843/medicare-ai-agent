import { useEffect, useState } from 'react'
import { Card, Col, Row, Empty, Timeline, Spin } from 'antd'
import { AlertOutlined, FireOutlined } from '@ant-design/icons'
import { Pill } from '../ui'

interface District {
  district: string; claims: number; insurance_paid_cny: number
  max_lead_score: number; risk_score: number; level: string
}
interface AlertEvent {
  id: string; ts: string; kind: string; level: string
  title: string; desc: string; score: number
}

type Tone = 'red' | 'amber' | 'blue'
const LV: Record<string, { c: string; rgb: string; text: string; tone: Tone }> = {
  red: { c: '#f0476a', rgb: '240,71,106', text: '红牌', tone: 'red' },
  yellow: { c: '#f3a32a', rgb: '243,163,42', text: '黄牌', tone: 'amber' },
  blue: { c: '#5b8def', rgb: '91,141,239', text: '正常', tone: 'blue' },
}

const KIND_CN: Record<string, string> = {
  referral_kickback: '转诊回流', bed_renting: '挂床住院', split_hospitalization: '分解住院',
  swap_high_value_drug: '串换高价药', inflated_frequency: '虚记多记', drg_upcoding: 'DRG高编',
  low_bar_admission: '低标入院', novel_pattern: '新型异常', drug_dx_anomaly: '药品-诊断异常',
  doctor_outlier: '医生用药离群', org_cost_outlier: '机构费用离群', drug_surge: '用量激增',
  service_skimming: '服务推诿', org_risk: '机构综合风险', fund_solvent: '基金可支付', spend_surge: '支出环比',
}
const cnTitle = (e: AlertEvent) => {
  const parts = e.title.split(' · ')
  if (parts.length >= 2 && KIND_CN[parts[0]]) {
    return [KIND_CN[parts[0]], ...parts.slice(1)].join(' · ')
  }
  return e.title
}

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

  const maxRisk = Math.max(1, ...districts.map((d) => d.risk_score))

  return (
    <Row gutter={16}>
      <Col span={11}>
        <Card size="small" title={<span><FireOutlined style={{ color: '#f0476a' }} /> 区域风险热力图</span>}>
          <Spin spinning={loading}>
            {districts.length === 0 ? (
              <Empty description="无数据，请先运行监管扫描" />
            ) : (
              <>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10 }}>
                  {districts.map((d) => {
                    const lv = LV[d.level] || LV.blue
                    const intensity = d.risk_score / maxRisk
                    return (
                      <div key={d.district} style={{
                        background: `rgba(${lv.rgb}, ${0.10 + intensity * 0.42})`,
                        borderRadius: 14, padding: '14px 10px', textAlign: 'center',
                        minHeight: 108, display: 'flex', flexDirection: 'column',
                        alignItems: 'center', justifyContent: 'center', gap: 5,
                      }}>
                        <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--ink)' }}>{d.district}</div>
                        <div style={{ fontSize: 24, fontWeight: 800, color: lv.c, lineHeight: 1.05 }}>
                          {d.risk_score.toFixed(0)}
                        </div>
                        <Pill tone={lv.tone}>{lv.text}</Pill>
                        <div style={{ fontSize: 11, color: 'var(--ink-3)' }}>¥{(d.insurance_paid_cny / 1000).toFixed(1)}k</div>
                      </div>
                    )
                  })}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--ink-3)', marginTop: 12 }}>
                  色块越深 / 数值越高 = 区域综合风险越大（医保支付规模 × 线索风险）
                </div>
              </>
            )}
          </Spin>
        </Card>
      </Col>
      <Col span={13}>
        <Card
          size="small"
          title={<span><AlertOutlined style={{ color: '#f3a32a' }} /> 实时风险预警流</span>}
          extra={<Pill tone="blue">每 8 秒刷新</Pill>}
        >
          <Spin spinning={loading}>
            {events.length === 0 ? (
              <Empty description="暂无预警事件" />
            ) : (
              <div style={{ maxHeight: 380, overflow: 'auto', paddingRight: 6, paddingTop: 6 }}>
                <Timeline
                  items={events.slice(0, 25).map((e) => {
                    const lv = LV[e.level] || LV.blue
                    return {
                      color: lv.c,
                      children: (
                        <div style={{ paddingBottom: 8 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                            <span style={{ fontWeight: 600, color: 'var(--ink)', fontSize: 13, display: 'inline-flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                              {e.level === 'red' && <Pill tone="red">高危</Pill>}
                              {e.level === 'yellow' && <Pill tone="amber">中危</Pill>}
                              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{cnTitle(e)}</span>
                            </span>
                            {e.score > 0 && <span style={{ flexShrink: 0 }}><Pill tone={lv.tone}>风险 {e.score.toFixed(0)}</Pill></span>}
                          </div>
                          <div style={{ color: 'var(--ink-2)', fontSize: 12.5, marginTop: 4, lineHeight: 1.6 }}>{e.desc}</div>
                          {e.ts && <div style={{ color: 'var(--ink-3)', fontSize: 11, marginTop: 3 }}>{new Date(e.ts).toLocaleString('zh-CN')}</div>}
                        </div>
                      ),
                    }
                  })}
                />
              </div>
            )}
          </Spin>
        </Card>
      </Col>
    </Row>
  )
}
