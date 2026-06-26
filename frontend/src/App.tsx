import { Suspense, lazy, useEffect, useMemo, useState } from 'react'
import { Button, Result, Spin } from 'antd'
import {
  AlertOutlined, AppstoreOutlined, BankOutlined, ControlOutlined, DashboardOutlined,
  DatabaseOutlined, DollarOutlined, ExperimentOutlined, FileSearchOutlined, LogoutOutlined,
  MessageOutlined, RadarChartOutlined, RobotOutlined, SafetyCertificateOutlined, SearchOutlined,
  TeamOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import LoginPage from './pages/LoginPage'
import { ChartDefs } from './chart'
import { ErrorBoundary } from './components/ErrorBoundary'
import { getMe, getToken, logout, type AuthInfo } from './api'

// 受保护页面按路由懒加载 —— 各自独立 chunk，首屏不再全量打包（recharts 等重依赖随用随载）。
const SingleAuditPage = lazy(() => import('./pages/SingleAuditPage'))
const BatchAuditPage = lazy(() => import('./pages/BatchAuditPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const InsightPage = lazy(() => import('./pages/InsightPage'))
const ProfilesPage = lazy(() => import('./pages/ProfilesPage'))
const CopilotPage = lazy(() => import('./pages/CopilotPage'))
const CasesPage = lazy(() => import('./pages/CasesPage'))
const SystemPage = lazy(() => import('./pages/SystemPage'))
const DataSourcePage = lazy(() => import('./pages/DataSourcePage'))
// 基金监管 —— 按 6 个重点方向拆分的独立页（替代原 RegulationPage 巨页）
const PipelinePage = lazy(() => import('./pages/regulation/PipelinePage'))
const LeadsPage = lazy(() => import('./pages/regulation/LeadsPage'))
const FraudPage = lazy(() => import('./pages/regulation/FraudPage'))
const NewFraudPage = lazy(() => import('./pages/regulation/NewFraudPage'))
const DrgDipPage = lazy(() => import('./pages/regulation/DrgDipPage'))
const FundRiskPage = lazy(() => import('./pages/regulation/FundRiskPage'))

type NavItem = { key: string; label: string; icon: JSX.Element }
const GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: '数据底座',
    items: [
      { key: 'datasource', label: '数据接入', icon: <DatabaseOutlined /> },
    ],
  },
  {
    label: '监管总览',
    items: [
      { key: 'dashboard', label: '监管看板', icon: <DashboardOutlined /> },
      { key: 'insight', label: '态势洞察', icon: <RadarChartOutlined /> },
      { key: 'pipeline', label: '全流程闭环', icon: <ThunderboltOutlined /> },
    ],
  },
  {
    label: '智能审核',
    items: [
      { key: 'single', label: '单笔稽核', icon: <FileSearchOutlined /> },
      { key: 'batch', label: '批量稽核', icon: <AppstoreOutlined /> },
    ],
  },
  {
    label: '线索与筛查',
    items: [
      { key: 'leads', label: '违规线索挖掘', icon: <SearchOutlined /> },
      { key: 'fraud', label: '骗保行为筛查', icon: <AlertOutlined /> },
      { key: 'newfraud', label: '新型欺诈防范', icon: <ExperimentOutlined /> },
    ],
  },
  {
    label: '专项与研判',
    items: [
      { key: 'drgdip', label: 'DRG/DIP 监管', icon: <BankOutlined /> },
      { key: 'fundrisk', label: '基金风险研判', icon: <DollarOutlined /> },
      { key: 'profiles', label: '机构风险画像', icon: <TeamOutlined /> },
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
  datasource: <DataSourcePage />,
  dashboard: <DashboardPage />,
  insight: <InsightPage />,
  pipeline: <PipelinePage />,
  single: <SingleAuditPage />,
  batch: <BatchAuditPage />,
  leads: <LeadsPage />,
  fraud: <FraudPage />,
  newfraud: <NewFraudPage />,
  drgdip: <DrgDipPage />,
  fundrisk: <FundRiskPage />,
  profiles: <ProfilesPage />,
  copilot: <CopilotPage />,
  cases: <CasesPage />,
  system: <SystemPage />,
}

// 懒加载页面 chunk 时的占位 —— 侧栏/顶栏保持可见，仅内容区显示 loading。
function PageLoading() {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', padding: '72px 0' }}>
      <Spin size="large" />
    </div>
  )
}

// 已登录后的应用外壳（侧栏 + 顶栏 + 路由出口）。
function Shell({ me, onLogout }: { me: AuthInfo; onLogout: () => void }) {
  const location = useLocation()
  const [q, setQ] = useState('')
  const groups = useMemo(() => {
    if (!q.trim()) return GROUPS
    return GROUPS
      .map((g) => ({ ...g, items: g.items.filter((it) => it.label.includes(q.trim())) }))
      .filter((g) => g.items.length)
  }, [q])

  return (
    <div className="app-shell">
      <ChartDefs />
      <aside className="app-sider">
        <div className="sider-brand">
          <span className="brand-mark"><SafetyCertificateOutlined /></span>
          <div>
            <div className="brand-name">医审星云</div>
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
                <NavLink
                  key={it.key}
                  to={`/${it.key}`}
                  className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
                >
                  <span className="nav-ic">{it.icon}</span>
                  {it.label}
                </NavLink>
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
          <Button size="small" icon={<LogoutOutlined />} onClick={onLogout}>退出</Button>
        </div>
        <div className="app-content">
          <div className="page">
            <ErrorBoundary
              key={location.pathname}
              fallback={(err, reset) => (
                <Result
                  status="error"
                  title="该页加载失败"
                  subTitle={err.message || '页面渲染时发生错误，可重试或切换其它功能。'}
                  extra={<Button type="primary" onClick={reset}>重试</Button>}
                />
              )}
            >
              <Suspense fallback={<PageLoading />}>
                <Outlet />
              </Suspense>
            </ErrorBoundary>
          </div>
        </div>
      </main>
    </div>
  )
}

export default function App() {
  const [me, setMe] = useState<AuthInfo | null>(null)
  const [checking, setChecking] = useState(true)
  const location = useLocation()

  useEffect(() => {
    if (!getToken()) { setChecking(false); return }
    getMe().then(setMe).catch(() => setMe(null)).finally(() => setChecking(false))
  }, [])
  useEffect(() => {
    const onUnauth = () => setMe(null)
    window.addEventListener('el-unauthorized', onUnauth)
    return () => window.removeEventListener('el-unauthorized', onUnauth)
  }, [])

  if (checking) {
    return (
      <div style={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin size="large" />
      </div>
    )
  }

  // 登录前记下的目标路径，登录成功后跳回；缺省回到监管看板。
  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/dashboard'

  return (
    <Routes>
      <Route
        path="/login"
        element={me ? <Navigate to={from} replace /> : <LoginPage onSuccess={setMe} />}
      />
      <Route
        element={
          me
            ? <Shell me={me} onLogout={() => { logout(); setMe(null) }} />
            : <Navigate to="/login" replace state={{ from: location }} />
        }
      >
        <Route index element={<Navigate to="/dashboard" replace />} />
        {Object.entries(PAGES).map(([key, el]) => (
          <Route key={key} path={key} element={el} />
        ))}
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  )
}
