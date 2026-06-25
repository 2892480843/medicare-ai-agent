import { Table, Tag, Drawer, Descriptions, Typography, Space } from 'antd'
import type { Lead } from '../types'

const SEV_COLOR: Record<string, string> = { high: 'red', medium: 'orange', low: 'gold' }
const SEV_TEXT: Record<string, string> = { high: '高危', medium: '中危', low: '低危' }

const TYPE_LABEL: Record<string, string> = {
  drug_dx_anomaly: '药-诊断关联异常',
  doctor_outlier: '医生用药离群',
  org_cost_outlier: '机构费用离群',
  drug_surge: '药品用量激增',
  swap_high_value_drug: '串换高价药',
  inflated_frequency: '虚记/多记费用',
  split_hospitalization: '分解住院',
  bed_renting: '挂床住院',
  referral_kickback: '转诊回流',
  drg_upcoding: 'DRG 高编',
  low_bar_admission: '低标入院',
  service_skimming: '服务推诿',
  novel_pattern: '新模式候选',
}

interface Props {
  leads: Lead[]
  loading?: boolean
}

export default function LeadTable({ leads, loading }: Props) {
  return (
    <Table<Lead>
      dataSource={leads}
      rowKey="id"
      loading={loading}
      size="small"
      pagination={{ pageSize: 10 }}
      expandable={{
        expandedRowRender: (l) => (
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="推理/证据">
              <Space direction="vertical" size={4}>
                {l.evidence.map((e, i) => (
                  <div key={i}>
                    <Tag color="blue">{e.kind}</Tag>
                    <span style={{ color: '#475569' }}>{e.description}</span>
                    <Typography.Text code style={{ marginLeft: 8 }}>
                      {Object.entries(e.metrics)
                        .map(([k, v]) => `${k}=${typeof v === 'number' ? (Number.isInteger(v) ? v : v.toFixed(2)) : String(v)}`)
                        .join('  ')}
                    </Typography.Text>
                  </div>
                ))}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="处置建议">{l.suggested_action}</Descriptions.Item>
            <Descriptions.Item label="关联结算">
              {l.related_claims.slice(0, 12).map((c) => (
                <Tag key={c} style={{ fontSize: 11 }}>{c}</Tag>
              ))}
              {l.related_claims.length > 12 && <span>…共{l.related_claims.length}笔</span>}
            </Descriptions.Item>
          </Descriptions>
        ),
      }}
      columns={[
        {
          title: '严重度', dataIndex: 'severity', width: 80,
          render: (s: string) => <Tag color={SEV_COLOR[s]}>{SEV_TEXT[s] || s}</Tag>,
        },
        {
          title: '风险分', dataIndex: 'risk_score', width: 80, align: 'right' as const,
          sorter: (a, b) => a.risk_score - b.risk_score,
          render: (v: number) => <span style={{ fontWeight: 600, color: '#dc2626' }}>{v.toFixed(0)}</span>,
        },
        {
          title: '类型', dataIndex: 'lead_type', width: 130,
          render: (t: string) => TYPE_LABEL[t] || t,
        },
        {
          title: '机构', dataIndex: 'org_name', width: 150,
          render: (v: string | null) => v || '—',
        },
        {
          title: '医生', dataIndex: 'doctor_name', width: 120,
          render: (v: string | null) => v || '—',
        },
        { title: '药品', dataIndex: 'drug', width: 130, render: (v: string | null) => v || '—' },
        { title: '描述', dataIndex: 'description' },
      ]}
    />
  )
}
