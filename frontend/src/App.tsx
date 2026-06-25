import { useMemo, useState } from 'react'
import {
  AppstoreOutlined, BellOutlined, DashboardOutlined, FileSearchOutlined,
  MessageOutlined, RadarChartOutlined, RobotOutlined, SafetyCertificateOutlined,
  SearchOutlined, TeamOutlined,
} from '@ant-design/icons'
import SingleAuditPage from './pages/SingleAuditPage'
import BatchAuditPage from './pages/BatchAuditPage'
import DashboardPage from './pages/DashboardPage'
import CasesPage from './pages/CasesPage'
import RegulationPage from './pages/RegulationPage'
import CopilotPage from './pages/CopilotPage'
import ProfilesPage from './pages/ProfilesPage'
import InsightPage from './pages/InsightPage'

type NavItem = { key: string; label: string; icon: JSX.Element }
const GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '循证稽核',
    items: [
      { key: 'single', label: '单笔稽核', icon: <FileSearchOutlined /> },
      { key: 'batch', label: '批量审核', icon: <AppstoreOutlined /> },
    ],
  },
  {
    label: '基金监管',
    items: [
      { key: 'regulation', label: '基金监管', icon: <SafetyCertificateOutlined /> },
      { key: 'profiles', label: '风险画像', icon: <TeamOutlined /> },
      { key: 'insight', label: '态势洞察', icon: <RadarChartOutlined /> },
      { key: 'dashboard', label: '监管看板', icon: <DashboardOutlined /> },
    ],
  },
  {
    label: '智能协同',
    items: [
      { key: 'copilot', label: '稽核助手', icon: <RobotOutlined /> },
      { key: 'cases', label: '案例反馈', icon: <MessageOutlined /> },
    ],
  },
]

const PAGES: Record<string, JSX.Element> = {
  single: <SingleAuditPage />,
  batch: <BatchAuditPage />,
  regulation: <RegulationPage />,
  profiles: <ProfilesPage />,
  insight: <InsightPage />,
  dashboard: <DashboardPage />,
  copilot: <CopilotPage />,
  cases: <CasesPage />,
}
const LABELS: Record<string, string> = Object.fromEntries(
  GROUPS.flatMap((g) => g.items.map((it) => [it.key, it.label])),
)

export default function App() {
  const [page, setPage] = useState('single')
  const [q, setQ] = useState('')

  const groups = useMemo(() => {
    if (!q.trim()) return GROUPS
    return GROUPS
      .map((g) => ({ ...g, items: g.items.filter((it) => it.label.includes(q.trim())) }))
      .filter((g) => g.items.length)
  }, [q])

  return (
    <div className="app-shell">
      <aside className="app-sider">
        <div className="sider-brand">
          <span className="brand-mark"><SafetyCertificateOutlined /></span>
          <div>
            <div className="brand-name">循证明鉴</div>
            <div className="brand-sub">医保基金监管</div>
          </div>
        </div>
        <div className="sider-search">
          <div className="box">
            <SearchOutlined />
            <input placeholder="搜索功能…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <nav className="nav">
          {groups.length ? groups.map((g) => (
            <div className="nav-group" key={g.label}>
              <div className="nav-group-label">{g.label}</div>
              {g.items.map((it) => (
                <div
                  key={it.key}
                  className={`nav-item${page === it.key ? ' active' : ''}`}
                  onClick={() => setPage(it.key)}
                >
                  <span className="nav-ic">{it.icon}</span>
                  {it.label}
                </div>
              ))}
            </div>
          )) : <div className="nav-empty">无匹配功能</div>}
        </nav>
        <div className="sider-foot">循证医学判定链驱动 · v1.0</div>
      </aside>

      <main className="app-main">
        <header className="app-topbar">
          <span className="topbar-title">{LABELS[page]}</span>
          <span className="topbar-spacer" />
          <span className="icon-btn" title="通知"><BellOutlined /><span className="badge-dot" /></span>
          <span className="topbar-user">
            <span className="avatar">稽</span>
            <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.2 }}>
              <span className="u-name">稽核员</span>
              <span className="u-role">监管中心</span>
            </span>
          </span>
        </header>
        <div className="app-content">
          <div className="page">{PAGES[page]}</div>
        </div>
      </main>
    </div>
  )
}
