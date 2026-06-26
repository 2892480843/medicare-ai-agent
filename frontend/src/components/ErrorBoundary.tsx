/* 通用错误边界 —— 渲染期抛错时局部降级，不牵连父层。
   - 路由级：传 fallback 渲染整页 Result（见 App.tsx）。
   - 组件级：缺省渲染紧凑内联兜底 —— 单个重组件（如关系图谱）挂掉只降级那一块，整页照常。 */
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Button } from 'antd'
import { WarningOutlined } from '@ant-design/icons'

type Fallback = (error: Error, reset: () => void) => ReactNode

interface Props {
  children: ReactNode
  /** 兜底标题用，如「关系网络图谱」。 */
  label?: string
  /** 自定义兜底渲染；不传则用紧凑内联样式。 */
  fallback?: Fallback
}

export class ErrorBoundary extends Component<Props, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[ErrorBoundary${this.props.label ? ' · ' + this.props.label : ''}]`, error, info.componentStack)
  }

  reset = () => this.setState({ error: null })

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    if (this.props.fallback) return this.props.fallback(error, this.reset)
    return (
      <div style={{ padding: '36px 16px', textAlign: 'center' }}>
        <WarningOutlined style={{ fontSize: 26, color: 'var(--amber)' }} />
        <div style={{ fontWeight: 650, color: 'var(--ink)', marginTop: 10 }}>
          {this.props.label || '该模块'}加载失败
        </div>
        <div style={{ fontSize: 12.5, color: 'var(--ink-3)', margin: '4px 0 14px' }}>
          {error.message || '渲染时发生错误，可重试。'}
        </div>
        <Button size="small" onClick={this.reset}>重试</Button>
      </div>
    )
  }
}
