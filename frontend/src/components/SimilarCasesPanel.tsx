import { useEffect, useState } from 'react'
import { Card, Empty, Spin, Tag } from 'antd'
import { ThunderboltOutlined } from '@ant-design/icons'
import { getSimilarCases, type SimilarCase } from '../api'

const VERDICT: Record<string, { c: string; t: string }> = {
  correct: { c: 'green', t: '确认违规' },
  false_positive: { c: 'red', t: '误报' },
  needs_review: { c: 'gold', t: '待复核' },
}

/** 相似历史判例（P3/P15 pgvector 监管飞轮）。RAG 未启用时给出提示，不报错。 */
export default function SimilarCasesPanel({ caseId }: { caseId?: string }) {
  const [items, setItems] = useState<SimilarCase[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [disabled, setDisabled] = useState(false)

  useEffect(() => {
    if (!caseId) {
      setItems(null)
      return
    }
    setLoading(true)
    setDisabled(false)
    getSimilarCases(caseId, 5)
      .then(setItems)
      .catch((e) => {
        if (e?.response?.status === 503) setDisabled(true)
        setItems([])
      })
      .finally(() => setLoading(false))
  }, [caseId])

  if (!caseId) return null

  return (
    <Card
      size="small"
      style={{ marginTop: 12 }}
      title={
        <span>
          <ThunderboltOutlined style={{ color: '#8b5cf6' }} /> 相似历史判例（监管飞轮）
        </span>
      }
    >
      <Spin spinning={loading}>
        {disabled ? (
          <div style={{ fontSize: 12.5, color: 'var(--ink-3)', lineHeight: 1.6 }}>
            语义飞轮未启用（需 <code>RAG_ENABLED=true</code> + Postgres）。
            开启后基于 pgvector 召回 Top-K 相似历史判例 + 人工标注，越用越准。
          </div>
        ) : !items || items.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无相似历史判例" />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {items.map((s) => {
              const v = s.verdict ? VERDICT[s.verdict] : null
              return (
                <div
                  key={s.case_id}
                  style={{ fontSize: 12.5, borderLeft: '3px solid #8b5cf6', paddingLeft: 8 }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <b>{s.case_id}</b>
                    <span>
                      <Tag color="purple">相似 {(s.similarity * 100).toFixed(0)}%</Tag>
                      {v && <Tag color={v.c}>{v.t}</Tag>}
                    </span>
                  </div>
                  <div style={{ color: 'var(--ink-2)', marginTop: 2 }}>{s.text}</div>
                </div>
              )
            })}
          </div>
        )}
      </Spin>
    </Card>
  )
}
