import { useEffect, useState } from 'react'
import { Button, Form, Input, Modal, Tag, message } from 'antd'
import {
  LoginOutlined, LogoutOutlined, UserOutlined,
} from '@ant-design/icons'
import { getToken, getMe, login, logout, type AuthInfo } from '../api'

export default function AuthBar() {
  const [me, setMe] = useState<AuthInfo | null>(null)
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [form] = Form.useForm()

  async function refresh() {
    if (!getToken()) {
      setMe(null)
      return
    }
    try {
      setMe(await getMe())
    } catch {
      setMe(null)
    }
  }

  useEffect(() => {
    refresh()
    const onUnauth = () => {
      setMe(null)
      setOpen(true)
    }
    window.addEventListener('el-unauthorized', onUnauth)
    return () => window.removeEventListener('el-unauthorized', onUnauth)
  }, [])

  async function doLogin(v: { username: string; password: string }) {
    setLoading(true)
    try {
      const info = await login(v.username, v.password)
      setMe(info)
      setOpen(false)
      form.resetFields()
      message.success(`欢迎，${info.username}（${info.role}）`)
    } catch {
      message.error('登录失败：用户名或密码错误')
    } finally {
      setLoading(false)
    }
  }

  function doLogout() {
    logout()
    setMe(null)
    message.info('已退出登录')
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      {me ? (
        <>
          <Tag icon={<UserOutlined />} color="blue">
            {me.username} · {me.role}
          </Tag>
          <Button size="small" icon={<LogoutOutlined />} onClick={doLogout}>
            退出
          </Button>
        </>
      ) : (
        <Button
          size="small"
          type="primary"
          icon={<LoginOutlined />}
          onClick={() => setOpen(true)}
        >
          登录
        </Button>
      )}
      <Modal
        title="登录"
        open={open}
        onCancel={() => setOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={loading}
        okText="登录"
      >
        <Form form={form} layout="vertical" onFinish={doLogin}>
          <Form.Item
            name="username"
            label="用户名"
            rules={[{ required: true }]}
            initialValue="admin"
          >
            <Input prefix={<UserOutlined />} placeholder="admin" />
          </Form.Item>
          <Form.Item
            name="password"
            label="密码"
            rules={[{ required: true }]}
            initialValue="admin123"
          >
            <Input.Password placeholder="admin123" />
          </Form.Item>
          <div style={{ color: '#888', fontSize: 12 }}>
            演示账号：admin/admin123 · auditor/audit123 · inspector/inspect123 · analyst/analyst123
          </div>
        </Form>
      </Modal>
    </div>
  )
}
