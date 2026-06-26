import { useEffect, useState } from 'react'
import { Button, Card, Input, Space, Table, Tag, message } from 'antd'
import {
  archiveReport, listAgents, type AgentSpec, type ArchiveResult,
} from '../api'

export default function SystemPage() {
  const [agents, setAgents] = useState<AgentSpec[]>([])
  const [caseId, setCaseId] = useState('')
  const [archived, setArchived] = useState<ArchiveResult | null>(null)

  useEffect(() => {
    listAgents().then(setAgents).catch(() => setAgents([]))
  }, [])

  async function doArchive() {
    if (!caseId.trim()) return
    try {
      setArchived(await archiveReport(caseId.trim()))
      message.success('已归档到对象存储')
    } catch {
      message.error('归档失败（case_id 不存在或尚未稽核）')
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <h2 style={{ margin: 0 }}>系统 · 运维</h2>

      <Card title="多 Agent 编排（4 职能 Agent · /api/v1/agents）" size="small">
        <Table
          dataSource={agents}
          rowKey="name"
          pagination={false}
          size="small"
          columns={[
            { title: 'Agent', dataIndex: 'role' },
            { title: '输入', dataIndex: 'input' },
            { title: '输出', dataIndex: 'output' },
            { title: 'name', dataIndex: 'name', render: (v: string) => <Tag>{v}</Tag> },
          ]}
        />
      </Card>

      <Card title="报告归档（对象存储 S3/MinIO · /reports/.../archive）" size="small">
        <Space wrap>
          <Input
            placeholder="case_id（已稽核）"
            value={caseId}
            onChange={(e) => setCaseId(e.target.value)}
            style={{ width: 240 }}
            onPressEnter={doArchive}
          />
          <Button type="primary" onClick={doArchive}>
            归档 PDF
          </Button>
        </Space>
        {archived && (
          <div style={{ marginTop: 12, fontSize: 13 }}>
            已存：<code>{archived.storage_uri}</code>（{archived.bytes} 字节）·{' '}
            <a href={archived.url} target="_blank" rel="noreferrer">
              下载 PDF
            </a>
          </div>
        )}
      </Card>

      <Card title="可观测性（Prometheus / Grafana）" size="small">
        <Space wrap>
          <a href="http://localhost:3001" target="_blank" rel="noreferrer">
            <Button>Grafana 看板</Button>
          </a>
          <a href="http://localhost:9090" target="_blank" rel="noreferrer">
            <Button>Prometheus</Button>
          </a>
          <a href="/metrics" target="_blank" rel="noreferrer">
            <Button>原始 /metrics</Button>
          </a>
        </Space>
      </Card>
    </div>
  )
}
