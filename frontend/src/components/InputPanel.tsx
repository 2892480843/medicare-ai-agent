import {
  Card, Input, Button, Upload, Tag, Divider, Descriptions, Space, message,
} from 'antd'
import {
  UploadOutlined, FileSearchOutlined, EditOutlined,
} from '@ant-design/icons'
import type { UploadProps } from 'antd'
import { extractFromImage } from '../api'
import type { Prescription } from '../types'

const { TextArea } = Input

interface Props {
  text: string
  onChange: (s: string) => void
  loading: boolean
  onSubmit: () => void
  prescription?: Prescription
}

export default function InputPanel({
  text, onChange, loading, onSubmit, prescription,
}: Props) {
  const uploadProps: UploadProps = {
    accept: 'image/*',
    showUploadList: false,
    beforeUpload: async (file) => {
      const hide = message.loading('OCR 识别中…', 0)
      try {
        const t = await extractFromImage(file)
        onChange(t)
        message.success('OCR 完成')
      } catch (e: any) {
        const detail = e?.response?.data?.detail || e?.message || String(e)
        // 当前 LLM(如 DeepSeek 文本模型)可能不支持图片识别，给出明确指引
        const isUnsupported = /不支持图片|vision|image/i.test(detail)
        if (isUnsupported) {
          message.error(
            { content: '当前模型不支持图片识别，请改用「文本粘贴」录入处方，或配置支持 vision 的模型（如 Claude）', duration: 6 },
          )
        } else {
          message.error(`OCR 失败：${detail}`, 5)
        }
      } finally {
        hide()
      }
      return false
    },
  }

  return (
    <Card
      title={
        <Space>
          <EditOutlined style={{ color: '#6d5ef0' }} />
          处方录入
        </Space>
      }
      extra={
        <Upload {...uploadProps}>
          <Button icon={<UploadOutlined />} size="small">OCR 上传</Button>
        </Upload>
      }
      style={{ minHeight: 600 }}
    >
      <TextArea
        value={text}
        onChange={(e) => onChange(e.target.value)}
        rows={8}
        placeholder={
          '粘贴处方/病历文本，例如：\n\n' +
          '患者：女，68 岁，肌酐 132，eGFR 42\n' +
          '诊断：J06.9 病毒性感冒；E11.9 2型糖尿病\n' +
          '处方：\n' +
          '  阿奇霉素片 0.5g qd po 7天\n' +
          '  二甲双胍片 1g tid po 30天'
        }
      />
      <Button
        type="primary"
        block
        loading={loading}
        onClick={onSubmit}
        icon={<FileSearchOutlined />}
        size="large"
        style={{ marginTop: 12 }}
      >
        开始稽核
      </Button>

      {prescription && (
        <>
          <Divider orientation="left" style={{ margin: '20px 0 12px' }}>
            <span style={{ fontSize: 13, color: '#475569' }}>解析结果</span>
          </Divider>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="病例">
              <code style={{
                background: 'var(--surface-2)', padding: '1px 6px',
                borderRadius: 4, fontSize: 12,
              }}>
                {prescription.case_id}
              </code>
            </Descriptions.Item>
            <Descriptions.Item label="患者">
              <Space size={6} wrap>
                <span>
                  {prescription.patient.age} 岁{' '}
                  {prescription.patient.gender === 'M' ? '男' : '女'}
                </span>
                {prescription.patient.special.map((s) => (
                  <Tag color="orange" key={s}>{s}</Tag>
                ))}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="检验">
              <span style={{ color: '#475569', fontFamily: 'monospace' }}>
                {[
                  prescription.patient.labs.creatinine_umol_l &&
                    `Cr ${prescription.patient.labs.creatinine_umol_l}`,
                  prescription.patient.labs.eGFR &&
                    `eGFR ${prescription.patient.labs.eGFR}`,
                  prescription.patient.labs.alt &&
                    `ALT ${prescription.patient.labs.alt}`,
                ]
                  .filter(Boolean)
                  .join(' · ') || '—'}
              </span>
            </Descriptions.Item>
            <Descriptions.Item label="诊断">
              {prescription.diagnosis.map((d) => (
                <div key={d.icd10} style={{ marginBottom: 4 }}>
                  <Tag color="cyan">{d.icd10}</Tag>
                  {d.text}
                </div>
              ))}
            </Descriptions.Item>
            <Descriptions.Item label="处方">
              {prescription.medications.map((m, i) => (
                <div key={i} style={{ marginBottom: 6 }}>
                  <b style={{ color: '#0f172a' }}>{m.name_cn}</b>{' '}
                  <Tag color="blue">{m.dose}</Tag>
                  <Tag>{m.frequency}</Tag>
                  <Tag>{m.route}</Tag>
                  <span style={{ color: '#64748b', fontSize: 12 }}>
                    × {m.duration_days} 天
                  </span>
                </div>
              ))}
            </Descriptions.Item>
          </Descriptions>
        </>
      )}
    </Card>
  )
}
