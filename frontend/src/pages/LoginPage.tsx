import { useState } from 'react'
import { Input, Button, Checkbox, message } from 'antd'
import {
  SafetyCertificateOutlined, UserOutlined, LockOutlined, LoginOutlined,
  CheckCircleFilled, CrownOutlined, FileSearchOutlined, AlertOutlined, RadarChartOutlined,
} from '@ant-design/icons'
import { login, type AuthInfo } from '../api'

const DEMO = [
  { u: 'admin', p: 'admin123', label: '系统管理员', icon: <CrownOutlined /> },
  { u: 'auditor', p: 'audit123', label: '稽核员', icon: <FileSearchOutlined /> },
  { u: 'inspector', p: 'inspect123', label: '飞检员', icon: <AlertOutlined /> },
  { u: 'analyst', p: 'analyst123', label: '分析员', icon: <RadarChartOutlined /> },
]
const FEATURES = [
  '循证判定链 · 每条违规可回溯原文出处',
  '全量自动稽核 · 黄金集召回 100%',
  '骗保 / DRG / 基金风险 全流程闭环',
  'KnowS 实时循证检索 · 规则引擎兜底',
]
const STATS = [
  { v: '6', l: '监管方向' },
  { v: '100%', l: '黄金集召回' },
  { v: '4', l: '智能体协同' },
]

export default function LoginPage({ onSuccess }: { onSuccess: (me: AuthInfo) => void }) {
  // 演示便捷：默认预填管理员账号(全权限)，密码明文显示，打开即可直接点「登录」
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('admin123')
  const [pwVisible, setPwVisible] = useState(true)
  const [remember, setRemember] = useState(true)
  const [loading, setLoading] = useState(false)

  const submit = async () => {
    if (!username || !password) { message.warning('请输入用户名和密码'); return }
    setLoading(true)
    try {
      const info = await login(username, password, remember)
      message.success(`欢迎，${info.username}`)
      onSuccess(info)
    } catch (e: any) {
      const detail = e?.response?.data?.detail
      message.error(detail ? `登录失败：${detail}` : '登录失败：用户名或密码错误')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-shell">
      <aside className="login-brand">
        <div className="login-brand-inner">
          <div className="login-mark"><SafetyCertificateOutlined /></div>
          <div className="login-bname">医审星云</div>
          <div className="login-bsub">医保基金监管智能体</div>
          <div className="login-tagline">循证医学判定链驱动 —— 用药合规稽核 · 骗保筛查 · 基金风险研判</div>
          <ul className="login-feats">
            {FEATURES.map((f) => (
              <li key={f}><CheckCircleFilled />{f}</li>
            ))}
          </ul>
          <div className="login-stats">
            {STATS.map((s) => (
              <div className="login-stat" key={s.l}>
                <div className="v">{s.v}</div>
                <div className="l">{s.l}</div>
              </div>
            ))}
          </div>
        </div>
        <div className="login-brand-foot">EvidenceLens · v1.0</div>
      </aside>

      <main className="login-form-wrap">
        <div className="login-card">
          <div className="login-card-mark"><SafetyCertificateOutlined /></div>
          <h2 className="login-title">欢迎登录</h2>
          <p className="login-subtitle">医审星云 · 医保基金监管平台</p>

          <div className="login-field">
            <label>用户名</label>
            <Input size="large" prefix={<UserOutlined />} value={username} placeholder="请输入用户名"
              onChange={(e) => setUsername(e.target.value)} onPressEnter={submit} autoFocus />
          </div>
          <div className="login-field">
            <label>密码</label>
            <Input.Password size="large" prefix={<LockOutlined />} value={password} placeholder="请输入密码"
              visibilityToggle={{ visible: pwVisible, onVisibleChange: setPwVisible }}
              onChange={(e) => setPassword(e.target.value)} onPressEnter={submit} />
          </div>

          <div className="login-row">
            <Checkbox checked={remember} onChange={(e) => setRemember(e.target.checked)}>记住我（保持登录）</Checkbox>
          </div>

          <Button type="primary" size="large" block loading={loading} onClick={submit}
            icon={<LoginOutlined />} className="login-btn">登 录</Button>

          <div className="login-demo">
            <div className="login-demo-hint"><span>演示账号</span> 点选即填充，再点登录</div>
            <div className="login-demo-chips">
              {DEMO.map((d) => (
                <button
                  key={d.u}
                  type="button"
                  className={username === d.u ? 'active' : ''}
                  onClick={() => { setUsername(d.u); setPassword(d.p) }}
                >
                  <span className="ic">{d.icon}</span>
                  <span className="meta">
                    <span className="dl">{d.label}</span>
                    <span className="du">{d.u}</span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="login-foot">© 2026 医审星云 · 医保基金监管智能体 · 仅供演示</div>
      </main>
    </div>
  )
}
