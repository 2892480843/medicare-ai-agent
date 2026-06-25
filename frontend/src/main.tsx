import React from 'react'
import ReactDOM from 'react-dom/client'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import App from './App'
import './styles.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#1d4ed8',
          colorInfo: '#1d4ed8',
          colorBgLayout: '#f5f7fb',
          colorBorder: '#e5e9f0',
          colorBorderSecondary: '#eef1f6',
          colorText: '#0f1b2d',
          colorTextSecondary: '#475569',
          colorTextTertiary: '#8a98a9',
          colorSuccess: '#059669',
          colorWarning: '#d97706',
          colorError: '#dc2626',
          borderRadius: 10,
          borderRadiusLG: 14,
          fontSize: 14,
          controlHeight: 36,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        },
        components: {
          Layout: { headerBg: 'transparent', siderBg: '#ffffff', bodyBg: '#f5f7fb' },
          Card: { paddingLG: 20 },
          Table: { headerBg: '#f8fafc', rowHoverBg: '#eef3fe' },
          Tabs: { inkBarColor: '#1d4ed8', itemActiveColor: '#1d4ed8', itemSelectedColor: '#1d4ed8' },
          Statistic: { titleFontSize: 13 },
          Button: { primaryShadow: 'none', fontWeight: 600 },
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>,
)
