import { useState } from 'react'
import { Row, Col, message, Dropdown, Button, Space } from 'antd'
import {
  DownOutlined, FilePdfOutlined, FileSearchOutlined, FileTextOutlined,
} from '@ant-design/icons'
import { PageHeader } from '../ui'
import InputPanel from '../components/InputPanel'
import ViolationsPanel from '../components/ViolationsPanel'
import EvidencePanel from '../components/EvidencePanel'
import SimilarCasesPanel from '../components/SimilarCasesPanel'
import { auditFromText, sendFeedback, reportUrl } from '../api'
import type { AuditReport } from '../types'

export default function SingleAuditPage() {
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(false)
  const [report, setReport] = useState<AuditReport | null>(null)
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null)
  const [feedbackSent, setFeedbackSent] = useState<Set<string>>(new Set())

  const handleAudit = async () => {
    if (!text.trim()) {
      message.warning('请粘贴处方或上传图片')
      return
    }
    setLoading(true)
    try {
      const r = await auditFromText(text)
      setReport(r)
      setSelectedIdx(r.violations.length > 0 ? 0 : null)
      setFeedbackSent(new Set())
      message.success(
        `稽核完成：${r.violations.length} 处违规，耗时 ${r.audit_duration_ms} ms`,
      )
    } catch (e: any) {
      const detail = e?.response?.data?.detail || e?.message || String(e)
      message.error(`稽核失败：${detail}`)
    } finally {
      setLoading(false)
    }
  }

  const handleFeedback = async (
    idx: number,
    verdict: 'correct' | 'false_positive',
  ) => {
    if (!report) return
    try {
      await sendFeedback({
        case_id: report.case_id,
        violation_index: idx,
        verdict,
      })
      setFeedbackSent(new Set([...feedbackSent, `${report.case_id}-${idx}`]))
      message.success(verdict === 'correct' ? '已记为准确' : '已记为误判')
    } catch (e: any) {
      message.error(`反馈失败：${e?.response?.data?.detail || e?.message}`)
    }
  }

  const exportMenu = {
    items: [
      {
        key: 'html',
        label: (
          <Space>
            <FileTextOutlined /> HTML 报告（可打印另存 PDF）
          </Space>
        ),
      },
      {
        key: 'pdf',
        label: (
          <Space>
            <FilePdfOutlined /> PDF 摘要（直接下载）
          </Space>
        ),
      },
    ],
    onClick: ({ key }: { key: string }) => {
      if (!report) return
      if (key === 'html') {
        window.open(reportUrl(report.case_id, 'html'), '_blank')
      } else {
        window.location.href = reportUrl(report.case_id, 'pdf')
      }
    },
  }

  return (
    <>
      <PageHeader
        eyebrow={<><FileSearchOutlined /> 循证稽核内核</>}
        module="F2 单笔实时稽核"
        title="单笔实时稽核"
        desc="粘贴处方文本或上传处方图片，循证判定链实时核对适应症 / 剂量 / 相互作用 / 人群禁忌，每条违规附 KnowS 循证依据与处置建议。"
      />
      <Row gutter={16}>
        <Col span={8}>
          <InputPanel
          text={text}
          onChange={setText}
          loading={loading}
          onSubmit={handleAudit}
          prescription={report?.prescription}
        />
      </Col>
      <Col span={8}>
        <ViolationsPanel
          violations={report?.violations || []}
          selectedIdx={selectedIdx}
          onSelect={setSelectedIdx}
          duration={report?.audit_duration_ms}
          totalAmount={report?.total_estimated_amount_cny}
          caseId={report?.case_id}
          onFeedback={handleFeedback}
          feedbackSent={feedbackSent}
        />
        {report && (
          <Dropdown menu={exportMenu} trigger={['click']}>
            <Button block style={{ marginTop: 12 }} icon={<DownOutlined />}>
              导出稽核报告
            </Button>
          </Dropdown>
        )}
      </Col>
      <Col span={8}>
        <EvidencePanel
          violation={
            selectedIdx !== null && report
              ? report.violations[selectedIdx] ?? null
              : null
          }
        />
        {report && <SimilarCasesPanel caseId={report.case_id} />}
      </Col>
      </Row>
    </>
  )
}
