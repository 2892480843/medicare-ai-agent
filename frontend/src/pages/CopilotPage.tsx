import { useEffect, useRef, useState } from 'react'
import { Input, Button, Card, Space, Tag } from 'antd'
import { SendOutlined, RobotOutlined, UserOutlined } from '@ant-design/icons'
import { NoteCard, PageHeader } from '../ui'

const { TextArea } = Input

interface Msg {
  role: 'user' | 'assistant'
  content: string
}

const SUGGESTIONS = [
  '康民私立医院有什么风险？',
  '哪些医生开阿奇霉素最多？',
  '基金可支付月数是多少？环比怎么样？',
  '目前最严重的违规线索是哪几条？',
  '帮我总结一下骗保筛查结果',
]

// Lightweight inline renderer: strip **bold**/__bold__ markdown so no raw
// asterisks show; render as <strong>. (No markdown lib installed.)
function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|__[^_]+__)/g)
  return parts.map((p, i) => {
    if (/^\*\*[^*]+\*\*$/.test(p) || /^__[^_]+__$/.test(p)) {
      return <strong key={i}>{p.slice(2, -2)}</strong>
    }
    // strip any stray lone asterisks/underscores that would look like noise
    return <span key={i}>{p.replace(/\*\*/g, '').replace(/__/g, '')}</span>
  })
}

export default function CopilotPage() {
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [contextReady, setContextReady] = useState<boolean | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // check if regulation data exists
    fetch('/api/v1/regulation/overview')
      .then((r) => r.json())
      .then((d) => setContextReady((d.claims_total || 0) > 0))
      .catch(() => setContextReady(false))
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const send = async (text?: string) => {
    const q = (text ?? input).trim()
    if (!q || loading) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', content: q }])
    setLoading(true)
    setMessages((m) => [...m, { role: 'assistant', content: '' }])

    // streaming via fetch + SSE parser
    try {
      const resp = await fetch('/api/v1/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q }),
      })
      const reader = resp.body!.getReader()
      const decoder = new TextDecoder()
      let buf = ''
      let acc = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const payload = line.slice(6)
          if (payload === '[DONE]') continue
          acc += payload === '' ? '\n' : payload
          setMessages((m) => {
            const copy = [...m]
            copy[copy.length - 1] = { role: 'assistant', content: acc }
            return copy
          })
        }
      }
    } catch (e: any) {
      setMessages((m) => {
        const copy = [...m]
        copy[copy.length - 1] = { role: 'assistant', content: `（请求失败：${e?.message}）` }
        return copy
      })
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <PageHeader
        eyebrow={<><RobotOutlined /> 智能协同</>}
        module="F3 稽核对话助手"
        title="稽核对话助手"
        desc="基于实时监管数据的自然语言问答：机构风险、医生画像、基金态势、骗保线索一问即答。"
      />
      <Card
        extra={<Tag color="blue">基于监管数据实时问答</Tag>}
        style={{ minHeight: 560 }}
        styles={{ body: { display: 'flex', flexDirection: 'column', height: 'calc(100vh - 252px)' } }}
      >
      {contextReady === false && (
        <div style={{ marginBottom: 12 }}>
          <Tag color="orange">提示：监管数据为空，助手将无法回答具体问题</Tag>{' '}
          请先到「基金监管」页生成结算数据并运行全流程。
        </div>
      )}

      <div style={{ flex: 1, overflow: 'auto', padding: '8px 4px' }}>
        {messages.length === 0 ? (
          <div style={{ padding: '8px 4px' }}>
            <div style={{ fontSize: 15, fontWeight: 700, color: '#1b1e2b' }}>向稽核助手提问</div>
            <div style={{ color: '#9aa3b2', fontSize: 13, margin: '4px 0 16px' }}>
              基于真实监管数据回答 · 点选下方常见问法快速开始
            </div>
            <div className="grid grid-3">
              {SUGGESTIONS.map((s, i) => (
                <NoteCard
                  key={s}
                  tone={(['mint', 'lav', 'sky', 'lemon'] as const)[i % 4]}
                  title={s}
                  foot="点击提问 →"
                  onClick={() => send(s)}
                />
              ))}
            </div>
          </div>
        ) : (
          messages.map((m, i) => (
            <div key={i} style={{
              display: 'flex',
              flexDirection: m.role === 'user' ? 'row-reverse' : 'row',
              marginBottom: 14,
            }}>
              <div style={{
                width: 32, height: 32, borderRadius: '50%', flexShrink: 0,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                background: m.role === 'user' ? '#2563eb' : '#059669', color: '#fff',
                margin: m.role === 'user' ? '0 0 0 10px' : '0 10px 0 0',
              }}>
                {m.role === 'user' ? <UserOutlined /> : <RobotOutlined />}
              </div>
              <div style={{
                maxWidth: '72%',
                background: m.role === 'user' ? '#2563eb' : '#f8fafc',
                color: m.role === 'user' ? '#fff' : '#0f172a',
                padding: '10px 14px', borderRadius: 12,
                border: m.role === 'user' ? 'none' : '1px solid #e2e8f0',
                whiteSpace: 'pre-wrap', lineHeight: 1.7,
              }}>
                {m.role === 'assistant'
                  ? (m.content
                      ? renderInline(m.content)
                      : (loading && i === messages.length - 1 ? '思考中…' : ''))
                  : (m.content)}
              </div>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      <Space.Compact style={{ width: '100%', marginTop: 8 }}>
        <TextArea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="输入问题，例如：康民医院有什么骗保线索？"
          autoSize={{ minRows: 1, maxRows: 3 }}
          onPressEnter={(e) => {
            if (!e.shiftKey) { e.preventDefault(); send() }
          }}
          disabled={loading}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          onClick={() => send()}
          loading={loading}
          style={{ height: 'auto' }}
        >发送</Button>
      </Space.Compact>
      </Card>
    </>
  )
}
