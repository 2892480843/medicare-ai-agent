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
          colorPrimary: '#2563eb',
          colorBgLayout: '#f1f5f9',
          colorBorder: '#e2e8f0',
          colorBorderSecondary: '#f1f5f9',
          colorText: '#0f172a',
          colorTextSecondary: '#475569',
          colorTextTertiary: '#94a3b8',
          colorSuccess: '#059669',
          colorWarning: '#d97706',
          colorError: '#dc2626',
          colorInfo: '#0891b2',
          borderRadius: 8,
          borderRadiusLG: 12,
          fontSize: 14,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        },
        components: {
          Layout: {
            headerBg: 'transparent',
            siderBg: '#ffffff',
            bodyBg: '#f1f5f9',
            headerPadding: '0 24px',
          },
          Menu: {
            itemSelectedBg: '#eff6ff',
            itemSelectedColor: '#1e40af',
            itemHoverBg: '#f8fafc',
            iconSize: 16,
          },
          Card: { paddingLG: 20 },
          Table: { headerBg: '#f8fafc' },
          Statistic: { titleFontSize: 13 },
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>,
)
