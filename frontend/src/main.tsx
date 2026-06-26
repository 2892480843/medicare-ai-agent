import React from 'react'
import ReactDOM from 'react-dom/client'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './styles.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#6d5ef0',
          colorInfo: '#6d5ef0',
          colorBgLayout: '#f4f5f9',
          colorBorder: '#eceef4',
          colorBorderSecondary: '#f1f2f8',
          colorText: '#1b1e2b',
          colorTextSecondary: '#6b7180',
          colorTextTertiary: '#9aa3b2',
          colorSuccess: '#1fb673',
          colorWarning: '#f3a32a',
          colorError: '#f0476a',
          borderRadius: 12,
          borderRadiusLG: 16,
          fontSize: 14,
          controlHeight: 36,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        },
        components: {
          Layout: { headerBg: 'transparent', siderBg: '#ffffff', bodyBg: '#f4f5f9' },
          Card: { paddingLG: 18 },
          Table: { headerBg: '#f7f8fc', rowHoverBg: '#f1effe' },
          Tabs: { inkBarColor: '#6d5ef0', itemActiveColor: '#6d5ef0', itemSelectedColor: '#6d5ef0' },
          Button: { primaryShadow: 'none', fontWeight: 600 },
        },
      }}
    >
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ConfigProvider>
  </React.StrictMode>,
)
