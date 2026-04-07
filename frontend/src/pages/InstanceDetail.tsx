import React, { useEffect, useState, useCallback, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  Card, Col, Row, Statistic, Tag, Descriptions, Button,
  Table, Spin, Empty, Tooltip, Space, Tabs, Select, Progress,
  Popconfirm, message, DatePicker, Radio, Checkbox, Badge,
} from 'antd';
import {
  ArrowLeftOutlined, ReloadOutlined, DatabaseOutlined,
  WarningOutlined, CheckCircleOutlined,
} from '@ant-design/icons';
import { Line } from '@ant-design/charts';
import dayjs from 'dayjs';
import apiService, { MetricRow, SessionRow, TableSpaceRow, SpaceAnalysis, SlowQueryRow, LockWaitRow, LongTrxRow } from '@/services/api';
import type { Instance } from '@/types';

const { RangePicker } = DatePicker;

// ─── @ant-design/charts 多线折线图（性能趋势 & 空间分析用）────────
interface SeriesData { name: string; data: number[]; color: string }
interface MultiLineProps {
  series: SeriesData[];
  height?: number;
  timestamps?: string[];
  unit?: string;
}

const MultiLineChart: React.FC<MultiLineProps> = ({
  series, height = 200, timestamps = [], unit = '',
}) => {
  const hasData = series.some((s) => s.data.length > 0);
  if (!hasData) {
    return <Empty description="暂无数据" image={Empty.PRESENTED_IMAGE_SIMPLE} style={{ padding: '16px 0' }} />;
  }

  // 将多系列扁平化为 [{time, rawTime, value, series}]
  const chartData = series.flatMap((s) =>
    s.data.map((v, i) => ({
      time: timestamps[i] ? dayjs(timestamps[i]).format('HH:mm:ss') : String(i),
      rawTime: timestamps[i] ?? '',
      value: parseFloat(v.toFixed(4)),
      series: s.name,
    }))
  );

  const config = {
    data: chartData,
    xField: 'time',
    yField: 'value',
    colorField: 'series',
    height,
    smooth: true,
    animation: false,
    color: series.map((s) => s.color),
    axis: {
      x: {
        label: { style: { fontSize: 10 } },
        tickCount: 6,
      },
      y: {
        label: {
          formatter: (v: string) => (unit ? `${v}${unit}` : v),
          style: { fontSize: 10 },
        },
      },
    },
    tooltip: {
      // 用函数形式的 items：G2 v5 会对每个数据点调用，返回 {name, value}
      // render 回调里的 item.value 就能拿到正确的数值，item.data 是原始 datum
      items: [
        (datum: Record<string, unknown>) => ({
          name: String(datum['series'] ?? ''),
          value: datum['value'],
        }),
      ],
      render: (_: unknown, { title, items }: {
        title: string;
        items: Array<{ name: string; value: unknown; color: string; data: Record<string, unknown> }>;
      }) => {
        if (!items || items.length === 0) return '';
        const rawTime = items[0]?.data?.['rawTime'] as string | undefined;
        const displayTitle = rawTime
          ? dayjs(rawTime).format('YYYY-MM-DD HH:mm:ss')
          : title;
        const rows = items
          .map((item) => {
            const raw = item.value ?? item.data?.['value'];
            const num = typeof raw === 'number'
              ? parseFloat(raw.toFixed(4)).toString()
              : String(raw ?? '');
            const val = unit ? `${num} ${unit}` : num;
            const color = item.color || '#1890ff';
            return `<div style="display:flex;justify-content:space-between;align-items:center;gap:16px;padding:2px 0">
              <span style="display:flex;align-items:center;gap:5px">
                <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${color};flex-shrink:0"></span>
                <span>${item.name}</span>
              </span>
              <span style="font-weight:600">${val}</span>
            </div>`;
          })
          .join('');
        return `<div style="padding:6px 10px;min-width:160px;font-size:12px">
          <div style="color:#666;margin-bottom:5px">${displayTitle}</div>
          ${rows}
        </div>`;
      },
    },
    legend: { position: 'bottom' as const },
  };

  return <Line {...config} />;
};

// ─── 概览页用：简单 SVG Sparkline（不交互，仅展示趋势形状）────────
interface SparklineProps { data: number[]; color?: string; width?: number; height?: number }
const Sparkline: React.FC<SparklineProps> = ({ data, color = '#1890ff', width = 200, height = 40 }) => {
  if (data.length < 2) return <span style={{ color: '#999' }}>数据不足</span>;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;
  const pts = data.map((v, i) => {
    const x = (i / (data.length - 1)) * width;
    const y = height - ((v - min) / range) * (height - 4) - 2;
    return `${x},${y}`;
  }).join(' ');
  return (
    <svg width={width} height={height} style={{ display: 'block' }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth={1.5} />
    </svg>
  );
};

// ─── 指标分组定义 ─────────────────────────────────────────────────
// warn: 警告阈值（黄色）  danger: 危险阈值（红色）
// inverse: true 表示值越低越危险（如命中率）
// warn/danger 为 null 时只显示绿色（无告警逻辑）
interface MetricDef {
  key: string; label: string; unit: string;
  warn: number | null; danger: number | null;
  inverse?: boolean;  // true: 低于 warn/danger 触发（命中率等反向指标）
  sparkColor: string; // sparkline 固定颜色，不随告警变化
}

const METRIC_GROUPS: Array<{ title: string; metrics: MetricDef[] }> = [
  {
    title: '主机资源',
    metrics: [
      { key: 'cpu_usage_percent',    label: 'CPU 使用率',  unit: '%', warn: 70,   danger: 90,   sparkColor: '#1890ff' },
      { key: 'memory_usage_percent', label: '内存使用率',  unit: '%', warn: 75,   danger: 90,   sparkColor: '#722ed1' },
      { key: 'disk_usage_percent',   label: '磁盘使用率',  unit: '%', warn: 75,   danger: 90,   sparkColor: '#d48806' },
      { key: 'load_avg_1m',          label: 'Load (1m)',   unit: '',  warn: null,  danger: null, sparkColor: '#13c2c2' },
    ],
  },
  {
    title: 'MySQL 连接',
    metrics: [
      { key: 'threads_connected',        label: '当前连接数',  unit: '', warn: null, danger: null, sparkColor: '#1890ff' },
      { key: 'threads_running',          label: '活跃线程',    unit: '', warn: null, danger: null, sparkColor: '#722ed1' },
      { key: 'connection_usage_percent', label: '连接使用率',  unit: '%', warn: 70, danger: 90,   sparkColor: '#13c2c2' },
    ],
  },
  {
    title: 'MySQL 性能',
    metrics: [
      { key: 'innodb_buffer_pool_hit_rate', label: 'Buffer Pool 命中率', unit: '%', warn: 95, danger: 90, inverse: true, sparkColor: '#52c41a' },
      { key: 'innodb_row_lock_waits',       label: '行锁等待数',         unit: '',  warn: 1,  danger: 10,               sparkColor: '#faad14' },
      { key: 'com_select',                  label: 'SELECT 累计',        unit: '',  warn: null, danger: null,            sparkColor: '#2f54eb' },
    ],
  },
];

// 根据指标值和阈值计算状态色：绿/黄/红
function metricColor(v: number | null, def: MetricDef): string {
  const GREEN = '#52c41a', YELLOW = '#faad14', RED = '#ff4d4f', DEFAULT = '#1890ff';
  if (v == null) return DEFAULT;
  if (def.warn == null && def.danger == null) return GREEN;
  if (def.inverse) {
    // 值越低越危险
    if (def.danger != null && v < def.danger) return RED;
    if (def.warn  != null && v < def.warn)   return YELLOW;
    return GREEN;
  } else {
    // 值越高越危险
    if (def.danger != null && v >= def.danger) return RED;
    if (def.warn   != null && v >= def.warn)   return YELLOW;
    return GREEN;
  }
}

// 卡片边框色与状态图标
function metricStatus(v: number | null, def: MetricDef): 'ok' | 'warn' | 'danger' {
  const c = metricColor(v, def);
  if (c === '#ff4d4f') return 'danger';
  if (c === '#faad14') return 'warn';
  return 'ok';
}

// ════════════════════════════════════════════════════════════════
// Tab 1: 概览（保留 SVG Sparkline，慢查询明细改为最近 1 小时）
// ════════════════════════════════════════════════════════════════
interface OverviewTabProps { instanceId: string; metrics: MetricRow[] }
const OverviewTab: React.FC<OverviewTabProps> = ({ instanceId, metrics }) => {
  const [slowRows, setSlowRows] = useState<SlowQueryRow[]>([]);
  const [slowLoading, setSlowLoading] = useState(false);

  const loadSlowQueries = useCallback(async () => {
    setSlowLoading(true);
    try {
      const data = await apiService.getSlowQueries({
        instance_id: instanceId,
        from: dayjs().subtract(1, 'hour').toISOString(),
        to: dayjs().toISOString(),
        limit: 50,
      });
      setSlowRows(data);
    } catch {
      // ignore
    } finally {
      setSlowLoading(false);
    }
  }, [instanceId]);

  useEffect(() => { loadSlowQueries(); }, [loadSlowQueries]);

  const getLatest = (t: string) => {
    const rows = metrics.filter((m) => m.metric_type === t);
    return rows.length ? rows[rows.length - 1].metric_value : null;
  };
  const getSeries = (t: string) => metrics.filter((m) => m.metric_type === t).map((m) => m.metric_value);

  return (
    <>
      {METRIC_GROUPS.map((group) => (
        <Card key={group.title} title={group.title} style={{ marginBottom: 16 }}>
          <Row gutter={[16, 16]}>
            {group.metrics.map((def) => {
              const { key, label, unit, sparkColor } = def;
              const v = getLatest(key);
              const series = getSeries(key);
              const status = metricStatus(v, def);
              const valColor = metricColor(v, def);
              const borderColor = status === 'danger' ? '#ff4d4f' : status === 'warn' ? '#faad14' : undefined;
              return (
                <Col key={key} xs={24} sm={12} md={6}>
                  <Card size="small" bordered style={{ borderColor }}>
                    <Statistic
                      title={
                        <Space size={4}>
                          {status === 'danger' && <WarningOutlined style={{ color: '#ff4d4f' }} />}
                          {status === 'warn'   && <WarningOutlined style={{ color: '#faad14' }} />}
                          {status === 'ok' && v != null && <CheckCircleOutlined style={{ color: '#52c41a' }} />}
                          {label}
                        </Space>
                      }
                      value={v != null ? parseFloat(v.toFixed(2)) : '--'}
                      suffix={unit}
                      valueStyle={{ color: valColor, fontSize: 22 }}
                    />
                    <div style={{ marginTop: 8 }}>
                      <Sparkline data={series.slice(-60)} color={sparkColor} width={160} height={32} />
                    </div>
                  </Card>
                </Col>
              );
            })}
          </Row>
        </Card>
      ))}

      <Card style={{ marginBottom: 16 }}>
        <Row gutter={[16, 16]}>
          <Col xs={24} sm={8}>
            <Card size="small" bordered style={{ borderColor: slowRows.length > 0 ? '#faad14' : undefined }}>
              <Statistic
                title={
                  <Space size={4}>
                    {slowRows.length > 0
                      ? <WarningOutlined style={{ color: '#faad14' }} />
                      : <CheckCircleOutlined style={{ color: '#52c41a' }} />}
                    慢查询数（近 1 小时）
                  </Space>
                }
                value={slowRows.length}
                valueStyle={{ color: slowRows.length > 0 ? '#fa8c16' : '#52c41a', fontSize: 22 }}
              />
            </Card>
          </Col>
        </Row>
      </Card>

      <Card
        title={`慢查询明细（最近 1 小时，共 ${slowRows.length} 条）`}
        extra={
          <Space>
            {slowRows.length > 0 && <Tag color="orange">{slowRows.length} 条</Tag>}
            <Button size="small" icon={<ReloadOutlined />} onClick={loadSlowQueries} loading={slowLoading}>刷新</Button>
          </Space>
        }
      >
        <Spin spinning={slowLoading}>
          {slowRows.length === 0 ? (
            <Empty description="最近 1 小时无慢查询记录" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Table
              dataSource={slowRows}
              rowKey="id"
              size="small"
              pagination={{ pageSize: 10 }}
              columns={[
                {
                  title: '执行时间(s)', dataIndex: 'query_time', key: 'qt', width: 110,
                  sorter: (a: SlowQueryRow, b: SlowQueryRow) => b.query_time - a.query_time,
                  defaultSortOrder: 'ascend',
                  render: (v: number) => (
                    <span style={{ color: v > 1 ? '#ff4d4f' : v > 0.5 ? '#faad14' : undefined }}>
                      {v.toFixed(3)}
                    </span>
                  ),
                },
                {
                  title: 'SQL', dataIndex: 'sql_text', key: 'sql', ellipsis: true,
                  render: (sql: string) => (
                    <Tooltip title={sql}>
                      <span style={{ fontFamily: 'monospace', fontSize: 12 }}>
                        {sql?.slice(0, 120) ?? '--'}
                      </span>
                    </Tooltip>
                  ),
                },
                {
                  title: '扫描行', dataIndex: 'rows_examined', key: 'examined', width: 90,
                  render: (v: number) => v?.toLocaleString() ?? '--',
                },
                {
                  title: '执行时间点', dataIndex: 'executed_at', key: 'ts', width: 160,
                  render: (t: string) => new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'),
                },
              ]}
            />
          )}
        </Spin>
      </Card>
    </>
  );
};

// ════════════════════════════════════════════════════════════════
// Tab 2: 性能趋势（使用 @ant-design/charts Line）
// ════════════════════════════════════════════════════════════════

interface PerformanceTabProps { instanceId: string }
const PerformanceTab: React.FC<PerformanceTabProps> = ({ instanceId }) => {
  const [perfMetrics, setPerfMetrics] = useState<MetricRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [subTab, setSubTab] = useState('mysql');

  // 当前已生效的时间范围（dayjs 对象，仅用于 picker 展示值）
  const [pickerRange, setPickerRange] = useState<[dayjs.Dayjs, dayjs.Dayjs]>([
    dayjs().subtract(10, 'minute'),
    dayjs(),
  ]);

  // 实时模式：每 10s 刷新最近 10min
  const [liveMode, setLiveMode] = useState(false);
  const liveTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // load 直接接收时间参数，按时间范围拉取全量，不传 limit（后端时间范围查询不截断）
  const load = useCallback(async (from: string, to: string) => {
    setLoading(true);
    try {
      const rows = await apiService.getMetrics({
        instance_id: instanceId,
        from,
        to,
      });
      setPerfMetrics([...rows].reverse());
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [instanceId]);

  // 初始加载
  useEffect(() => {
    load(
      dayjs().subtract(10, 'minute').toISOString(),
      dayjs().toISOString(),
    );
  // instanceId 变化时重新加载；load 本身只依赖 instanceId，所以安全
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [instanceId]);

  // 实时模式定时器
  useEffect(() => {
    if (liveTimerRef.current) clearInterval(liveTimerRef.current);
    if (liveMode) {
      liveTimerRef.current = setInterval(() => {
        const now = dayjs();
        const newFrom = now.subtract(10, 'minute');
        setPickerRange([newFrom, now]);
        load(newFrom.toISOString(), now.toISOString());
      }, 10000);
    }
    return () => { if (liveTimerRef.current) clearInterval(liveTimerRef.current); };
  }, [liveMode, load]);

  // RangePicker 内置快捷选项（value 用函数，确保点击时计算最新的 now）
  const pickerPresets: { label: string; value: () => [dayjs.Dayjs, dayjs.Dayjs] }[] = [
    { label: '最近 10 分钟', value: () => [dayjs().subtract(10, 'minute'), dayjs()] },
    { label: '最近 30 分钟', value: () => [dayjs().subtract(30, 'minute'), dayjs()] },
    { label: '最近 1 小时',  value: () => [dayjs().subtract(1, 'hour'),    dayjs()] },
    { label: '最近 6 小时',  value: () => [dayjs().subtract(6, 'hour'),    dayjs()] },
    { label: '最近 24 小时', value: () => [dayjs().subtract(24, 'hour'),   dayjs()] },
  ];

  // 用户在 picker 面板点"确定"时触发（showTime 模式下点 OK 才确认）
  const handlePickerOk = (vals: [dayjs.Dayjs, dayjs.Dayjs]) => {
    if (!vals?.[0] || !vals?.[1]) return;
    setPickerRange([vals[0], vals[1]]);
    setLiveMode(false); // 自定义范围时关闭实时模式
    load(vals[0].toISOString(), vals[1].toISOString());
  };

  // 切换实时模式
  const handleLiveChange = (checked: boolean) => {
    setLiveMode(checked);
    if (checked) {
      const now = dayjs();
      const newFrom = now.subtract(10, 'minute');
      setPickerRange([newFrom, now]);
      load(newFrom.toISOString(), now.toISOString());
    }
  };

  const getSeries = (type: string) =>
    perfMetrics.filter((m) => m.metric_type === type).map((m) => m.metric_value);
  const getTs = (type: string) =>
    perfMetrics.filter((m) => m.metric_type === type).map((m) => m.collected_at);

  const mysqlCards: { title: string; series: SeriesData[]; ts: string[]; unit?: string }[] = [
    {
      title: '吞吐量 (次/s)',
      series: [
        { name: 'QPS', data: getSeries('qps'), color: '#1890ff' },
        { name: 'TPS', data: getSeries('tps'), color: '#52c41a' },
      ],
      ts: getTs('qps'),
    },
    {
      title: '各类 SQL 速率 (次/s)',
      series: [
        { name: 'SELECT', data: getSeries('select_rate'), color: '#1890ff' },
        { name: 'INSERT', data: getSeries('insert_rate'), color: '#52c41a' },
        { name: 'UPDATE', data: getSeries('update_rate'), color: '#faad14' },
        { name: 'DELETE', data: getSeries('delete_rate'), color: '#ff4d4f' },
      ],
      ts: getTs('select_rate'),
    },
    {
      title: 'SQL 平均耗时',
      unit: 'ms',
      series: [
        { name: 'SELECT avg', data: getSeries('select_avg_ms'), color: '#1890ff' },
        { name: 'INSERT avg', data: getSeries('insert_avg_ms'), color: '#52c41a' },
        { name: 'UPDATE avg', data: getSeries('update_avg_ms'), color: '#faad14' },
        { name: 'DELETE avg', data: getSeries('delete_avg_ms'), color: '#ff4d4f' },
      ],
      ts: getTs('select_avg_ms'),
    },
    {
      title: '连接数',
      series: [
        { name: '当前连接', data: getSeries('threads_connected'), color: '#1890ff' },
        { name: '活跃线程', data: getSeries('threads_running'), color: '#722ed1' },
      ],
      ts: getTs('threads_connected'),
    },
    {
      title: '行锁等待数',
      series: [{ name: '行锁等待', data: getSeries('innodb_row_lock_waits'), color: '#ff4d4f' }],
      ts: getTs('innodb_row_lock_waits'),
    },
    {
      title: 'Buffer Pool 命中率',
      unit: '%',
      series: [{ name: '命中率', data: getSeries('innodb_buffer_pool_hit_rate'), color: '#52c41a' }],
      ts: getTs('innodb_buffer_pool_hit_rate'),
    },
  ];

  const hostCards: { title: string; series: SeriesData[]; ts: string[]; unit?: string }[] = [
    {
      title: 'CPU 使用率',
      unit: '%',
      series: [{ name: 'CPU', data: getSeries('cpu_usage_percent'), color: '#ff7875' }],
      ts: getTs('cpu_usage_percent'),
    },
    {
      title: '内存使用率',
      unit: '%',
      series: [{ name: '内存', data: getSeries('memory_usage_percent'), color: '#ffa940' }],
      ts: getTs('memory_usage_percent'),
    },
    {
      title: '磁盘使用率',
      unit: '%',
      series: [{ name: '磁盘', data: getSeries('disk_usage_percent'), color: '#d48806' }],
      ts: getTs('disk_usage_percent'),
    },
    {
      title: 'Load 1m',
      series: [{ name: 'Load', data: getSeries('load_avg_1m'), color: '#13c2c2' }],
      ts: getTs('load_avg_1m'),
    },
    {
      title: '网络 IO',
      unit: 'KB/s',
      series: [
        { name: '发送', data: getSeries('net_bytes_sent').map((v) => parseFloat((v / 1024).toFixed(2))), color: '#1890ff' },
        { name: '接收', data: getSeries('net_bytes_recv').map((v) => parseFloat((v / 1024).toFixed(2))), color: '#52c41a' },
      ],
      ts: getTs('net_bytes_sent'),
    },
  ];

  const cards = subTab === 'mysql' ? mysqlCards : hostCards;

  return (
    <Spin spinning={loading}>
      {/* 工具栏 */}
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <RangePicker
          showTime
          size="small"
          value={pickerRange}
          presets={pickerPresets}
          onOk={(vals) => handlePickerOk(vals as [dayjs.Dayjs, dayjs.Dayjs])}
          onChange={(vals) => {
            if (!vals?.[0] || !vals?.[1]) return;
            const v0 = vals[0] as dayjs.Dayjs;
            const v1 = vals[1] as dayjs.Dayjs;
            setPickerRange([v0, v1]);
            // 快捷选项点击时 onChange 携带完整范围且 picker 直接关闭（不经过 onOk）
            // 手动选择时 onChange 也会触发，onOk 再触发一次（重复加载可接受）
            setLiveMode(false);
            load(v0.toISOString(), v1.toISOString());
          }}
          allowClear={false}
          style={{ width: 380 }}
        />
        <Space size={8}>
          {liveMode && (
            <Badge status="processing" text={<span style={{ fontSize: 12, color: '#52c41a' }}>实时</span>} />
          )}
          <Checkbox
            checked={liveMode}
            onChange={(e) => handleLiveChange(e.target.checked)}
          >
            <span style={{ fontSize: 13 }}>实时（每 10s 刷新最近 10min）</span>
          </Checkbox>
        </Space>
      </div>
      <Tabs
        size="small"
        activeKey={subTab}
        onChange={setSubTab}
        items={[
          { key: 'mysql', label: 'MySQL 指标' },
          { key: 'host', label: '主机指标' },
        ]}
      />
      <Row gutter={[16, 16]} style={{ marginTop: 8 }}>
        {cards.map((c) => (
          <Col key={c.title} xs={24} lg={12}>
            <Card size="small" title={c.title}>
              <MultiLineChart
                series={c.series}
                timestamps={c.ts}
                height={200}
                unit={c.unit}
              />
            </Card>
          </Col>
        ))}
      </Row>
    </Spin>
  );
};

// ════════════════════════════════════════════════════════════════
// Tab 3: 实时会话
// ════════════════════════════════════════════════════════════════
interface SessionsTabProps { instanceId: string }
const SessionsTab: React.FC<SessionsTabProps> = ({ instanceId }) => {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [summary, setSummary] = useState({ total: 0, sleep: 0, active: 0, max_time: 0 });
  const [locks, setLocks] = useState<LockWaitRow[]>([]);
  const [longTrx, setLongTrx] = useState<LongTrxRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [locksLoading, setLocksLoading] = useState(false);
  const [longTrxLoading, setLongTrxLoading] = useState(false);
  const [filter, setFilter] = useState<'all' | 'sleep' | 'active'>('all');
  const [autoRefresh, setAutoRefresh] = useState<number>(0);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadSessions = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiService.getSessions(instanceId);
      setSessions(data.sessions || []);
      setSummary(data.summary || { total: 0, sleep: 0, active: 0, max_time: 0 });
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [instanceId]);

  const loadLocks = useCallback(async () => {
    setLocksLoading(true);
    try {
      const data = await apiService.getLocks(instanceId);
      setLocks(data.locks || []);
    } catch {
      setLocks([]);
    } finally {
      setLocksLoading(false);
    }
  }, [instanceId]);

  const loadLongTrx = useCallback(async () => {
    setLongTrxLoading(true);
    try {
      const data = await apiService.getLongTransactions(instanceId);
      setLongTrx(data.transactions || []);
    } catch {
      setLongTrx([]);
    } finally {
      setLongTrxLoading(false);
    }
  }, [instanceId]);

  const load = useCallback(() => {
    loadSessions();
    loadLocks();
    loadLongTrx();
  }, [loadSessions, loadLocks, loadLongTrx]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    if (autoRefresh > 0) {
      timerRef.current = setInterval(load, autoRefresh * 1000);
    }
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [autoRefresh, load]);

  const handleKill = async (sessionId: number, label?: string) => {
    try {
      const result = await apiService.killSession(instanceId, sessionId);
      if (result.ok) {
        message.success(`已 Kill 会话 ${label ?? sessionId}`);
        load();
      } else {
        message.error(`Kill 失败: ${result.error ?? '未知错误'}`);
      }
    } catch {
      message.error('Kill 请求失败');
    }
  };

  const filtered = sessions.filter((s) => {
    if (filter === 'sleep') return s.command === 'Sleep';
    if (filter === 'active') return s.command !== 'Sleep';
    return true;
  });

  const commandTag = (cmd: string) => {
    const color = cmd === 'Sleep' ? 'default' : cmd === 'Query' ? 'blue' : 'orange';
    return <Tag color={color}>{cmd}</Tag>;
  };

  const sqlCell = (sql: string | null) => {
    if (!sql) return <span style={{ color: '#999' }}>--</span>;
    return (
      <Tooltip title={<pre style={{ maxWidth: 500, whiteSpace: 'pre-wrap', margin: 0 }}>{sql}</pre>}>
        <span style={{ fontFamily: 'monospace', fontSize: 12 }}>
          {sql.slice(0, 80)}{sql.length > 80 ? '…' : ''}
        </span>
      </Tooltip>
    );
  };

  const killBtn = (pid: number, label?: string) => (
    <Popconfirm
      title={`确认 Kill 会话 ${label ?? pid}？`}
      onConfirm={() => handleKill(pid, label)}
      okText="确认" cancelText="取消"
    >
      <Button size="small" danger>Kill</Button>
    </Popconfirm>
  );

  const sessionColumns = [
    { title: '会话 ID', dataIndex: 'id', key: 'id', width: 90 },
    { title: '用户', dataIndex: 'user', key: 'user', width: 100 },
    { title: '来源主机', dataIndex: 'host', key: 'host', width: 140 },
    { title: '数据库', dataIndex: 'db', key: 'db', width: 120 },
    { title: '命令', dataIndex: 'command', key: 'command', width: 90, render: commandTag },
    {
      title: '运行时长(s)', dataIndex: 'time', key: 'time', width: 110,
      sorter: (a: SessionRow, b: SessionRow) => b.time - a.time,
      render: (t: number) => (
        <span style={{ color: t > 60 ? '#ff4d4f' : undefined }}>{t}</span>
      ),
    },
    { title: '状态', dataIndex: 'state', key: 'state', width: 120 },
    { title: '当前 SQL', dataIndex: 'sql_text', key: 'sql', render: sqlCell },
    {
      title: '操作', key: 'action', width: 80, fixed: 'right' as const,
      render: (_: unknown, row: SessionRow) => killBtn(row.id),
    },
  ];

  const lockColumns = [
    {
      title: '等待方', key: 'waiting', width: 160,
      render: (_: unknown, row: LockWaitRow) => (
        <Space direction="vertical" size={0}>
          <span>PID: <b>{row.waiting_pid}</b> ({row.waiting_user})</span>
          <span style={{ color: '#999', fontSize: 11 }}>TrxID: {row.waiting_trx_id}</span>
        </Space>
      ),
    },
    {
      title: '阻塞方', key: 'blocking', width: 160,
      render: (_: unknown, row: LockWaitRow) => (
        <Space direction="vertical" size={0}>
          <span>PID: <b>{row.blocking_pid}</b> ({row.blocking_user})</span>
          <span style={{ color: '#999', fontSize: 11 }}>TrxID: {row.blocking_trx_id}</span>
        </Space>
      ),
    },
    {
      title: '等待时长(s)', dataIndex: 'wait_seconds', key: 'wait_seconds', width: 110,
      sorter: (a: LockWaitRow, b: LockWaitRow) => b.wait_seconds - a.wait_seconds,
      render: (t: number) => <span style={{ color: t > 10 ? '#ff4d4f' : '#faad14' }}>{t}</span>,
    },
    { title: '等待方 SQL', dataIndex: 'waiting_sql', key: 'waiting_sql', render: sqlCell },
    { title: '阻塞方 SQL', dataIndex: 'blocking_sql', key: 'blocking_sql', render: sqlCell },
    {
      title: 'Kill 阻塞方', key: 'action', width: 110, fixed: 'right' as const,
      render: (_: unknown, row: LockWaitRow) => killBtn(row.blocking_pid, `阻塞方 ${row.blocking_pid}`),
    },
  ];

  const longTrxColumns = [
    { title: '线程 ID', dataIndex: 'thread_id', key: 'thread_id', width: 90 },
    { title: '用户', dataIndex: 'user', key: 'user', width: 100 },
    { title: '数据库', dataIndex: 'db', key: 'db', width: 120 },
    { title: '事务开始时间', dataIndex: 'trx_started', key: 'trx_started', width: 160 },
    {
      title: '运行时长(s)', dataIndex: 'running_seconds', key: 'running_seconds', width: 110,
      sorter: (a: LongTrxRow, b: LongTrxRow) => b.running_seconds - a.running_seconds,
      render: (t: number) => <span style={{ color: t > 60 ? '#ff4d4f' : '#faad14' }}>{t}</span>,
    },
    { title: '状态', dataIndex: 'trx_state', key: 'trx_state', width: 100 },
    {
      title: '锁行数', dataIndex: 'trx_rows_locked', key: 'trx_rows_locked', width: 80,
      render: (v: number) => <span style={{ color: v > 100 ? '#ff4d4f' : undefined }}>{v}</span>,
    },
    { title: '最后 SQL', dataIndex: 'last_sql', key: 'last_sql', render: sqlCell },
    {
      title: '操作', key: 'action', width: 80, fixed: 'right' as const,
      render: (_: unknown, row: LongTrxRow) => killBtn(row.thread_id, `长事务 ${row.thread_id}`),
    },
  ];

  return (
    <div>
      {/* ── 顶部统计 + 控制栏 ── */}
      <Spin spinning={loading}>
        <Row gutter={16} style={{ marginBottom: 16 }}>
          {[
            { title: '总会话', value: summary.total, color: '#1890ff' },
            { title: '活跃会话', value: summary.active, color: '#52c41a' },
            { title: 'Sleep', value: summary.sleep, color: '#999' },
            { title: '最长时长(s)', value: summary.max_time, color: summary.max_time > 60 ? '#ff4d4f' : undefined as string | undefined },
            { title: '锁等待', value: locks.length, color: locks.length > 0 ? '#ff4d4f' : '#52c41a' },
            { title: '长事务', value: longTrx.length, color: longTrx.length > 0 ? '#faad14' : '#52c41a' },
          ].map((item) => (
            <Col key={item.title} xs={12} sm={8} md={4}>
              <Card size="small">
                <Statistic title={item.title} value={item.value} valueStyle={{ color: item.color }} />
              </Card>
            </Col>
          ))}
        </Row>
        <div style={{ marginBottom: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <Radio.Group value={filter} onChange={(e) => setFilter(e.target.value)} size="small">
            <Radio.Button value="all">全部</Radio.Button>
            <Radio.Button value="active">仅活跃</Radio.Button>
            <Radio.Button value="sleep">仅 Sleep</Radio.Button>
          </Radio.Group>
          <Select
            size="small"
            value={autoRefresh}
            onChange={setAutoRefresh}
            style={{ width: 120 }}
            options={[
              { value: 0, label: '自动刷新: 关' },
              { value: 10, label: '每 10 秒' },
              { value: 30, label: '每 30 秒' },
            ]}
          />
          <Button size="small" icon={<ReloadOutlined />} onClick={load}>立即刷新</Button>
        </div>
        {/* ── 会话列表 ── */}
        <Table
          dataSource={filtered}
          rowKey="id"
          size="small"
          scroll={{ x: 900 }}
          pagination={{ pageSize: 20 }}
          columns={sessionColumns}
        />
      </Spin>

      {/* ── 锁等待 ── */}
      <Card
        title={
          <Space>
            <span>锁等待</span>
            {locks.length > 0 && <Badge count={locks.length} color="red" />}
          </Space>
        }
        size="small"
        style={{ marginTop: 16 }}
        extra={<Button size="small" icon={<ReloadOutlined />} onClick={loadLocks}>刷新</Button>}
      >
        <Spin spinning={locksLoading}>
          {locks.length === 0 ? (
            <Empty description="当前无锁等待" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Table
              dataSource={locks}
              rowKey={(r) => `${r.waiting_trx_id}-${r.blocking_trx_id}`}
              size="small"
              scroll={{ x: 900 }}
              pagination={false}
              columns={lockColumns}
            />
          )}
        </Spin>
      </Card>

      {/* ── 长事务 ── */}
      <Card
        title={
          <Space>
            <span>长事务（&gt;10s）</span>
            {longTrx.length > 0 && <Badge count={longTrx.length} color="orange" />}
          </Space>
        }
        size="small"
        style={{ marginTop: 16 }}
        extra={<Button size="small" icon={<ReloadOutlined />} onClick={loadLongTrx}>刷新</Button>}
      >
        <Spin spinning={longTrxLoading}>
          {longTrx.length === 0 ? (
            <Empty description="当前无长事务" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Table
              dataSource={longTrx}
              rowKey="trx_id"
              size="small"
              scroll={{ x: 900 }}
              pagination={false}
              columns={longTrxColumns}
            />
          )}
        </Spin>
      </Card>
    </div>
  );
};

// ════════════════════════════════════════════════════════════════
// Tab 4: 空间分析（磁盘趋势使用 @ant-design/charts Line）
// ════════════════════════════════════════════════════════════════
interface SpaceTabProps { instanceId: string }
const SpaceTab: React.FC<SpaceTabProps> = ({ instanceId }) => {
  const [spaceData, setSpaceData] = useState<SpaceAnalysis | null>(null);
  const [spaceLoading, setSpaceLoading] = useState(false);
  const [diskMetrics, setDiskMetrics] = useState<MetricRow[]>([]);
  const [diskFreeMetrics, setDiskFreeMetrics] = useState<MetricRow[]>([]);
  const [diskLoading, setDiskLoading] = useState(false);

  const [pickerRange, setPickerRange] = useState<[dayjs.Dayjs, dayjs.Dayjs]>([
    dayjs().subtract(1, 'hour'),
    dayjs(),
  ]);

  const loadSpace = useCallback(async () => {
    setSpaceLoading(true);
    try {
      const data = await apiService.getSpaceAnalysis(instanceId);
      setSpaceData(data);
    } catch {
      // ignore
    } finally {
      setSpaceLoading(false);
    }
  }, [instanceId]);

  const loadDisk = useCallback(async (from: string, to: string) => {
    setDiskLoading(true);
    try {
      const [diskRows, freeRows] = await Promise.all([
        apiService.getMetrics({ instance_id: instanceId, metric_type: 'disk_usage_percent', from, to }),
        apiService.getMetrics({ instance_id: instanceId, metric_type: 'disk_free_gb', from, to }),
      ]);
      setDiskMetrics([...diskRows].reverse());
      setDiskFreeMetrics([...freeRows].reverse());
    } catch {
      // ignore
    } finally {
      setDiskLoading(false);
    }
  }, [instanceId]);

  useEffect(() => {
    loadSpace();
    loadDisk(dayjs().subtract(1, 'hour').toISOString(), dayjs().toISOString());
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [instanceId]);

  const pickerPresets: { label: string; value: () => [dayjs.Dayjs, dayjs.Dayjs] }[] = [
    { label: '最近 1 小时',  value: () => [dayjs().subtract(1, 'hour'),  dayjs()] },
    { label: '最近 6 小时',  value: () => [dayjs().subtract(6, 'hour'),  dayjs()] },
    { label: '最近 24 小时', value: () => [dayjs().subtract(24, 'hour'), dayjs()] },
    { label: '最近 7 天',    value: () => [dayjs().subtract(7, 'day'),   dayjs()] },
  ];

  const handleRangeChange = (vals: [dayjs.Dayjs, dayjs.Dayjs]) => {
    setPickerRange(vals);
    loadDisk(vals[0].toISOString(), vals[1].toISOString());
  };

  const diskSeries = diskMetrics.map((m) => m.metric_value);
  const diskTs = diskMetrics.map((m) => m.collected_at);

  const estimateDaysLeft = (): number | null => {
    const sorted = diskFreeMetrics.slice(-144);
    if (sorted.length < 2) return null;
    const first = sorted[0];
    const last = sorted[sorted.length - 1];
    const daysDiff = (new Date(last.collected_at).getTime() - new Date(first.collected_at).getTime()) / 86400000;
    if (daysDiff <= 0) return null;
    const dailyDrop = (first.metric_value - last.metric_value) / daysDiff;
    if (dailyDrop <= 0) return null;
    return Math.round(last.metric_value / dailyDrop);
  };

  const daysLeft = estimateDaysLeft();
  const diskPct = spaceData?.disk_usage_pct ?? 0;
  const diskColor = diskPct > 85 ? '#ff4d4f' : diskPct > 70 ? '#faad14' : '#52c41a';

  const tableColumns = [
    { title: '数据库', dataIndex: 'table_schema', key: 'schema', width: 120 },
    { title: '表名', dataIndex: 'table_name', key: 'table' },
    {
      title: '行数', dataIndex: 'table_rows', key: 'rows', width: 100,
      sorter: (a: TableSpaceRow, b: TableSpaceRow) => b.table_rows - a.table_rows,
    },
    {
      title: '总大小 (MB)', dataIndex: 'total_mb', key: 'total', width: 120,
      sorter: (a: TableSpaceRow, b: TableSpaceRow) => b.total_mb - a.total_mb,
      defaultSortOrder: 'ascend' as const,
    },
    { title: '数据空间 (MB)', dataIndex: 'data_mb', key: 'data', width: 130 },
    { title: '索引空间 (MB)', dataIndex: 'index_mb', key: 'index', width: 130 },
  ];

  const noPKColumns = [
    { title: '数据库', dataIndex: 'table_schema', key: 'schema' },
    { title: '表名', dataIndex: 'table_name', key: 'table' },
  ];

  return (
    <Spin spinning={spaceLoading}>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={8}>
          <Card size="small" title="磁盘使用率">
            <Progress type="circle" percent={diskPct} strokeColor={diskColor} size={80} />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card size="small" title="剩余空间">
            <Statistic value={spaceData?.disk_free_gb ?? '--'} suffix="GB" valueStyle={{ color: '#1890ff' }} />
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card size="small" title="预估可用天数">
            {daysLeft != null ? (
              <Statistic value={daysLeft} suffix="天" valueStyle={{ color: daysLeft < 7 ? '#ff4d4f' : '#52c41a' }} />
            ) : (
              <span style={{ color: '#999' }}>数据不足</span>
            )}
          </Card>
        </Col>
      </Row>

      <Card
        size="small"
        title="磁盘使用率趋势"
        style={{ marginBottom: 16 }}
        extra={
          <RangePicker
            showTime
            size="small"
            value={pickerRange}
            presets={pickerPresets}
            allowClear={false}
            style={{ width: 360 }}
            onChange={(vals) => {
              if (!vals?.[0] || !vals?.[1]) return;
              handleRangeChange([vals[0] as dayjs.Dayjs, vals[1] as dayjs.Dayjs]);
            }}
            onOk={(vals) => {
              if (!vals?.[0] || !vals?.[1]) return;
              handleRangeChange([vals[0] as dayjs.Dayjs, vals[1] as dayjs.Dayjs]);
            }}
          />
        }
      >
        <Spin spinning={diskLoading}>
          <MultiLineChart
            series={[{ name: '磁盘使用率', data: diskSeries, color: '#d48806' }]}
            timestamps={diskTs}
            height={200}
            unit="%"
          />
        </Spin>
      </Card>

      <Card
        size="small"
        title="Top 50 库表（按大小）"
        style={{ marginBottom: 16 }}
        extra={<Button size="small" icon={<ReloadOutlined />} onClick={loadSpace}>刷新</Button>}
      >
        <Table
          dataSource={spaceData?.tables ?? []}
          rowKey={(r) => `${r.table_schema}.${r.table_name}`}
          size="small"
          pagination={{ pageSize: 10 }}
          columns={tableColumns}
        />
      </Card>

      <Card size="small" title="无主键表">
        {!spaceData?.no_pk_tables || spaceData.no_pk_tables.length === 0 ? (
          <Empty description="✅ 暂无无主键表" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        ) : (
          <Table
            dataSource={spaceData.no_pk_tables}
            rowKey={(r) => `${r.table_schema}.${r.table_name}`}
            size="small"
            pagination={{ pageSize: 10 }}
            columns={noPKColumns}
          />
        )}
      </Card>
    </Spin>
  );
};

// ════════════════════════════════════════════════════════════════
// 主组件
// ════════════════════════════════════════════════════════════════
const InstanceDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [instance, setInstance] = useState<Instance | null>(null);
  const [metrics, setMetrics] = useState<MetricRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState('overview');
  const [activatedTabs, setActivatedTabs] = useState<Set<string>>(new Set(['overview']));

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    try {
      const [inst, rows] = await Promise.all([
        apiService.getInstance(id),
        apiService.getMetrics({ instance_id: id, limit: 2000 }),
      ]);
      setInstance(inst as unknown as Instance);
      setMetrics([...rows].reverse());
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, [load]);

  const handleTabChange = (key: string) => {
    setActiveTab(key);
    setActivatedTabs((prev) => new Set([...prev, key]));
  };

  if (loading && !instance) {
    return <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" /></div>;
  }

  if (!instance) {
    return (
      <Empty description="实例不存在">
        <Button onClick={() => navigate('/instances')}>返回实例列表</Button>
      </Empty>
    );
  }

  const statusMap: Record<string, { color: string; text: string }> = {
    active: { color: 'success', text: '正常' },
    error: { color: 'error', text: '异常' },
    inactive: { color: 'default', text: '停用' },
    unknown: { color: 'default', text: '未知' },
  };
  const { color: statusColor, text: statusText } =
    statusMap[instance.status] ?? { color: 'default', text: instance.status };

  return (
    <div>
      <Row justify="space-between" align="middle" style={{ marginBottom: 16 }}>
        <Col>
          <Space>
            <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/instances')} type="text" />
            <DatabaseOutlined style={{ color: '#1890ff', fontSize: 20 }} />
            <h2 style={{ margin: 0 }}>{instance.name}</h2>
            <Tag color={statusColor}>{statusText}</Tag>
          </Space>
        </Col>
        <Col>
          <Tooltip title="刷新">
            <ReloadOutlined
              spin={loading}
              style={{ fontSize: 16, cursor: 'pointer', color: '#1890ff' }}
              onClick={load}
            />
          </Tooltip>
        </Col>
      </Row>

      <Card style={{ marginBottom: 16 }}>
        <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
          <Descriptions.Item label="主机地址">{instance.host}:{instance.port}</Descriptions.Item>
          <Descriptions.Item label="Agent 端口">{(instance as any).agentPort ?? 9877}</Descriptions.Item>
          <Descriptions.Item label="MySQL 版本">
            {(() => {
              const row = metrics.filter((m) => m.metric_type === 'mysql_version').slice(-1)[0];
              if (!row) return '--';
              try { return JSON.parse(row.extra_data || '{}').string_value ?? '--'; }
              catch { return '--'; }
            })()}
          </Descriptions.Item>
          <Descriptions.Item label="最近采集">
            {metrics.length > 0
              ? (() => { const t = metrics[metrics.length - 1].collected_at; return new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN'); })() : '--'}
          </Descriptions.Item>
        </Descriptions>
      </Card>

      <Tabs
        activeKey={activeTab}
        onChange={handleTabChange}
        items={[
          {
            key: 'overview',
            label: '概览',
            children: <OverviewTab instanceId={id!} metrics={metrics} />,
          },
          {
            key: 'performance',
            label: '性能趋势',
            children: activatedTabs.has('performance')
              ? <PerformanceTab instanceId={id!} />
              : null,
          },
          {
            key: 'sessions',
            label: '实时会话',
            children: activatedTabs.has('sessions')
              ? <SessionsTab instanceId={id!} />
              : null,
          },
          {
            key: 'space',
            label: '空间分析',
            children: activatedTabs.has('space')
              ? <SpaceTab instanceId={id!} />
              : null,
          },
        ]}
      />
    </div>
  );
};

export default InstanceDetail;
