import { useEffect, useState } from 'react'
import {
  Card, Button, Upload, Table, Progress, Tag, InputNumber,
  Space, message, Dropdown,
} from 'antd'
import {
  CloudUploadOutlined, DownloadOutlined, DownOutlined,
  ReloadOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import type { UploadProps } from 'antd'
import {
  runGolden, uploadBatch, listBatches, batchExportUrl,
} from '../api'
import type { Batch } from '../types'
import { PageHeader } from '../ui'

const STATUS_COLOR: Record<string, string> = {
  queued: 'default',
  running: 'processing',
  done: 'success',
  failed: 'error',
}

export default function BatchAuditPage() {
  const [batches, setBatches] = useState<Batch[]>([])
  const [running, setRunning] = useState(false)
  const [limit, setLimit] = useState(10)
  const [concurrency, setConcurrency] = useState(4)

  const refresh = async () => {
    try {
      setBatches(await listBatches())
    } catch (e) {
      console.error(e)
    }
  }

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 3000)
    return () => clearInterval(id)
  }, [])

  const handleGolden = async () => {
    setRunning(true)
    try {
      const r = await runGolden(limit, concurrency)
      message.success(`批次 ${r.batch_id} 已启动（${r.total} 张）`)
      await refresh()
    } catch (e: any) {
      message.error(`启动失败：${e?.response?.data?.detail || e?.message}`)
    } finally {
      setRunning(false)
    }
  }

  const uploadProps: UploadProps = {
    accept: '.csv',
    showUploadList: false,
    beforeUpload: async (file) => {
      setRunning(true)
      try {
        const r = await uploadBatch(file, concurrency)
        message.success(`批次 ${r.batch_id} 已启动（${r.total} 张）`)
        await refresh()
      } catch (e: any) {
        message.error(`上传失败：${e?.response?.data?.detail || e?.message}`)
      } finally {
        setRunning(false)
      }
      return false
    },
  }

  return (
    <>
      <PageHeader
        eyebrow={<><ThunderboltOutlined /> 循证稽核内核</>}
        module="F6 批量离线稽核"
        title="批量稽核"
        desc="对内置黄金集或上传的处方 CSV 跑全量离线稽核，任务化执行、进度可视，支持导出汇总与报告包。"
      />
      <Card
        title={
          <Space>
            <ThunderboltOutlined style={{ color: 'var(--primary)' }} />
            启动批量稽核
          </Space>
        }
        style={{ marginBottom: 16 }}
      >
        <Space size="middle" wrap>
          <span>规模：</span>
          <InputNumber
            value={limit}
            onChange={(v) => v && setLimit(v)}
            min={1}
            max={100}
          />
          <span>并发：</span>
          <InputNumber
            value={concurrency}
            onChange={(v) => v && setConcurrency(v)}
            min={1}
            max={10}
          />
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            onClick={handleGolden}
            loading={running}
          >
            跑黄金集（{limit} 张）
          </Button>
          <Upload {...uploadProps}>
            <Button icon={<CloudUploadOutlined />}>上传 CSV</Button>
          </Upload>
        </Space>
        <div style={{ marginTop: 12, color: '#64748b', fontSize: 13 }}>
          黄金集即项目内置的 100 张已标注处方（覆盖 11 类违规 + 阴性对照）。
          CSV 上传需遵循同一列格式。
        </div>
      </Card>

      <Card
        title={`历史批次 (${batches.length})`}
        extra={
          <Button icon={<ReloadOutlined />} onClick={refresh} size="small">
            刷新
          </Button>
        }
      >
        <Table
          dataSource={batches}
          rowKey="id"
          pagination={{ pageSize: 10 }}
          columns={[
            {
              title: '批次 ID', dataIndex: 'id',
              render: (id: string) => <code>{id}</code>,
            },
            { title: '来源', dataIndex: 'source' },
            { title: '总数', dataIndex: 'total', width: 80 },
            {
              title: '进度',
              key: 'progress',
              render: (_, r: Batch) => (
                <Progress
                  percent={
                    r.total ? Math.floor((r.processed / r.total) * 100) : 0
                  }
                  size="small"
                  status={
                    r.status === 'done'
                      ? 'success'
                      : r.failed > 0
                        ? 'exception'
                        : 'active'
                  }
                />
              ),
            },
            { title: '失败', dataIndex: 'failed', width: 70 },
            {
              title: '状态', dataIndex: 'status', width: 100,
              render: (s: string) => (
                <Tag color={STATUS_COLOR[s] || 'default'}>{s}</Tag>
              ),
            },
            {
              title: '创建时间', dataIndex: 'created_at',
              render: (s: string) => new Date(s).toLocaleString('zh-CN'),
            },
            {
              title: '导出',
              key: 'export',
              width: 120,
              render: (_, r: Batch) => (
                <Dropdown
                  trigger={['click']}
                  disabled={r.processed === 0}
                  menu={{
                    items: [
                      { key: 'csv', label: '汇总 CSV' },
                      { key: 'pdf', label: 'PDF 报告包 (zip)' },
                      { key: 'html', label: 'HTML 报告包 (zip)' },
                    ],
                    onClick: ({ key }: { key: string }) => {
                      window.location.href = batchExportUrl(
                        r.id,
                        key as 'csv' | 'pdf' | 'html',
                      )
                    },
                  }}
                >
                  <Button
                    type="link"
                    icon={<DownloadOutlined />}
                    size="small"
                    disabled={r.processed === 0}
                  >
                    导出 <DownOutlined />
                  </Button>
                </Dropdown>
              ),
            },
          ]}
        />
      </Card>
    </>
  )
}
