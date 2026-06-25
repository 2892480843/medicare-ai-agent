import { useState } from 'react'
import {
  AppstoreOutlined, DashboardOutlined, FileSearchOutlined, MessageOutlined,
  RadarChartOutlined, RobotOutlined, SafetyCertificateOutlined, TeamOutlined,
} from '@ant-design/icons'
import SingleAuditPage from './pages/SingleAuditPage'
import BatchAuditPage from './pages/BatchAuditPage'
import DashboardPage from './pages/DashboardPage'
import CasesPage from './pages/CasesPage'
import RegulationPage from './pages/RegulationPage'
import CopilotPage from './pages/CopilotPage'
import ProfilesPage from './pages/ProfilesPage'
import InsightPage from './pages/InsightPage'

type NavItem = { key: string; label: string; icon: JSX.Element; f: string }
const GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '循证稽核',
    items: [
      { key: 'single', label: '单笔稽核', icon: <FileSearchOutlined />, f: 'F2' },
      { key: 'batch', label: '批量审核', icon: <AppstoreOutlined />, f: 'F6' },
    ],
  },
  {
    label: '基金监管',
    items: [
      { key: 'regulation', label: '基金监管', icon: <SafetyCertificateOutlined />, f: 'F9–F14' },
      { key: 'profiles', label: '风险画像', icon: <TeamOutlined />, f: 'F9' },
      { key: 'insight', label: '态势洞察', icon: <RadarChartOutlined />, f: 'F8' },
      { key: 'dashboard', label: '监管看板', icon: <DashboardOutlined />, f: 'F8' },
    ],
  },
  {
    label: '智能协同',
    items: [
      { key: 'copilot', label: '稽核助手', icon: <RobotOutlined />, f: 'F3' },
      { key: 'cases', label: '案例反馈', icon: <MessageOutlined />, f: 'F7' },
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

export default function App() {
  const [page, setPage] = useState('single')

  return (
    <div className="app-shell" style={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <header className="app-header">
        <span className="brand">
          <span className="brand-mark"><SafetyCertificateOutlined style={{ fontSize: 18 }} /></span>
          <span className="brand-name">循证明鉴</span>
          <span className="brand-sub">医保基金监管智能体</span>
        </span>
        <span className="header-spacer" />
        <span className="header-chip"><span className="dot" />演示数据</span>
        <span className="header-chip">KnowS 循证</span>
        <span className="header-chip">v1.0</span>
      </header>

      <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
        <aside
          className="app-sider"
          style={{ width: 'var(--sider-w)', flexShrink: 0, display: 'flex', flexDirection: 'column' }}
        >
          <nav className="nav">
            {GROUPS.map((g) => (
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
                    <span
                      className="pill gray"
                      style={{ marginLeft: 'auto', height: 18, fontSize: 10.5, padding: '0 7px' }}
                    >
                      {it.f}
                    </span>
                  </div>
                ))}
              </div>
            ))}
          </nav>
          <div className="sider-foot">
            循证医学判定链驱动<br />用药合规 · 骗保筛查 · 基金研判
          </div>
        </aside>

        <main className="app-content" style={{ flex: 1, minWidth: 0 }}>
          <div className="page">{PAGES[page]}</div>
        </main>
      </div>
    </div>
  )
}
