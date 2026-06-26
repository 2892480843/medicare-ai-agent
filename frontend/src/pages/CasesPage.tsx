import { useEffect, useState } from 'react'
import {
  Button, Card, Descriptions, Drawer, Dropdown, Select, Space, Table, Tag,
} from 'antd'
import { DownOutlined, FilePdfOutlined, FileTextOutlined, PrinterOutlined } from '@ant-design/icons'
import ViolationsPanel from '../components/ViolationsPanel'
import EvidencePanel from '../components/EvidencePanel'
import { listAudits, reportUrl } from '../api'
import type { AuditRecord } from '../types'
import { PageHeader } from '../ui'

const PAGE_SIZE = 10

export default function CasesPage() {
  const [items, setItems] = useState<AuditRecord[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [typeFilter, setTypeFilter] = useState<string | undefined>()
  const [severityFilter, setSeverityFilter] = useState<string | undefined>()
  const [drawer, setDrawer] = useState<AuditRecord | null>(null)
  const [selectedViolation, setSelectedViolation] = useState<number | null>(null)

  const load = async () => {
    try {
      const r = await listAudits({
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
        violation_type: typeFilter,
        severity: severityFilter,
      })
      setItems(r.items)
      setTotal(r.total)
    } catch (e) {
      console.error(e)
    }
  }

  useEffect(() => {
    load()
  }, [page, typeFilter, severityFilter])

  return (
    <>
      <PageHeader
        eyebrow={<><FileTextOutlined /> 智能协同</>}
        title="案例反馈"
        desc="历史稽核案例可按违规类型 / 严重度检索，点开查看完整判定与循证依据，标注准确或误判反哺模型迭代。"
      />
      <Card
        title={`案例列表（共 ${total}）`}
        extra={
          <Space>
            <Select
              allowClear
              placeholder="筛选违规类型"
              style={{ width: 160 }}
              value={typeFilter}
              onChange={(v) => { setPage(1); setTypeFilter(v) }}
              options={[
                { value: 'off_label_use', label: '超适应症' },
                { value: 'overdose', label: '超剂量' },
                { value: 'interaction', label: '联合用药禁忌' },
                { value: 'contraindicated_population', label: '人群禁忌' },
                { value: 'duplicate', label: '重复用药' },
                { value: 'not_first_line', label: '非一线方案' },
                { value: 'duration_too_long', label: '疗程过长' },
                { value: 'wrong_route', label: '途径错误' },
                { value: 'wrong_frequency', label: '频次错误' },
                { value: 'lack_of_evidence', label: '缺循证支持' },
              ]}
            />
            <Select
              allowClear
              placeholder="筛选严重度"
              style={{ width: 120 }}
              value={severityFilter}
              onChange={(v) => { setPage(1); setSeverityFilter(v) }}
              options={[
                { value: 'high', label: '高' },
                { value: 'medium', label: '中' },
                { value: 'low', label: '低' },
              ]}
            />
          </Space>
        }
      >
        <Table
          dataSource={items}
          rowKey="case_id"
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            onChange: setPage,
          }}
          onRow={(record) => ({
            onClick: () => {
              setDrawer(record)
              setSelectedViolation(record.violations.length > 0 ? 0 : null)
            },
            style: { cursor: 'pointer' },
          })}
          columns={[
            { title: '病例', dataIndex: 'case_id', width: 120 },
            {
              title: '稽核时间', dataIndex: 'audited_at', width: 180,
              render: (s: string) => new Date(s).toLocaleString('zh-CN'),
            },
            {
              title: '违规数', dataIndex: 'violations_count', width: 90,
              render: (n: number) =>
                <Tag color={n > 0 ? 'red' : 'green'}>{n}</Tag>,
            },
            {
              title: '估算金额', dataIndex: 'total_amount_cny', width: 110,
              render: (v: number) => `¥${(v || 0).toFixed(2)}`,
            },
            {
              title: '耗时', dataIndex: 'duration_ms', width: 90,
              render: (ms: number) => `${ms || 0} ms`,
            },
            {
              title: '来源', dataIndex: 'batch_id', width: 130,
              render: (id: string | null) =>
                id ? <Tag>批次 {id}</Tag> : <Tag color="purple">手工</Tag>,
            },
          ]}
        />
      </Card>

      <Drawer
        open={!!drawer}
        onClose={() => setDrawer(null)}
        width={1200}
        title={drawer ? `病例详情 — ${drawer.case_id}` : ''}
        extra={
          drawer && (
            <Dropdown
              trigger={['click']}
              menu={{
                items: [
                  {
                    key: 'print',
                    label: (
                      <Space>
                        <PrinterOutlined /> 打印 / 另存为 PDF（推荐 · 完整中文）
                      </Space>
                    ),
                  },
                  {
                    key: 'pdf',
                    label: (
                      <Space>
                        <FilePdfOutlined /> 下载 PDF（中文）
                      </Space>
                    ),
                  },
                  {
                    key: 'html',
                    label: (
                      <Space>
                        <FileTextOutlined /> 查看 HTML 报告
                      </Space>
                    ),
                  },
                ],
                onClick: ({ key }: { key: string }) => {
                  if (!drawer) return
                  if (key === 'print') {
                    window.open(reportUrl(drawer.case_id, 'html', { autoprint: true }), '_blank')
                  } else if (key === 'pdf') {
                    window.location.href = reportUrl(drawer.case_id, 'pdf')
                  } else {
                    window.open(reportUrl(drawer.case_id, 'html'), '_blank')
                  }
                },
              }}
            >
              <Button icon={<DownOutlined />}>导出报告</Button>
            </Dropdown>
          )
        }
        styles={{ body: { padding: 12, background: '#f5f7fa' } }}
      >
        {drawer && (
          <>
            <Card size="small" style={{ marginBottom: 12 }}>
              <Descriptions size="small" column={3}>
                <Descriptions.Item label="患者">
                  {drawer.prescription.patient.age} 岁{' '}
                  {drawer.prescription.patient.gender === 'M' ? '男' : '女'}{' '}
                  {drawer.prescription.patient.special?.map((s) => (
                    <Tag key={s} color="orange">{s}</Tag>
                  ))}
                </Descriptions.Item>
                <Descriptions.Item label="诊断">
                  {drawer.prescription.diagnosis.map((d) =>
                    `${d.icd10} ${d.text}`
                  ).join('; ')}
                </Descriptions.Item>
                <Descriptions.Item label="药品">
                  {drawer.prescription.medications
                    .map((m) => m.name_cn).join(', ')}
                </Descriptions.Item>
              </Descriptions>
            </Card>
            <div style={{ display: 'flex', gap: 12 }}>
              <div style={{ flex: 1 }}>
                <ViolationsPanel
                  violations={drawer.violations}
                  selectedIdx={selectedViolation}
                  onSelect={setSelectedViolation}
                  duration={drawer.duration_ms}
                  totalAmount={drawer.total_amount_cny}
                />
              </div>
              <div style={{ flex: 1 }}>
                <EvidencePanel
                  violation={
                    selectedViolation !== null
                      ? drawer.violations[selectedViolation] ?? null
                      : null
                  }
                />
              </div>
            </div>
          </>
        )}
      </Drawer>
    </>
  )
}
