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

/** 上传前在浏览器内压缩图片：长边降到 ~2200px 并转 JPEG —— 几 MB 的手机拍照可压到
 *  几百 KB，避免 nginx/后端 413、同时加速 OCR。任何异常都回退原图，绝不阻断用户。 */
async function downscaleImage(file: File, maxDim = 2200, quality = 0.88): Promise<File> {
  // 已经较小的 JPEG/WebP 直接放行；PNG 仍走压缩（去透明通道、显著减体积）
  if (file.size <= 1024 * 1024 && !/png/i.test(file.type)) return file
  try {
    const dataUrl: string = await new Promise((res, rej) => {
      const fr = new FileReader()
      fr.onload = () => res(fr.result as string)
      fr.onerror = () => rej(fr.error)
      fr.readAsDataURL(file)
    })
    const img: HTMLImageElement = await new Promise((res, rej) => {
      const im = new Image()
      im.onload = () => res(im)
      im.onerror = () => rej(new Error('image decode failed'))
      im.src = dataUrl
    })
    const longest = Math.max(img.width, img.height)
    if (longest <= maxDim && file.size <= 1024 * 1024) return file
    const scale = Math.min(1, maxDim / longest)
    const w = Math.round(img.width * scale)
    const h = Math.round(img.height * scale)
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d')
    if (!ctx) return file
    ctx.fillStyle = '#fff'                 // 拍平透明通道，避免 JPEG 透明区变黑
    ctx.fillRect(0, 0, w, h)
    ctx.drawImage(img, 0, 0, w, h)
    const blob: Blob | null = await new Promise((res) =>
      canvas.toBlob((b) => res(b), 'image/jpeg', quality),
    )
    if (!blob || blob.size >= file.size) return file   // 压不动就用原图
    const base = file.name.replace(/\.[^.]+$/, '') || 'scan'
    return new File([blob], `${base}.jpg`, { type: 'image/jpeg' })
  } catch {
    return file
  }
}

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
        const prepared = await downscaleImage(file)   // 先压缩，避免大图 413、加速 OCR
        const t = await extractFromImage(prepared)
        onChange(t)
        message.success('OCR 完成')
      } catch (e: any) {
        const status = e?.response?.status
        const detail = e?.response?.data?.detail || e?.message || String(e)
        // 当前 LLM(如 DeepSeek 文本模型)可能不支持图片识别，给出明确指引
        const isUnsupported = /不支持图片|vision|image/i.test(detail)
        if (status === 413) {
          // 已客户端压缩仍超限：多半是网关 client_max_body_size 太小，或图片极大
          message.error({ content: '图片过大被服务器拒绝（413）。已尝试压缩仍超限，请换更小/更低分辨率的图片，或联系管理员调高网关上传上限。', duration: 7 })
        } else if (isUnsupported) {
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
    >
      <TextArea
        value={text}
        onChange={(e) => onChange(e.target.value)}
        rows={10}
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
