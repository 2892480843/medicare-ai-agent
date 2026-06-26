import { useEffect, useState } from 'react'
import { Button, Input, Space, Table, Tag, message } from 'antd'
import {
  ApiOutlined, CloudUploadOutlined, ControlOutlined, FundOutlined,
} from '@ant-design/icons'
import {
  archiveReport, listAgents, type AgentSpec, type ArchiveResult,
} from '../api'
import { PageHeader, Panel } from '../ui'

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
    <>
      <PageHeader
        eyebrow={<><ControlOutlined /> 系统</>}
        title="系统运维"
        desc="查看多 Agent 编排职能、归档稽核报告到对象存储，并直达 Prometheus / Grafana 可观测性看板。"
      />

      <Panel title="多 Agent 编排" icon={<ApiOutlined />} sub="4 职能 Agent · /api/v1/agents" style={{ marginBottom: 16 }}>
        <Table
          dataSource={agents}
          rowKey="name"
          pagination={false}
          size="small"
          columns={[
            { title: 'Agent', dataIndex: 'role' },
            { title: '输入', dataIndex: 'input' },
            { title: '输出', dataIndex: 'output' },
            { title: '代号', dataIndex: 'name', render: (v: string) => <Tag>{v}</Tag> },
          ]}
        />
      </Panel>

      <Panel title="报告归档" icon={<CloudUploadOutlined />} sub="对象存储 S3 / MinIO" style={{ marginBottom: 16 }}>
        <Space wrap>
          <Input
            placeholder="case_id（已稽核）"
            value={caseId}
            onChange={(e) => setCaseId(e.target.value)}
            style={{ width: 240 }}
            onPressEnter={doArchive}
          />
          <Button type="primary" onClick={doArchive}>归档 PDF</Button>
        </Space>
        {archived && (
          <div style={{ marginTop: 12, fontSize: 13 }}>
            已存：<code>{archived.storage_uri}</code>（{archived.bytes} 字节）·{' '}
            <a href={archived.url} target="_blank" rel="noreferrer">下载 PDF</a>
          </div>
        )}
      </Panel>

      <Panel title="可观测性" icon={<FundOutlined />} sub="Prometheus / Grafana">
        <Space wrap>
          <a href={`http://${window.location.hostname}:3011`} target="_blank" rel="noreferrer"><Button>Grafana 看板</Button></a>
          <a href={`http://${window.location.hostname}:9090`} target="_blank" rel="noreferrer"><Button>Prometheus</Button></a>
          <a href="/metrics" target="_blank" rel="noreferrer"><Button>原始 /metrics</Button></a>
        </Space>
      </Panel>
    </>
  )
}
