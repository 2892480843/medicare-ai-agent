import { Card, List, Tag, Empty, Typography, Steps, Divider, Space } from 'antd'
import { BookOutlined, LinkOutlined, NodeIndexOutlined } from '@ant-design/icons'
import type { Evidence, Violation } from '../types'

const SOURCE_LABEL: Record<string, string> = {
  drug_label: '药品说明书',
  guide: '临床指南',
  paper_en: '英文论文',
  paper_cn: '中文论文',
  trial: '临床试验',
  meeting: '会议',
  fallback_nmpa: 'NMPA 兜底',
  cache: '本地缓存',
}

const SOURCE_COLOR: Record<string, string> = {
  drug_label: 'blue',
  guide: 'green',
  paper_en: 'purple',
  paper_cn: 'magenta',
  trial: 'orange',
  fallback_nmpa: 'default',
}

interface Props {
  violation: Violation | null
}

export default function EvidencePanel({ violation }: Props) {
  return (
    <Card
      title={
        <Space>
          <BookOutlined style={{ color: '#1fb673' }} />
          循证依据
        </Space>
      }
      style={{ minHeight: 600 }}
    >
      {!violation ? (
        <Empty description="点击中间任意一条违规以查看循证依据" />
      ) : (
        <>
          {violation.reasoning_chain.length > 0 && (
            <>
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                <Space>
                  <NodeIndexOutlined style={{ color: '#6d5ef0' }} />
                  判定推理链
                </Space>
              </Typography.Title>
              <Steps
                direction="vertical"
                size="small"
                current={violation.reasoning_chain.length}
                items={violation.reasoning_chain.map((s) => ({
                  title: s,
                  status: 'finish' as const,
                }))}
              />
              <Divider style={{ margin: '14px 0' }} />
            </>
          )}

          <Typography.Title level={5}>
            <Space>
              <BookOutlined style={{ color: '#1fb673' }} />
              证据来源（{violation.evidences.length}）
            </Space>
          </Typography.Title>
          {violation.evidences.length === 0 ? (
            <Empty description="该违规无引用证据（可能为规则匹配）" />
          ) : (
            <List
              className="evidence-list"
              dataSource={violation.evidences}
              renderItem={(e: Evidence) => (
                <List.Item>
                  <div>
                    <Space size={6} wrap>
                      <Tag color={SOURCE_COLOR[e.source] || 'default'}>
                        {SOURCE_LABEL[e.source] || e.source}
                      </Tag>
                      {e.url ? (
                        <a href={e.url} target="_blank" rel="noopener noreferrer"
                           style={{ fontWeight: 600 }}>
                          {e.title} <LinkOutlined />
                        </a>
                      ) : (
                        <span style={{ fontWeight: 600 }}>{e.title}</span>
                      )}
                      {e.relevance > 0 && (
                        <Tag>
                          相关 {(e.relevance * 100).toFixed(0)}%
                        </Tag>
                      )}
                    </Space>
                  </div>
                  <div className="evidence-snippet">{e.snippet}</div>
                </List.Item>
              )}
            />
          )}
        </>
      )}
    </Card>
  )
}
