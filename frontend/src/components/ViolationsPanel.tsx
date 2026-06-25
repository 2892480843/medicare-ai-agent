import { Card, List, Tag, Empty, Statistic, Row, Col, Space, Button, Tooltip } from 'antd'
import { CheckCircleOutlined, CloseCircleOutlined, WarningOutlined } from '@ant-design/icons'
import type { Violation } from '../types'

const SEV_COLOR: Record<string, string> = { high: 'red', medium: 'orange', low: 'gold' }
const SEV_TEXT: Record<string, string> = { high: '高危', medium: '中危', low: '低危' }

const TYPE_LABEL: Record<string, string> = {
  off_label_use: '超适应症',
  overdose: '超剂量',
  wrong_route: '途径错误',
  wrong_frequency: '频次错误',
  duration_too_long: '疗程过长',
  duration_too_short: '疗程过短',
  interaction: '联合用药禁忌',
  duplicate: '重复用药',
  contraindicated_population: '人群禁忌',
  not_first_line: '非一线方案',
  lack_of_evidence: '缺循证支持',
}

const VERDICT_COLOR: Record<string, string> = {
  violation: 'red',
  suspicious: 'orange',
  needs_review: 'gold',
  compliant: 'green',
}

const VERDICT_TEXT: Record<string, string> = {
  violation: '违规',
  suspicious: '可疑',
  needs_review: '待复核',
  compliant: '合规',
}

interface Props {
  violations: Violation[]
  selectedIdx: number | null
  onSelect: (i: number) => void
  duration?: number
  totalAmount?: number
  caseId?: string
  onFeedback?: (idx: number, verdict: 'correct' | 'false_positive') => void
  feedbackSent?: Set<string>
}

export default function ViolationsPanel({
  violations, selectedIdx, onSelect, duration, totalAmount,
  caseId, onFeedback, feedbackSent,
}: Props) {
  return (
    <Card
      title={
        <Space>
          <WarningOutlined style={{ color: '#f0476a' }} />
          违规清单
          <Tag color={violations.length > 0 ? 'red' : 'default'}>
            {violations.length}
          </Tag>
        </Space>
      }
      style={{ minHeight: 600 }}
    >
      {duration !== undefined && (
        <Row gutter={16} style={{ marginBottom: 16 }}>
          <Col span={8}>
            <Statistic title="违规数" value={violations.length} />
          </Col>
          <Col span={8}>
            <Statistic
              title="估算金额"
              value={totalAmount || 0}
              prefix="¥"
              precision={2}
            />
          </Col>
          <Col span={8}>
            <Statistic title="耗时" value={duration} suffix="ms" />
          </Col>
        </Row>
      )}

      {violations.length === 0 ? (
        <Empty
          description={duration === undefined ? '请先在左侧录入处方' : '未发现违规'}
        />
      ) : (
        <List
          className="violation-list"
          dataSource={violations}
          renderItem={(v, i) => {
            const fbKey = `${caseId}-${i}`
            const fbDone = feedbackSent?.has(fbKey)
            const cls = [
              `severity-${v.severity}`,
              selectedIdx === i ? 'selected' : '',
            ].filter(Boolean).join(' ')
            return (
              <List.Item
                onClick={() => onSelect(i)}
                className={cls}
              >
                <List.Item.Meta
                  title={
                    <Space wrap size={6}>
                      <Tag color={SEV_COLOR[v.severity]}>
                        {SEV_TEXT[v.severity] || v.severity}
                      </Tag>
                      <Tag color="blue">
                        {TYPE_LABEL[v.type] || v.type}
                      </Tag>
                      <Tag color={VERDICT_COLOR[v.verdict] || 'default'}>
                        {VERDICT_TEXT[v.verdict] || v.verdict}
                      </Tag>
                      <span style={{ color: '#0f172a', fontWeight: 600 }}>
                        {v.drug}
                      </span>
                    </Space>
                  }
                  description={
                    <>
                      <div style={{ marginTop: 6, color: '#334155' }}>
                        {v.description}
                      </div>
                      <div style={{
                        marginTop: 6, color: '#64748b', fontSize: 12,
                      }}>
                        建议：{v.suggested_action}
                      </div>
                      {v.estimated_amount_cny != null && (
                        <Tag color="red" style={{ marginTop: 6 }}>
                          ¥{v.estimated_amount_cny.toFixed(2)}
                        </Tag>
                      )}
                      {onFeedback && caseId && (
                        <div
                          style={{ marginTop: 10 }}
                          onClick={(e) => e.stopPropagation()}
                        >
                          <Space size={6}>
                            <Tooltip title={fbDone ? '已反馈' : '判定准确'}>
                              <Button
                                size="small"
                                icon={<CheckCircleOutlined />}
                                disabled={fbDone}
                                onClick={() => onFeedback(i, 'correct')}
                              >
                                准确
                              </Button>
                            </Tooltip>
                            <Tooltip title={fbDone ? '已反馈' : '误判'}>
                              <Button
                                size="small"
                                danger
                                icon={<CloseCircleOutlined />}
                                disabled={fbDone}
                                onClick={() => onFeedback(i, 'false_positive')}
                              >
                                误判
                              </Button>
                            </Tooltip>
                          </Space>
                        </div>
                      )}
                    </>
                  }
                />
              </List.Item>
            )
          }}
        />
      )}
    </Card>
  )
}
