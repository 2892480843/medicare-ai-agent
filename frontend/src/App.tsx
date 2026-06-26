import { useEffect, useMemo, useState } from 'react'
import { Button, Spin } from 'antd'
import {
  AppstoreOutlined, ControlOutlined, DashboardOutlined, FileSearchOutlined,
  LogoutOutlined, MessageOutlined, RadarChartOutlined, RobotOutlined,
  SafetyCertificateOutlined, SearchOutlined, TeamOutlined,
} from '@ant-design/icons'
import SingleAuditPage from './pages/SingleAuditPage'
import BatchAuditPage from './pages/BatchAuditPage'
import DashboardPage from './pages/DashboardPage'
import CasesPage from './pages/CasesPage'
import RegulationPage from './pages/RegulationPage'
import CopilotPage from './pages/CopilotPage'
import ProfilesPage from './pages/ProfilesPage'
import InsightPage from './pages/InsightPage'
import SystemPage from './pages/SystemPage'
import LoginPage from './pages/LoginPage'
import { ChartDefs } from './chart'
import { getMe, getToken, logout, type AuthInfo } from './api'

type NavItem = { key: string; label: string; icon: JSX.Element }
const GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '循证稽核',
    items: [
      { key: 'single', label: '单笔稽核', icon: <FileSearchOutlined /> },
      { key: 'batch', label: '批量稽核', icon: <AppstoreOutlined /> },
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
  {
    label: '系统',
    items: [
      { key: 'system', label: '系统运维', icon: <ControlOutlined /> },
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
  system: <SystemPage />,
}
export default function App() {
  const [page, setPage] = useState('single')
  const [q, setQ] = useState('')
  const [me, setMe] = useState<AuthInfo | null>(null)
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    if (!getToken()) { setChecking(false); return }
    getMe().then(setMe).catch(() => setMe(null)).finally(() => setChecking(false))
  }, [])
  useEffect(() => {
    const onUnauth = () => setMe(null)
    window.addEventListener('el-unauthorized', onUnauth)
    return () => window.removeEventListener('el-unauthorized', onUnauth)
  }, [])

  const groups = useMemo(() => {
    if (!q.trim()) return GROUPS
    return GROUPS
      .map((g) => ({ ...g, items: g.items.filter((it) => it.label.includes(q.trim())) }))
      .filter((g) => g.items.length)
  }, [q])

  if (checking) {
    return (
      <div style={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin size="large" />
      </div>
    )
  }
  if (!me) return <LoginPage onSuccess={setMe} />

  return (
    <div className="app-shell">
      <ChartDefs />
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
        <div className="app-topbar">
          <span className="topbar-spacer" />
          <span className="topbar-user">
            <span className="avatar">{me.username.slice(0, 1).toUpperCase()}</span>
            <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1.2 }}>
              <span className="u-name">{me.username}</span>
              <span className="u-role">{me.role}</span>
            </span>
          </span>
          <Button size="small" icon={<LogoutOutlined />} onClick={() => { logout(); setMe(null) }}>退出</Button>
        </div>
        <div className="app-content">
          <div className="page">{PAGES[page]}</div>
        </div>
      </main>
    </div>
  )
}
