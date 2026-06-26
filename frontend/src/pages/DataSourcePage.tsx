/* 数据接入中心 —— 基金监管 ②~⑥ 方向（线索/骗保/DRG·DIP/新型欺诈/基金研判）的数据底座。

   结算数据原本只能「一键生成演示数据」（全自动、假数据）。本页给出三条接入路径，
   其中前两条是**手动输入**：
     ① 手动录入：表单逐条填写结算记录，累积成清单后提交 → 监管层即跑在你录入的数据上
     ② 上传文件：上传真实 / 脱敏结算 CSV（容忍中文表头）
     ③ 生成演示：保留一键合成，仅供快速演示
   顶部始终显示「当前数据源」与已接入结算预览，避免误把演示数据当真实数据分析。 */
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Alert, Button, Form, Input, InputNumber, Radio, Select, Space, Table, Tabs, Tag, Upload, message,
} from 'antd'
import type { UploadProps } from 'antd'
import {
  CloudUploadOutlined, DatabaseOutlined, DeleteOutlined, DownloadOutlined, EditOutlined,
  InboxOutlined, PlusOutlined, ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { EmptyState, PageHeader, Panel, Pill, StatCard } from '../ui'
import {
  addManualSettlements, getRegulationOverview, importSettlementsCsv, listSettlements, seedRegulation,
} from '../api'
import type { Overview } from './regulation/shared'
import { SOURCE_META } from './regulation/shared'
import type { SettlementImportResult, SettlementRow } from '../api'

const { Dragger } = Upload

/** 录入清单里的一条草稿（提交前暂存于前端）。 */
interface DraftRow {
  key: string
  org_name: string
  department?: string
  doctor_name?: string
  visit_type: 'outpatient' | 'inpatient'
  visit_date?: string
  diagnosis_icd10?: string
  diagnosis_text?: string
  drug_name?: string
  drug_total_cost_cny?: number
  total_cost_cny: number
  insurance_paid_cny?: number
  drg_code?: string
  drg_weight?: number
  dip_score?: number
  los_days?: number
}

let _seq = 0
const nextKey = () => `d${Date.now()}_${_seq++}`

const VISIT_LABEL: Record<string, string> = { outpatient: '门诊', inpatient: '住院' }

// 模板 CSV：规范中文表头 + 两行示例（一门诊一住院），客户端生成下载，不依赖静态资源。
const TEMPLATE_CSV = [
  '结算单号,机构编码,机构名称,就诊科室,医师姓名,就诊类型,就诊日期,诊断编码,诊断名称,药品名称,药品费用,总费用,医保支付,DRG编码,DRG权重,病种分值,住院天数',
  'JS0001,H3201,市第一人民医院,呼吸科,张伟,门诊,2026-01-05,J06.9,急性上呼吸道感染,阿莫西林胶囊,38.5,72,50.4,,,,',
  'JS0002,H3202,区中心医院,心内科,王强,住院,2026-01-08,I50.9,慢性心力衰竭,呋塞米注射液,260,9800,6860,AH19,1.85,1820,9',
].join('\n')

function downloadTemplate() {
  const blob = new Blob(['﻿' + TEMPLATE_CSV], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = '结算数据导入模板.csv'
  a.click()
  URL.revokeObjectURL(url)
}

export default function DataSourcePage() {
  const [params, setParams] = useSearchParams()
  const [overview, setOverview] = useState<Overview | null>(null)
  const [rows, setRows] = useState<SettlementRow[]>([])
  const [busy, setBusy] = useState(false)

  // 手动录入
  const [form] = Form.useForm<DraftRow>()
  const visitType = Form.useWatch('visit_type', form)
  const [drafts, setDrafts] = useState<DraftRow[]>([])
  const [manualMode, setManualMode] = useState<'append' | 'replace'>('append')

  // 上传
  const [uploadMode, setUploadMode] = useState<'replace' | 'append'>('replace')
  const [uploadResult, setUploadResult] = useState<SettlementImportResult | null>(null)

  const refresh = async () => {
    const [ov, rs] = await Promise.all([
      getRegulationOverview().catch(() => null),
      listSettlements(200).catch(() => [] as SettlementRow[]),
    ])
    setOverview(ov)
    setRows(rs)
  }
  useEffect(() => { void refresh() }, [])

  const tab = params.get('tab') || 'manual'
  const setTab = (t: string) => setParams((p) => { p.set('tab', t); return p }, { replace: true })

  // ---------- 手动录入 ----------
  const addDraft = (v: DraftRow) => {
    setDrafts((d) => [...d, { ...v, key: nextKey() }])
    form.resetFields()
    form.setFieldsValue({ visit_type: v.visit_type }) // 保留就诊类型，连续录入同类更顺手
    message.success('已加入待提交清单')
  }

  const submitDrafts = async () => {
    if (!drafts.length) return message.warning('请先添加至少一条结算记录')
    setBusy(true)
    try {
      const records = drafts.map(({ key, ...rest }) => rest)
      const r = await addManualSettlements(records, manualMode === 'replace')
      message.success(`已${manualMode === 'replace' ? '覆盖' : '追加'}录入 ${r.imported} 条${r.skipped ? `，跳过 ${r.skipped} 条` : ''}`)
      setDrafts([])
      await refresh()
    } catch (e: any) {
      const d = e?.response?.data?.detail
      message.error(typeof d === 'object' ? (d.message || JSON.stringify(d)) : (d || e?.message || '录入失败'))
    } finally {
      setBusy(false)
    }
  }

  const draftExposure = useMemo(
    () => drafts.reduce((s, d) => s + (Number(d.total_cost_cny) || 0), 0),
    [drafts],
  )

  // ---------- 上传 ----------
  const uploadProps: UploadProps = {
    accept: '.csv,text/csv',
    multiple: false,
    showUploadList: false,
    beforeUpload: async (file) => {
      setBusy(true)
      const hide = message.loading('解析并导入中…', 0)
      try {
        const r = await importSettlementsCsv(file, uploadMode === 'replace')
        setUploadResult(r)
        message.success(`导入 ${r.imported} 条${r.skipped ? `，跳过 ${r.skipped} 条` : ''}`)
        await refresh()
      } catch (e: any) {
        const d = e?.response?.data?.detail
        const msg = typeof d === 'object' ? (d.message || JSON.stringify(d)) : (d || e?.message || '导入失败')
        message.error(`导入失败：${msg}`)
      } finally {
        hide(); setBusy(false)
      }
      return false // 阻止 antd 默认上传，全部走我们自己的接口
    },
  }

  // ---------- 演示 ----------
  const genDemo = async () => {
    setBusy(true)
    try {
      const r = await seedRegulation()
      message.success(`已生成演示结算数据 ${r.summary.total_claims} 条`)
      await refresh()
    } catch (e: any) {
      message.error(`生成失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      setBusy(false)
    }
  }

  const srcMeta = (overview?.data_source && SOURCE_META[overview.data_source]) || null

  return (
    <>
      <PageHeader
        eyebrow={<><DatabaseOutlined /> 数据底座</>}
        title="结算数据接入"
        desc="违规线索挖掘 / 骗保筛查 / DRG·DIP 监管 / 基金风险研判共用同一份结算数据。在此手动录入、上传真实 CSV，或一键生成演示数据。"
        actions={<Button icon={<ReloadOutlined />} onClick={refresh}>刷新</Button>}
      />

      {/* 当前数据底座概览 */}
      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <StatCard
          label="当前数据源"
          value={srcMeta ? srcMeta.text : '未接入'}
          color={srcMeta?.tone === 'green' ? 'green' : srcMeta?.tone === 'blue' ? 'blue' : 'gray'}
          icon={<DatabaseOutlined />}
          foot={srcMeta ? srcMeta.desc : '尚无结算数据，请在下方接入'}
        />
        <StatCard label="结算总数" value={(overview?.claims_total ?? 0).toLocaleString()} icon={<DatabaseOutlined />} />
        <StatCard label="已挖线索" color="amber" value={overview?.leads_total ?? 0} />
        <StatCard label="风险标记" color="red" value={overview?.risk_flags_total ?? 0} />
      </div>

      <Panel noPad style={{ marginBottom: 16 }}>
        <Tabs
          activeKey={tab}
          onChange={setTab}
          style={{ padding: '4px 16px 0' }}
          items={[
            {
              key: 'manual',
              label: <span><EditOutlined /> 手动录入</span>,
              children: (
                <div style={{ padding: '4px 4px 16px' }}>
                  <Alert
                    type="info" showIcon style={{ marginBottom: 14 }}
                    message="逐条填写结算记录加入清单，确认后一并提交。每条最少填「机构名称 + 总费用」，其余留空将自动补默认值。"
                  />
                  <Form
                    form={form}
                    layout="vertical"
                    initialValues={{ visit_type: 'outpatient' }}
                    onFinish={addDraft}
                  >
                    <div className="ds-form-grid">
                      <Form.Item name="org_name" label="机构名称" rules={[{ required: true, message: '必填' }]}>
                        <Input placeholder="如：市第一人民医院" />
                      </Form.Item>
                      <Form.Item name="department" label="科室">
                        <Input placeholder="如：心内科" />
                      </Form.Item>
                      <Form.Item name="doctor_name" label="医师姓名">
                        <Input placeholder="如：王强" />
                      </Form.Item>
                      <Form.Item name="visit_type" label="就诊类型">
                        <Select
                          options={[
                            { value: 'outpatient', label: '门诊' },
                            { value: 'inpatient', label: '住院' },
                          ]}
                        />
                      </Form.Item>
                      <Form.Item name="visit_date" label="就诊日期">
                        <Input placeholder="2026-01-05" />
                      </Form.Item>
                      <Form.Item name="diagnosis_icd10" label="诊断编码 ICD-10">
                        <Input placeholder="如：I50.9" />
                      </Form.Item>
                      <Form.Item name="diagnosis_text" label="诊断名称">
                        <Input placeholder="如：慢性心力衰竭" />
                      </Form.Item>
                      <Form.Item name="drug_name" label="主要药品">
                        <Input placeholder="如：呋塞米注射液" />
                      </Form.Item>
                      <Form.Item name="drug_total_cost_cny" label="药品费用 (¥)">
                        <InputNumber min={0} style={{ width: '100%' }} placeholder="260" />
                      </Form.Item>
                      <Form.Item name="total_cost_cny" label="总费用 (¥)" rules={[{ required: true, message: '必填' }]}>
                        <InputNumber min={0} style={{ width: '100%' }} placeholder="9800" />
                      </Form.Item>
                      <Form.Item name="insurance_paid_cny" label="医保支付 (¥)">
                        <InputNumber min={0} style={{ width: '100%' }} placeholder="6860" />
                      </Form.Item>
                      {visitType === 'inpatient' && (
                        <>
                          <Form.Item name="drg_code" label="DRG 编码">
                            <Input placeholder="如：AH19" />
                          </Form.Item>
                          <Form.Item name="drg_weight" label="DRG 权重 / CMI">
                            <InputNumber min={0} step={0.01} style={{ width: '100%' }} placeholder="1.85" />
                          </Form.Item>
                          <Form.Item name="dip_score" label="病种分值 (DIP)">
                            <InputNumber min={0} style={{ width: '100%' }} placeholder="1820" />
                          </Form.Item>
                          <Form.Item name="los_days" label="住院天数">
                            <InputNumber min={0} style={{ width: '100%' }} placeholder="9" />
                          </Form.Item>
                        </>
                      )}
                    </div>
                    <Button type="dashed" htmlType="submit" icon={<PlusOutlined />}>
                      添加到清单
                    </Button>
                  </Form>

                  <div className="ds-staged">
                    <div className="ds-staged-head">
                      <span className="ttl">待提交清单</span>
                      <Pill tone="blue">{drafts.length} 条</Pill>
                      {drafts.length > 0 && (
                        <span className="ds-meta">合计总费用 ¥{draftExposure.toLocaleString()}</span>
                      )}
                      <span className="right">
                        <Space>
                          <Radio.Group
                            size="small" value={manualMode} onChange={(e) => setManualMode(e.target.value)}
                            optionType="button" buttonStyle="solid"
                            options={[{ value: 'append', label: '追加' }, { value: 'replace', label: '覆盖现有' }]}
                          />
                          <Button
                            type="primary" icon={<CloudUploadOutlined />} loading={busy}
                            disabled={!drafts.length} onClick={submitDrafts}
                          >
                            提交录入（{drafts.length}）
                          </Button>
                        </Space>
                      </span>
                    </div>
                    <Table<DraftRow>
                      size="small" rowKey="key" pagination={false} dataSource={drafts}
                      locale={{ emptyText: '清单为空：在上方填写并「添加到清单」' }}
                      columns={[
                        { title: '机构', dataIndex: 'org_name', ellipsis: true },
                        { title: '类型', dataIndex: 'visit_type', width: 64, render: (v: string) => <Tag color={v === 'inpatient' ? 'volcano' : 'blue'}>{VISIT_LABEL[v]}</Tag> },
                        { title: '诊断', dataIndex: 'diagnosis_text', ellipsis: true, render: (t, r) => t || r.diagnosis_icd10 || '—' },
                        { title: '药品', dataIndex: 'drug_name', ellipsis: true, render: (t) => t || '—' },
                        { title: '总费用', dataIndex: 'total_cost_cny', width: 96, align: 'right' as const, render: (v: number) => `¥${(v || 0).toLocaleString()}` },
                        { title: '医保支付', dataIndex: 'insurance_paid_cny', width: 96, align: 'right' as const, render: (v?: number) => v != null ? `¥${v.toLocaleString()}` : '—' },
                        { title: 'DRG', dataIndex: 'drg_code', width: 72, render: (t) => t || '—' },
                        {
                          title: '', width: 44,
                          render: (_, r) => (
                            <Button
                              type="text" size="small" danger icon={<DeleteOutlined />}
                              onClick={() => setDrafts((d) => d.filter((x) => x.key !== r.key))}
                            />
                          ),
                        },
                      ]}
                    />
                  </div>
                </div>
              ),
            },
            {
              key: 'upload',
              label: <span><CloudUploadOutlined /> 上传文件</span>,
              children: (
                <div style={{ padding: '4px 4px 16px' }}>
                  <div className="ds-upload-bar">
                    <Space>
                      <span style={{ color: 'var(--ink-2)' }}>导入方式</span>
                      <Radio.Group
                        value={uploadMode} onChange={(e) => setUploadMode(e.target.value)}
                        optionType="button" buttonStyle="solid"
                        options={[{ value: 'replace', label: '覆盖现有' }, { value: 'append', label: '追加' }]}
                      />
                    </Space>
                    <Button icon={<DownloadOutlined />} onClick={downloadTemplate}>下载导入模板</Button>
                  </div>
                  <Dragger {...uploadProps} disabled={busy} style={{ background: 'var(--surface-2)' }}>
                    <p className="ant-upload-drag-icon"><InboxOutlined /></p>
                    <p className="ant-upload-text">点击或拖拽结算 CSV 到此处导入</p>
                    <p className="ant-upload-hint">
                      容忍中文表头（结算单号 / 机构编码 / 总费用 / 医保支付 / 诊断编码 / DRG编码 / 病种分值…），
                      最少需可识别「总费用」列；不合规的行会被跳过并回报，不影响整体导入。
                    </p>
                  </Dragger>
                  {uploadResult && (
                    <Alert
                      style={{ marginTop: 14 }}
                      type={uploadResult.skipped ? 'warning' : 'success'} showIcon
                      message={`导入完成：成功 ${uploadResult.imported} 条，跳过 ${uploadResult.skipped} 条（${uploadResult.mode === 'replace' ? '覆盖' : '追加'}模式）`}
                      description={uploadResult.errors?.length ? (
                        <ul style={{ margin: '6px 0 0', paddingLeft: 18, maxHeight: 160, overflow: 'auto' }}>
                          {uploadResult.errors.map((er, i) => <li key={i} style={{ fontSize: 12 }}>{er}</li>)}
                        </ul>
                      ) : undefined}
                    />
                  )}
                </div>
              ),
            },
            {
              key: 'demo',
              label: <span><ThunderboltOutlined /> 生成演示</span>,
              children: (
                <div style={{ padding: '4px 4px 20px' }}>
                  <Alert
                    type="warning" showIcon style={{ marginBottom: 16 }}
                    message="演示数据为系统合成（含埋点的骗保 / 高编 / 分解住院案例），仅用于快速体验功能，请勿据此做真实研判。"
                  />
                  <EmptyState
                    icon={<ThunderboltOutlined />}
                    title="一键生成演示结算数据"
                    desc="约 100 条带 ground-truth 标签的结算记录，便于直接体验线索挖掘 / 骗保筛查 / DRG·DIP / 基金研判全流程。"
                  />
                  <div style={{ textAlign: 'center' }}>
                    <Button type="primary" size="large" icon={<ThunderboltOutlined />} loading={busy} onClick={genDemo}>
                      生成演示数据
                    </Button>
                  </div>
                </div>
              ),
            },
          ]}
        />
      </Panel>

      {/* 已接入结算预览 */}
      <Panel
        title="已接入结算预览"
        icon={<DatabaseOutlined />}
        sub={overview ? `共 ${overview.claims_total.toLocaleString()} 条，显示前 ${rows.length}` : ''}
      >
        <Table<SettlementRow>
          size="small" rowKey="claim_id" pagination={{ pageSize: 8, hideOnSinglePage: true }}
          dataSource={rows}
          locale={{ emptyText: '尚无结算数据，请在上方接入' }}
          columns={[
            { title: '结算单号', dataIndex: 'claim_id', width: 130, ellipsis: true },
            { title: '机构', dataIndex: 'org_name', ellipsis: true },
            { title: '类型', dataIndex: 'visit_type', width: 64, render: (v: string) => <Tag color={v === 'inpatient' ? 'volcano' : 'blue'}>{VISIT_LABEL[v] || v}</Tag> },
            { title: '诊断', dataIndex: 'diagnosis_text', ellipsis: true, render: (t, r) => t || r.diagnosis_icd10 || '—' },
            { title: '药品', dataIndex: 'drug_name', ellipsis: true, render: (t) => t || '—' },
            { title: '总费用', dataIndex: 'total_cost_cny', width: 100, align: 'right' as const, render: (v: number) => `¥${(v || 0).toLocaleString()}` },
            { title: '医保支付', dataIndex: 'insurance_paid_cny', width: 100, align: 'right' as const, render: (v: number) => `¥${(v || 0).toLocaleString()}` },
            { title: 'DRG', dataIndex: 'drg_code', width: 72, render: (t) => t || '—' },
          ]}
        />
      </Panel>
    </>
  )
}
