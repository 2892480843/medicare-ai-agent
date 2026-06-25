/* 自有基础组件库 —— 配合 styles.css 的设计系统。
   领域页面统一用这些原子组件，保证视觉一致、不依赖 AntD 默认观感。 */
import type { CSSProperties, ReactNode } from 'react'

type Tone = 'blue' | 'green' | 'red' | 'amber' | 'teal' | 'gray'

/** 页面页眉：模块标 + 标题 + 描述 + 右侧操作 */
export function PageHeader({
  eyebrow, module: mod, title, desc, actions,
}: { eyebrow?: ReactNode; module?: string; title: ReactNode; desc?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div className="page-header-main">
        {(eyebrow || mod) && (
          <div className="page-eyebrow">
            {eyebrow}
            {mod && <span className="tag-f">· {mod}</span>}
          </div>
        )}
        <div className="page-title">{title}</div>
        {desc && <div className="page-desc">{desc}</div>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

/** 卡片容器：可选标题栏（图标 + 标题 + 副标 + 右侧） */
export function Panel({
  title, icon, sub, extra, children, style, bodyStyle, noPad,
}: {
  title?: ReactNode; icon?: ReactNode; sub?: ReactNode; extra?: ReactNode
  children: ReactNode; style?: CSSProperties; bodyStyle?: CSSProperties; noPad?: boolean
}) {
  return (
    <div className="panel" style={style}>
      {(title || extra) && (
        <div className="panel-head">
          {icon && <span className="panel-ic">{icon}</span>}
          {title && <span className="ttl">{title}</span>}
          {sub && <span className="sub">{sub}</span>}
          {extra && <span className="right">{extra}</span>}
        </div>
      )}
      {noPad ? children : <div className="panel-body" style={bodyStyle}>{children}</div>}
    </div>
  )
}

/** 指标卡 */
export function StatCard({
  label, value, unit, foot, icon, color = 'blue',
}: { label: ReactNode; value: ReactNode; unit?: string; foot?: ReactNode; icon?: ReactNode; color?: Tone }) {
  return (
    <div className={`stat c-${color}`}>
      <div className="stat-top">
        <span className="stat-label">{label}</span>
        {icon && <span className="stat-ic">{icon}</span>}
      </div>
      <div className="stat-value">{value}{unit && <span className="unit">{unit}</span>}</div>
      {foot && <div className="stat-foot">{foot}</div>}
    </div>
  )
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return <div className="section-title"><span className="bar" />{children}</div>
}

/** 状态胶囊 */
export function Pill({ tone = 'gray', dot, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  return <span className={`pill ${tone}`}>{dot && <span className="pdot" />}{children}</span>
}

export function EmptyState({ icon, title, desc }: { icon?: ReactNode; title: ReactNode; desc?: ReactNode }) {
  return (
    <div className="empty-state">
      {icon && <div className="ic">{icon}</div>}
      <div className="t">{title}</div>
      {desc && <div className="d">{desc}</div>}
    </div>
  )
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="toolbar">{children}</div>
}

/** 风险等级 → 胶囊 */
export function LevelPill({ level }: { level: string }) {
  const map: Record<string, { tone: Tone; text: string }> = {
    red: { tone: 'red', text: '红牌' },
    yellow: { tone: 'amber', text: '黄牌' },
    blue: { tone: 'blue', text: '蓝牌' },
    high: { tone: 'red', text: '高' },
    medium: { tone: 'amber', text: '中' },
    low: { tone: 'gray', text: '低' },
  }
  const m = map[level] || { tone: 'gray' as Tone, text: level }
  return <Pill tone={m.tone} dot>{m.text}</Pill>
}
