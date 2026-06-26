/* 统一图表样式（recharts 精修）：净坐标轴 + 浅横向网格 + 圆角阴影 tooltip + 渐变 defs */
import type { CSSProperties } from 'react'

export const AXIS = {
  axisLine: false as const,
  tickLine: false as const,
  tick: { fill: '#9aa3b2', fontSize: 11 },
}
export const GRID = {
  strokeDasharray: '4 5',
  stroke: '#eef0f5',
  vertical: false as const,
}
const TT_CONTENT: CSSProperties = {
  borderRadius: 12,
  border: '1px solid #eceef4',
  boxShadow: '0 10px 26px -8px rgba(27,30,70,0.22)',
  fontSize: 12.5,
  padding: '9px 13px',
}
const TT_LABEL: CSSProperties = { color: '#1b1e2b', fontWeight: 700, marginBottom: 3 }
const TT_ITEM: CSSProperties = { color: '#6b7180', padding: 0, fontWeight: 500 }

/** 通用 Tooltip 属性（柱状用淡紫光标，可覆盖 cursor） */
export const tooltip = (cursor?: unknown) => ({
  contentStyle: TT_CONTENT,
  labelStyle: TT_LABEL,
  itemStyle: TT_ITEM,
  cursor: cursor ?? { fill: 'rgba(109,94,240,0.06)' },
})

/** 折线光标 */
export const LINE_CURSOR = { stroke: '#cdd3e2', strokeWidth: 1, strokeDasharray: '4 4' }

/** 复用渐变定义 —— 在应用根渲染一次（独立隐藏 SVG，全局唯一 id，供所有图表引用） */
export function ChartDefs() {
  return (
    <svg width={0} height={0} style={{ position: 'absolute' }} aria-hidden="true">
    <defs>
      <linearGradient id="gBarV" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#8b7bf8" />
        <stop offset="100%" stopColor="#6d5ef0" />
      </linearGradient>
      <linearGradient id="gBarH" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#6d5ef0" />
        <stop offset="100%" stopColor="#9a8cf9" />
      </linearGradient>
      <linearGradient id="gTealH" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#18bfc4" />
        <stop offset="100%" stopColor="#62d6da" />
      </linearGradient>
      <linearGradient id="gAreaPurple" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#6d5ef0" stopOpacity="0.30" />
        <stop offset="100%" stopColor="#6d5ef0" stopOpacity="0" />
      </linearGradient>
      <linearGradient id="gAreaPink" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#ec5e9e" stopOpacity="0.28" />
        <stop offset="100%" stopColor="#ec5e9e" stopOpacity="0" />
      </linearGradient>
      <linearGradient id="gAreaTeal" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#18bfc4" stopOpacity="0.28" />
        <stop offset="100%" stopColor="#18bfc4" stopOpacity="0" />
      </linearGradient>
      <linearGradient id="gAreaAmber" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#f3a32a" stopOpacity="0.32" />
        <stop offset="100%" stopColor="#f3a32a" stopOpacity="0" />
      </linearGradient>
      <linearGradient id="gHeroSpark" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#ffffff" stopOpacity="0.55" />
        <stop offset="100%" stopColor="#ffffff" stopOpacity="0.04" />
      </linearGradient>
    </defs>
    </svg>
  )
}
