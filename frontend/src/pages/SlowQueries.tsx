import React, { useEffect, useState, useCallback, useMemo } from 'react';
import {
  Card, Table, Tag, Select, DatePicker, Space, Row, Col,
  Statistic, Tooltip, Button, Input, Checkbox, Dropdown,
  Progress,
} from 'antd';
import { SearchOutlined, ReloadOutlined, WarningOutlined, SettingOutlined } from '@ant-design/icons';
import type { Dayjs } from 'dayjs';
import dayjs from 'dayjs';
import apiService, { SlowQueryRow } from '@/services/api';
import { useInstances } from '@/hooks/useInstances';

const { RangePicker } = DatePicker;

const QUICK_PRESETS: { label: string; value: [Dayjs, Dayjs] }[] = [
  { label: '最近30分钟', value: [dayjs().subtract(30, 'minute'), dayjs()] },
  { label: '最近1小时',  value: [dayjs().subtract(1,  'hour'),   dayjs()] },
  { label: '最近6小时',  value: [dayjs().subtract(6,  'hour'),   dayjs()] },
  { label: '最近1天',    value: [dayjs().subtract(1,  'day'),    dayjs()] },
];

const LS_KEY = 'dbmaster_sq_cols';

// 全量列配置：key, title, default visible
const ALL_COLS: { key: string; title: string; defaultVisible: boolean }[] = [
  { key: 'instance_id',      title: '实例',          defaultVisible: true },
  { key: 'query_time',       title: '平均耗时(s)',    defaultVisible: true },
  { key: 'db_name',          title: '数据库',         defaultVisible: true },
  { key: 'sql_text',         title: 'SQL样本',        defaultVisible: true },
  { key: 'lock_time',        title: '平均锁等待(s)',  defaultVisible: true },
  { key: 'rows_examined',    title: '平均扫描行',     defaultVisible: true },
  { key: 'rows_sent',        title: '平均返回行',     defaultVisible: true },
  { key: 'count_star',       title: '执行次数',       defaultVisible: true },
  { key: 'cpu_ratio',        title: 'CPU消耗占比',    defaultVisible: true },
  { key: 'executed_at',      title: '最近执行时间',   defaultVisible: true },
  { key: 'digest_text',      title: 'SQL指纹',        defaultVisible: false },
  { key: 'query_time_total', title: '总耗时(s)',      defaultVisible: false },
  { key: 'query_time_max',   title: '最大耗时(s)',    defaultVisible: false },
  { key: 'no_index_used',    title: '无索引次数',     defaultVisible: false },
  { key: 'tmp_disk_tables',  title: '磁盘临时表次数', defaultVisible: false },
  { key: 'rows_affected',    title: '总影响行',       defaultVisible: false },
];

function loadVisibleCols(): string[] {
  try {
    const saved = localStorage.getItem(LS_KEY);
    if (saved) return JSON.parse(saved) as string[];
  } catch { /* ignore */ }
  return ALL_COLS.filter((c) => c.defaultVisible).map((c) => c.key);
}

const SlowQueries: React.FC = () => {
  const { instances } = useInstances();
  const [rows, setRows] = useState<SlowQueryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [instanceId, setInstanceId] = useState<string | undefined>();
  const [timeRange, setTimeRange] = useState<[Dayjs, Dayjs] | null>([
    dayjs().subtract(1, 'hour'), dayjs(),
  ]);
  const [sqlFilter, setSqlFilter] = useState('');
  const [dbFilter, setDbFilter] = useState<string | undefined>();
  const [visibleCols, setVisibleCols] = useState<string[]>(loadVisibleCols);

  const handleRangeChange = (v: any) => {
    setTimeRange(v as [Dayjs, Dayjs] | null);
  };

  const fetch = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = { limit: 2000 };
      if (instanceId) params.instance_id = instanceId;
      if (timeRange) {
        params.from = timeRange[0].toISOString();
        params.to   = timeRange[1].toISOString();
      }
      if (dbFilter) params.db_name = dbFilter;
      const data = await apiService.getSlowQueries(params);
      setRows(data);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [instanceId, timeRange, dbFilter]);

  useEffect(() => { fetch(); }, [fetch]);

  const filtered = useMemo(() =>
    sqlFilter
      ? rows.filter((r) => r.sql_text.toLowerCase().includes(sqlFilter.toLowerCase()))
      : rows,
  [rows, sqlFilter]);

  // 统计
  const totalCount = filtered.length;
  const avgTime = totalCount > 0
    ? filtered.reduce((s, r) => s + r.query_time, 0) / totalCount
    : 0;
  const maxTime = totalCount > 0 ? Math.max(...filtered.map((r) => r.query_time)) : 0;

  // CPU 占比分母：当前过滤结果集的总耗时之和
  const totalQueryTimeSum = useMemo(
    () => filtered.reduce((s, r) => s + (r.query_time_total || r.query_time || 0), 0),
    [filtered],
  );

  // 默认按 CPU 消耗占比从大到小排列
  const sortedFiltered = useMemo(
    () => [...filtered].sort((a, b) =>
      (b.query_time_total || b.query_time || 0) - (a.query_time_total || a.query_time || 0)
    ),
    [filtered],
  );

  const instanceName = (id: string) =>
    instances.find((i) => i.id === id)?.name ?? id.slice(0, 8);

  // 保存列可见性到 localStorage
  const handleColChange = (keys: string[]) => {
    setVisibleCols(keys);
    try { localStorage.setItem(LS_KEY, JSON.stringify(keys)); } catch { /* ignore */ }
  };

  // 列设置下拉菜单
  const colSettingMenu = (
    <div
      style={{
        background: '#fff',
        border: '1px solid #e8e8e8',
        borderRadius: 6,
        padding: '8px 12px',
        minWidth: 160,
        boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
      }}
      onClick={(e) => e.stopPropagation()}
    >
      <div style={{ fontSize: 12, color: '#888', marginBottom: 6 }}>列可见性</div>
      <Checkbox.Group
        value={visibleCols}
        onChange={(vals) => handleColChange(vals as string[])}
        style={{ display: 'flex', flexDirection: 'column', gap: 4 }}
      >
        {ALL_COLS.map((c) => (
          <Checkbox key={c.key} value={c.key} style={{ fontSize: 13 }}>
            {c.title}
          </Checkbox>
        ))}
      </Checkbox.Group>
    </div>
  );

  // 构建全量列定义
  const allColDefs: Record<string, any> = {
    instance_id: {
      title: '实例',
      dataIndex: 'instance_id',
      key: 'inst',
      width: 130,
      render: (id: string) => instanceName(id),
    },
    query_time: {
      title: '平均耗时(s)',
      dataIndex: 'query_time',
      key: 'qt',
      width: 120,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) => b.query_time - a.query_time,
      render: (v: number) => (
        <Tag color={v > 2 ? 'red' : v > 0.5 ? 'orange' : 'green'}>
          {v.toFixed(3)} s
        </Tag>
      ),
    },
    db_name: {
      title: '数据库',
      dataIndex: 'db_name',
      key: 'db',
      width: 120,
      ellipsis: true,
      render: (v: string | null) => v
        ? <Tag color="blue" style={{ fontSize: 12 }}>{v}</Tag>
        : <span style={{ color: '#bbb' }}>--</span>,
    },
    sql_text: {
      title: 'SQL样本',
      dataIndex: 'sql_text',
      key: 'sql',
      ellipsis: true,
      render: (sql: string) => (
        <Tooltip title={<pre style={{ maxWidth: 600, whiteSpace: 'pre-wrap', fontSize: 12 }}>{sql}</pre>}>
          <span style={{ fontFamily: 'monospace', fontSize: 12, color: '#333' }}>
            {sql.slice(0, 100)}{sql.length > 100 ? '…' : ''}
          </span>
        </Tooltip>
      ),
    },
    lock_time: {
      title: '平均锁等待(s)',
      dataIndex: 'lock_time',
      key: 'lock',
      width: 120,
      render: (v: number) =>
        v > 0
          ? <span style={{ color: '#fa8c16' }}>{v.toFixed(3)}</span>
          : <span style={{ color: '#999' }}>0</span>,
    },
    rows_examined: {
      title: '平均扫描行',
      dataIndex: 'rows_examined',
      key: 'examined',
      width: 100,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) => b.rows_examined - a.rows_examined,
      render: (v: number) =>
        v > 10000
          ? <span style={{ color: '#ff4d4f' }}>{v.toLocaleString()}</span>
          : v.toLocaleString(),
    },
    rows_sent: {
      title: '平均返回行',
      dataIndex: 'rows_sent',
      key: 'sent',
      width: 90,
      render: (v: number) => v.toLocaleString(),
    },
    count_star: {
      title: '执行次数',
      dataIndex: 'count_star',
      key: 'count',
      width: 90,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) => (b.count_star || 1) - (a.count_star || 1),
      render: (v: number | null) => (v ?? 1).toLocaleString(),
    },
    cpu_ratio: {
      title: (
        <Tooltip title="近似CPU消耗占比 = 该行query_time_total / 当前过滤集总耗时之和（基于SUM_TIMER_WAIT近似）">
          CPU消耗占比
        </Tooltip>
      ),
      key: 'cpu_ratio',
      width: 150,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) => {
        const ra = totalQueryTimeSum > 0 ? (a.query_time_total || a.query_time || 0) / totalQueryTimeSum : 0;
        const rb = totalQueryTimeSum > 0 ? (b.query_time_total || b.query_time || 0) / totalQueryTimeSum : 0;
        return rb - ra;
      },
      render: (_: any, record: SlowQueryRow) => {
        const val = record.query_time_total || record.query_time || 0;
        const ratio = totalQueryTimeSum > 0 ? (val / totalQueryTimeSum) * 100 : 0;
        return (
          <Progress
            percent={Math.min(ratio, 100)}
            size="small"
            strokeColor={ratio > 30 ? '#ff4d4f' : ratio > 10 ? '#fa8c16' : '#52c41a'}
            format={() => `${ratio.toFixed(1)}%`}
          />
        );
      },
    },
    executed_at: {
      title: '最近执行时间',
      dataIndex: 'executed_at',
      key: 'exec_time',
      width: 160,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) =>
        new Date(b.executed_at).getTime() - new Date(a.executed_at).getTime(),
      render: (t: string) => new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'),
    },
    digest_text: {
      title: 'SQL指纹',
      dataIndex: 'digest_text',
      key: 'digest_text',
      ellipsis: true,
      render: (v: string | null) => v
        ? (
          <Tooltip title={<pre style={{ maxWidth: 600, whiteSpace: 'pre-wrap', fontSize: 12 }}>{v}</pre>}>
            <span style={{ fontFamily: 'monospace', fontSize: 11, color: '#555' }}>
              {v.slice(0, 80)}{v.length > 80 ? '…' : ''}
            </span>
          </Tooltip>
        )
        : <span style={{ color: '#bbb' }}>--</span>,
    },
    query_time_total: {
      title: '总耗时(s)',
      dataIndex: 'query_time_total',
      key: 'qt_total',
      width: 100,
      sorter: (a: SlowQueryRow, b: SlowQueryRow) => (b.query_time_total || 0) - (a.query_time_total || 0),
      render: (v: number | null) => v ? v.toFixed(3) : '--',
    },
    query_time_max: {
      title: '最大耗时(s)',
      dataIndex: 'query_time_max',
      key: 'qt_max',
      width: 100,
      render: (v: number | null) => v ? (
        <span style={{ color: v > 5 ? '#ff4d4f' : undefined }}>{v.toFixed(3)}</span>
      ) : '--',
    },
    no_index_used: {
      title: '无索引次数',
      dataIndex: 'no_index_used',
      key: 'no_idx',
      width: 100,
      render: (v: number | null) => v
        ? <span style={{ color: '#ff4d4f' }}>{v}</span>
        : <span style={{ color: '#999' }}>0</span>,
    },
    tmp_disk_tables: {
      title: '磁盘临时表次数',
      dataIndex: 'tmp_disk_tables',
      key: 'tmp_disk',
      width: 130,
      render: (v: number | null) => v
        ? <span style={{ color: '#fa8c16' }}>{v}</span>
        : <span style={{ color: '#999' }}>0</span>,
    },
    rows_affected: {
      title: '总影响行',
      dataIndex: 'rows_affected',
      key: 'affected',
      width: 90,
      render: (v: number | null) => (v ?? 0).toLocaleString(),
    },
  };

  const columns = visibleCols
    .filter((k) => allColDefs[k])
    .map((k) => allColDefs[k]);

  return (
    <div>
      <Row justify="space-between" align="middle" style={{ marginBottom: 16 }}>
        <Col>
          <Space align="center">
            <WarningOutlined style={{ color: '#fa8c16', fontSize: 20 }} />
            <h2 style={{ margin: 0 }}>慢查询分析</h2>
          </Space>
        </Col>
        <Col>
          <Tooltip title="刷新">
            <ReloadOutlined
              spin={loading}
              style={{ fontSize: 16, cursor: 'pointer', color: '#1890ff' }}
              onClick={fetch}
            />
          </Tooltip>
        </Col>
      </Row>

      {/* 统计卡片 */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic
              title="慢查询总数"
              value={totalCount}
              valueStyle={{ color: totalCount > 0 ? '#fa8c16' : '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic title="平均执行耗时" value={avgTime.toFixed(3)} suffix="s" />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card>
            <Statistic
              title="最慢查询"
              value={maxTime.toFixed(3)}
              suffix="s"
              valueStyle={{ color: maxTime > 2 ? '#ff4d4f' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      {/* 过滤栏 */}
      <Card style={{ marginBottom: 16 }}>
        <Row gutter={[16, 8]} align="middle">
          <Col xs={24} sm={8} md={5}>
            <Select
              placeholder="选择实例（全部）"
              style={{ width: '100%' }}
              allowClear
              value={instanceId}
              onChange={setInstanceId}
              options={instances.map((i) => ({ label: i.name, value: i.id }))}
            />
          </Col>
          <Col xs={24} sm={8} md={4}>
            <Input
              placeholder="数据库名过滤"
              value={dbFilter}
              onChange={(e) => setDbFilter(e.target.value || undefined)}
              allowClear
            />
          </Col>
          <Col xs={24} sm={16} md={9}>
            <RangePicker
              showTime
              presets={QUICK_PRESETS}
              placeholder={['开始时间', '结束时间']}
              value={timeRange}
              onChange={handleRangeChange}
              allowClear
              style={{ width: '100%' }}
            />
          </Col>
          <Col xs={24} sm={16} md={4}>
            <Input
              placeholder="SQL 关键词过滤"
              prefix={<SearchOutlined />}
              value={sqlFilter}
              onChange={(e) => setSqlFilter(e.target.value)}
              allowClear
            />
          </Col>
          <Col xs={24} sm={8} md={1}>
            <Dropdown
              trigger={['click']}
              dropdownRender={() => colSettingMenu}
              placement="bottomRight"
            >
              <Tooltip title="列设置">
                <Button icon={<SettingOutlined />} style={{ width: '100%' }} />
              </Tooltip>
            </Dropdown>
          </Col>
          <Col xs={24} sm={8} md={1}>
            <Button type="primary" onClick={fetch} style={{ width: '100%' }}>
              查询
            </Button>
          </Col>
        </Row>
      </Card>

      <Card>
        <Table
          dataSource={sortedFiltered}
          rowKey="id"
          columns={columns}
          loading={loading}
          size="small"
          pagination={{ pageSize: 20, showTotal: (t) => `共 ${t} 条` }}
          scroll={{ x: 900 }}
        />
      </Card>
    </div>
  );
};

export default SlowQueries;
