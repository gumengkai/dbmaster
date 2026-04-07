import React, { useEffect, useState, useCallback } from 'react';
import { Card, Col, Row, Statistic, Progress, Table, Tag, Space, Tooltip } from 'antd';
import {
  DatabaseOutlined,
  AlertOutlined,
  CheckCircleOutlined,
  WarningOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useInstances } from '@/hooks/useInstances';
import { useIncidents } from '@/hooks/useIncidents';
import dayjs from 'dayjs';
import apiService, { MetricRow } from '@/services/api';
import type { Instance } from '@/types';

// 从最新指标中取某个 metric_type 的值
function pickLatest(metrics: MetricRow[], instanceId: string, metricType: string): number | null {
  const rows = metrics.filter(
    (m) => m.instance_id === instanceId && m.metric_type === metricType
  );
  if (rows.length === 0) return null;
  // 已按 collected_at DESC 排序
  return rows[0].metric_value;
}

const Dashboard: React.FC = () => {
  const navigate = useNavigate();
  const { instances, loading: instancesLoading } = useInstances();
  const { incidents, loading: incidentsLoading } = useIncidents();
  const [metrics, setMetrics] = useState<MetricRow[]>([]);
  const [slowCountMap, setSlowCountMap] = useState<Record<string, number>>({});
  const [metricsLoading, setMetricsLoading] = useState(false);

  const fetchMetrics = useCallback(async () => {
    if (instances.length === 0) return;
    setMetricsLoading(true);
    try {
      const [rows, slowRows] = await Promise.all([
        apiService.getLatestMetrics(),
        apiService.getSlowQueries({
          from: dayjs().subtract(1, 'hour').toISOString(),
          to: dayjs().toISOString(),
          limit: 5000,
        }),
      ]);
      setMetrics(rows);
      // 按实例聚合计数
      const countMap: Record<string, number> = {};
      for (const r of slowRows) {
        countMap[r.instance_id] = (countMap[r.instance_id] ?? 0) + 1;
      }
      setSlowCountMap(countMap);
    } catch {
      // ignore
    } finally {
      setMetricsLoading(false);
    }
  }, [instances.length]);

  useEffect(() => {
    fetchMetrics();
    const timer = setInterval(fetchMetrics, 30000);
    return () => clearInterval(timer);
  }, [fetchMetrics]);

  const activeCount = instances.filter((i) => i.status === 'active').length;
  const errorCount = instances.filter((i) => i.status === 'error').length;
  const activeIncidents = incidents.filter((i) => i.status === 'active').length;

  const instanceColumns: any[] = [
    {
      title: '实例名称',
      dataIndex: 'name',
      key: 'name',
      render: (text: string, record: Instance) => (
        <a onClick={() => navigate(`/instances/${record.id}`)}>
          <Space>
            <DatabaseOutlined style={{ color: '#1890ff' }} />
            {text}
          </Space>
        </a>
      ),
    },
    {
      title: '主机',
      key: 'host',
      render: (_: any, record: Instance) => `${record.host}:${record.port}`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 90,
      render: (status: string) => {
        const map: Record<string, { color: string; text: string }> = {
          active: { color: 'success', text: '正常' },
          error: { color: 'error', text: '异常' },
          inactive: { color: 'default', text: '停用' },
          unknown: { color: 'default', text: '未知' },
        };
        const { color, text } = map[status] ?? { color: 'default', text: status };
        return <Tag color={color}>{text}</Tag>;
      },
    },
    {
      title: '健康分',
      dataIndex: 'healthScore',
      key: 'healthScore',
      width: 120,
      render: (score: number) => (
        <Progress
          percent={score ?? 0}
          status={(score ?? 0) >= 80 ? 'success' : (score ?? 0) >= 60 ? 'normal' : 'exception'}
          format={() => `${score ?? '--'}`}
          size="small"
        />
      ),
    },
    {
      title: 'CPU%',
      key: 'cpu',
      width: 80,
      render: (_: any, record: Instance) => {
        const v = pickLatest(metrics, record.id, 'cpu_usage_percent');
        return v != null ? <span style={{ color: v > 80 ? '#ff4d4f' : undefined }}>{v.toFixed(1)}%</span> : '--';
      },
    },
    {
      title: '内存%',
      key: 'mem',
      width: 80,
      render: (_: any, record: Instance) => {
        const v = pickLatest(metrics, record.id, 'memory_usage_percent');
        return v != null ? <span style={{ color: v > 85 ? '#ff4d4f' : undefined }}>{v.toFixed(1)}%</span> : '--';
      },
    },
    {
      title: '连接数',
      key: 'conn',
      width: 80,
      render: (_: any, record: Instance) => {
        const cur = pickLatest(metrics, record.id, 'threads_connected');
        const max = pickLatest(metrics, record.id, 'max_connections');
        if (cur == null) return '--';
        return max ? (
          <Tooltip title={`最大连接数: ${max}`}>{cur} / {max}</Tooltip>
        ) : cur;
      },
    },
    {
      title: '慢查询(1h)',
      key: 'slow',
      width: 90,
      render: (_: any, record: Instance) => {
        const v = slowCountMap[record.id] ?? 0;
        return <span style={{ color: v > 0 ? '#faad14' : undefined }}>{v}</span>;
      },
    },
  ];

  return (
    <div>
      <Row justify="space-between" align="middle" style={{ marginBottom: 24 }}>
        <Col><h1 style={{ margin: 0 }}>Dashboard</h1></Col>
        <Col>
          <Tooltip title="刷新">
            <ReloadOutlined
              spin={metricsLoading}
              style={{ fontSize: 16, cursor: 'pointer', color: '#1890ff' }}
              onClick={fetchMetrics}
            />
          </Tooltip>
        </Col>
      </Row>

      {/* 统计卡片 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="总实例数"
              value={instances.length}
              prefix={<DatabaseOutlined />}
              valueStyle={{ color: '#1890ff' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="正常实例"
              value={activeCount}
              suffix={`/ ${instances.length}`}
              prefix={<CheckCircleOutlined />}
              valueStyle={{ color: '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="异常实例"
              value={errorCount}
              prefix={<WarningOutlined />}
              valueStyle={{ color: errorCount > 0 ? '#ff4d4f' : '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="活动告警"
              value={activeIncidents}
              prefix={<AlertOutlined />}
              valueStyle={{ color: activeIncidents > 0 ? '#ff4d4f' : '#52c41a' }}
            />
          </Card>
        </Col>
      </Row>

      {/* 实例列表 + 关键指标 */}
      <Card
        title="实例监控"
        style={{ marginTop: 16 }}
        loading={instancesLoading}
        extra={
          <span style={{ fontSize: 12, color: '#999' }}>
            每 30 秒自动刷新
          </span>
        }
      >
        <Table
          columns={instanceColumns}
          dataSource={instances}
          rowKey="id"
          pagination={{ pageSize: 10 }}
          size="small"
          onRow={(record) => ({
            style: { cursor: 'pointer' },
            onClick: () => navigate(`/instances/${record.id}`),
          })}
        />
      </Card>

      {/* 最近告警 */}
      <Card title="最近告警" style={{ marginTop: 16 }} loading={incidentsLoading}>
        <Table
          dataSource={incidents.slice(0, 10)}
          rowKey="id"
          pagination={false}
          size="small"
          columns={[
            {
              title: '级别',
              dataIndex: 'level',
              key: 'level',
              width: 80,
              render: (level: string) => {
                const colorMap: Record<string, string> = {
                  critical: 'red',
                  warning: 'orange',
                  info: 'blue',
                };
                return <Tag color={colorMap[level]}>{level?.toUpperCase()}</Tag>;
              },
            },
            { title: '标题', dataIndex: 'title', key: 'title' },
            { title: '实例', dataIndex: 'instanceName', key: 'instanceName' },
            {
              title: '状态',
              dataIndex: 'status',
              key: 'status',
              width: 100,
              render: (status: string) => {
                const m: Record<string, { color: string; text: string }> = {
                  active: { color: 'red', text: '活动' },
                  acknowledged: { color: 'orange', text: '已确认' },
                  resolved: { color: 'green', text: '已解决' },
                };
                const { color, text } = m[status] ?? { color: 'default', text: status };
                return <Tag color={color}>{text}</Tag>;
              },
            },
            {
              title: '时间',
              dataIndex: 'createdAt',
              key: 'createdAt',
              width: 180,
              render: (t: string) => new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'),
            },
          ]}
        />
      </Card>
    </div>
  );
};

export default Dashboard;
