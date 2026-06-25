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
          colorPrimary: '#1352a3',
          colorInfo: '#1352a3',
          colorBgLayout: '#f0f2f5',
          colorBorder: '#e3e6eb',
          colorBorderSecondary: '#edeff2',
          colorText: '#1d2733',
          colorTextSecondary: '#5a6573',
          colorTextTertiary: '#97a0ad',
          colorSuccess: '#2f7d52',
          colorWarning: '#b9770e',
          colorError: '#c0392b',
          borderRadius: 4,
          borderRadiusLG: 6,
          fontSize: 14,
          controlHeight: 34,
          wireframe: false,
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        },
        components: {
          Layout: { headerBg: 'transparent', siderBg: '#ffffff', bodyBg: '#f0f2f5' },
          Card: { paddingLG: 14 },
          Table: { headerBg: '#f7f8fa', rowHoverBg: '#f7f8fa' },
          Tabs: { inkBarColor: '#1352a3', itemActiveColor: '#1352a3', itemSelectedColor: '#1352a3' },
          Button: { primaryShadow: 'none', fontWeight: 500 },
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>,
)
