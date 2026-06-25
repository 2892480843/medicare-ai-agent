import { Card, Space } from 'antd'
import { ApartmentOutlined } from '@ant-design/icons'
import FraudNetworkGraph from '../components/FraudNetworkGraph'
import HeatmapAlerts from '../components/HeatmapAlerts'

export default function InsightPage() {
  return (
    <>
      <Card
        title={<Space><ApartmentOutlined style={{ color: '#dc2626' }} />骗保关系网络图谱</Space>}
        style={{ marginBottom: 16 }}
        extra={<span style={{ color: '#64748b', fontSize: 12 }}>高风险机构 → 医生 → 药品 关系网</span>}
      >
        <FraudNetworkGraph minRisk={30} />
      </Card>
      <HeatmapAlerts />
    </>
  )
}
