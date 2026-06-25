import { useState } from 'react'
import { Layout, Menu, Tag } from 'antd'
import {
  AppstoreOutlined, DashboardOutlined, FileSearchOutlined,
  MessageOutlined, SafetyCertificateOutlined, RobotOutlined,
  TeamOutlined, RadarChartOutlined,
} from '@ant-design/icons'
import SingleAuditPage from './pages/SingleAuditPage'
import BatchAuditPage from './pages/BatchAuditPage'
import DashboardPage from './pages/DashboardPage'
import CasesPage from './pages/CasesPage'
import RegulationPage from './pages/RegulationPage'
import CopilotPage from './pages/CopilotPage'
import ProfilesPage from './pages/ProfilesPage'
import InsightPage from './pages/InsightPage'

const { Header, Sider, Content } = Layout


export default function App() {
  const [page, setPage] = useState<string>('single')

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Header
        className="app-header"
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 12,
        }}
      >
        <span className="brand">
          <span className="brand-mark">
            <SafetyCertificateOutlined style={{ fontSize: 18 }} />
          </span>
          循证明鉴
        </span>
        <span className="brand-subtitle">医保用药合规智能稽核 Agent</span>
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <Tag>v1.0</Tag>
          <Tag>KnowS Powered</Tag>
        </span>
      </Header>
      <Layout>
        <Sider width={196} theme="light">
          <Menu
            mode="inline"
            selectedKeys={[page]}
            onClick={({ key }) => setPage(key)}
            items={[
              { key: 'single', icon: <FileSearchOutlined />, label: '单笔稽核' },
              { key: 'batch', icon: <AppstoreOutlined />, label: '批量审核' },
              { key: 'regulation', icon: <SafetyCertificateOutlined />, label: '基金监管' },
              { key: 'profiles', icon: <TeamOutlined />, label: '风险画像' },
              { key: 'insight', icon: <RadarChartOutlined />, label: '态势洞察' },
              { key: 'copilot', icon: <RobotOutlined />, label: '稽核助手' },
              { key: 'dashboard', icon: <DashboardOutlined />, label: '监管看板' },
              { key: 'cases', icon: <MessageOutlined />, label: '案例反馈' },
            ]}
          />
        </Sider>
        <Content style={{ padding: 20, overflow: 'auto' }}>
          {page === 'single' && <SingleAuditPage />}
          {page === 'batch' && <BatchAuditPage />}
          {page === 'regulation' && <RegulationPage />}
          {page === 'profiles' && <ProfilesPage />}
          {page === 'insight' && <InsightPage />}
          {page === 'copilot' && <CopilotPage />}
          {page === 'dashboard' && <DashboardPage />}
          {page === 'cases' && <CasesPage />}
        </Content>
      </Layout>
    </Layout>
  )
}
