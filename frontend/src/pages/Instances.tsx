import React, { useState } from 'react';
import {
  Table,
  Button,
  Space,
  Modal,
  Form,
  Input,
  InputNumber,
  Tag,
  Popconfirm,
  message,
  Card,
  Steps,
  Alert,
  Spin,
  Typography,
  Progress,
  Descriptions,
  Divider,
  Tooltip,
} from 'antd';
import {
  PlusOutlined,
  DeleteOutlined,
  DatabaseOutlined,
  SyncOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  CopyOutlined,
  ReloadOutlined,
  InfoCircleOutlined,
  DownloadOutlined,
} from '@ant-design/icons';
import { useInstances } from '@/hooks/useInstances';
import apiService from '@/services/api';
import type { Instance } from '@/types';

const { Text } = Typography;

interface ProbeResult {
  agent_ok: boolean;
  agent_version: string;
  mysql_ok: boolean;
  mysql_version: string;
  slow_log_enabled: boolean;
  long_query_time: number | null;
  performance_schema_enabled: boolean;
  error: string;
}

interface ManageCommand {
  label: string;
  cmd: string;
}

interface InstallInfo {
  command: string;
  pkg_url: string;
  install_dir: string;
  manage_commands: ManageCommand[];
}

interface AddFormValues {
  name: string;
  host: string;
  port: number;
  username: string;
  password: string;
  agent_port: number;
}

/* ─── 代码块 + 复制按钮 ─── */
const CodeBlock: React.FC<{ code: string; lang?: string }> = ({ code }) => {
  const copy = () =>
    navigator.clipboard
      .writeText(code)
      .then(() => message.success('已复制'))
      .catch(() => message.error('复制失败'));

  return (
    <div style={{ position: 'relative' }}>
      <pre
        style={{
          background: '#1e1e1e',
          color: '#d4d4d4',
          padding: '10px 42px 10px 14px',
          borderRadius: 6,
          fontSize: 12,
          lineHeight: 1.7,
          whiteSpace: 'pre-wrap',
          wordBreak: 'break-all',
          margin: 0,
          maxHeight: 240,
          overflowY: 'auto',
        }}
      >
        {code}
      </pre>
      <Button
        size="small"
        icon={<CopyOutlined />}
        onClick={copy}
        style={{ position: 'absolute', top: 6, right: 6, opacity: 0.8 }}
      />
    </div>
  );
};

/* ─── 安装区块 ─── */
const AgentInstallPanel: React.FC<{
  installInfo: InstallInfo | null;
  loading: boolean;
  agentOk: boolean;
  onReprobe: () => void;
}> = ({ installInfo, loading, agentOk, onReprobe }) => {
  if (agentOk) {
    return (
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          padding: '12px 16px',
          background: '#f6ffed',
          border: '1px solid #b7eb8f',
          borderRadius: 8,
        }}
      >
        <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 16 }} />
        <Text strong style={{ color: '#389e0d' }}>Agent 运行正常，DBMaster 通过 performance_schema 实时采集慢 SQL 与性能指标</Text>
      </div>
    );
  }

  return (
    <div style={{ border: '1px solid #e8e8e8', borderRadius: 8, overflow: 'hidden' }}>
      {/* 头部 */}
      <div
        style={{
          padding: '10px 16px',
          background: '#fafafa',
          borderBottom: '1px solid #f0f0f0',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <Space>
          <DownloadOutlined style={{ color: '#1677ff' }} />
          <Text strong>安装 DBMaster Agent</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            （部署在 MySQL 主机，是 DBMaster 与目标实例交互的唯一网关）
          </Text>
        </Space>
        <Button size="small" icon={<ReloadOutlined />} loading={loading} onClick={onReprobe}>
          重新检测
        </Button>
      </div>

      {/* 内容 */}
      <div style={{ padding: '14px 16px' }}>
        {loading && !installInfo && (
          <Space style={{ padding: '8px 0' }}>
            <Spin size="small" />
            <Text type="secondary">正在生成安装命令…</Text>
          </Space>
        )}

        {installInfo && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {/* 步骤 1：下载安装包 */}
            <div>
              <Text strong style={{ fontSize: 13 }}>第一步：下载安装包</Text>
              <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
                <Button
                  icon={<DownloadOutlined />}
                  href={installInfo.pkg_url}
                  target="_blank"
                  type="default"
                >
                  下载 dbmaster-agent.tar.gz
                </Button>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() =>
                    navigator.clipboard
                      .writeText(installInfo.pkg_url)
                      .then(() => message.success('下载链接已复制'))
                  }
                >
                  复制链接
                </Button>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  （Linux 静态二进制，无运行时依赖）
                </Text>
              </div>
            </div>

            <Divider style={{ margin: '0' }} />

            {/* 步骤 2：上传并安装 */}
            <div>
              <Text strong style={{ fontSize: 13 }}>第二步：上传到目标主机并执行安装命令</Text>
              <Text type="secondary" style={{ display: 'block', marginTop: 4, marginBottom: 8, fontSize: 12 }}>
                将安装包上传至目标 MySQL 主机后，执行以下命令完成安装、配置并启动 Agent。
                Agent 启动后将在本机暴露 HTTP 接口，DBMaster 的指标采集、慢查询分析、锁等待检测、诊断执行等所有操作均通过此接口与 MySQL 交互：
              </Text>
              <CodeBlock code={installInfo.command} />
              <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  type="primary"
                  ghost
                  onClick={() =>
                    navigator.clipboard
                      .writeText(installInfo.command)
                      .then(() => message.success('安装命令已复制'))
                  }
                >
                  复制安装命令
                </Button>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  安装完成后点击「重新检测」确认 Agent 已就绪
                </Text>
              </div>
            </div>

            <Divider style={{ margin: '0' }} />

            {/* 常用运维命令 */}
            {installInfo.manage_commands.length > 0 && (
              <div>
                <Text strong style={{ fontSize: 13 }}>常用运维命令</Text>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 8, fontSize: 12 }}>
                  <tbody>
                    {installInfo.manage_commands.filter(({ cmd }) => cmd).map(({ label, cmd }) => (
                      <tr key={label} style={{ borderBottom: '1px solid #f5f5f5' }}>
                        <td style={{ padding: '5px 12px 5px 0', color: '#666', whiteSpace: 'nowrap', width: 70 }}>
                          {label}
                        </td>
                        <td style={{ padding: '4px 0' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <Text code style={{ fontSize: 12, flex: 1, wordBreak: 'break-all' }}>{cmd}</Text>
                            <Button
                              type="text"
                              size="small"
                              icon={<CopyOutlined />}
                              style={{ flexShrink: 0, color: '#aaa' }}
                              onClick={() =>
                                navigator.clipboard
                                  .writeText(cmd)
                                  .then(() => message.success(`已复制: ${label}`))
                              }
                            />
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

/* ════════════════════════════════════════════════════════════ */
/* 主页面                                                        */
/* ════════════════════════════════════════════════════════════ */
const Instances: React.FC = () => {
  const { instances, loading, refresh } = useInstances();

  const [modalVisible, setModalVisible] = useState(false);
  const [currentStep, setCurrentStep] = useState(0);
  const [form] = Form.useForm<AddFormValues>();

  const [probing, setProbing] = useState(false);
  const [probeResult, setProbeResult] = useState<ProbeResult | null>(null);
  const [probeFailed, setProbeFailed] = useState(false);

  const [installInfo, setInstallInfo] = useState<InstallInfo | null>(null);
  const [fetchingCmd, setFetchingCmd] = useState(false);

  const [submitting, setSubmitting] = useState(false);

  /* 打开弹窗 */
  const handleOpenAdd = () => {
    form.resetFields();
    setCurrentStep(0);
    setProbeResult(null);
    setProbeFailed(false);
    setInstallInfo(null);
    setModalVisible(true);
  };

  /* 获取安装命令（不再传递 slow_log，改用 performance_schema） */
  const fetchInstallInfo = async (vals: AddFormValues) => {
    setFetchingCmd(true);
    try {
      const resp = await apiService.getInstallCommand({
        mysql_host: vals.host,
        mysql_port: vals.port,
        mysql_user: vals.username,
        mysql_password: vals.password,
        listen_port: vals.agent_port,
      });
      setInstallInfo(resp);
    } catch {
      /* 不影响主流程 */
    } finally {
      setFetchingCmd(false);
    }
  };

  /* Step 0 → Step 1：先 probe，再生成安装命令 */
  const handleProbe = async () => {
    try {
      await form.validateFields();
    } catch {
      return;
    }
    const vals = form.getFieldsValue();

    setProbing(true);
    setProbeResult(null);
    setProbeFailed(false);
    setInstallInfo(null);

    try {
      const probe = await apiService.probeAgent({
        host: vals.host,
        agent_port: vals.agent_port,
        mysql_port: vals.port,
        mysql_user: vals.username,
        mysql_password: vals.password,
      }) as ProbeResult;
      setProbeResult(probe);
    } catch {
      setProbeFailed(true);
    }

    setProbing(false);
    await fetchInstallInfo(vals);
    setCurrentStep(1);
  };

  /* Step 1 重新探测 */
  const handleReprobe = async () => {
    const vals = form.getFieldsValue();
    setProbing(true);
    try {
      const result = (await apiService.probeAgent({
        host: vals.host,
        agent_port: vals.agent_port,
        mysql_port: vals.port,
        mysql_user: vals.username,
        mysql_password: vals.password,
      })) as ProbeResult;
      setProbeResult(result);
      setProbeFailed(false);
      if (result.agent_ok) message.success('Agent 已连通！');
      await fetchInstallInfo(vals);
    } catch {
      setProbeFailed(true);
      message.warning('探测失败，请确认 Agent 已启动');
    } finally {
      setProbing(false);
    }
  };

  /* 删除实例 */
  const handleDelete = async (id: string) => {
    try {
      await apiService.deleteInstance(id);
      message.success('删除成功');
      refresh();
    } catch {
      message.error('删除失败');
    }
  };

  /* Step 2 确认 */
  const handleConfirm = async () => {
    setSubmitting(true);
    try {
      const vals = form.getFieldsValue();
      await apiService.createInstance({
        name: vals.name,
        host: vals.host,
        port: vals.port,
        username: vals.username,
        password: vals.password,
        agent_port: vals.agent_port,
      } as any);
      message.success('实例添加成功，30s 后 Agent 开始自动采集指标');
      setModalVisible(false);
      refresh();
    } catch {
      message.error('添加失败');
    } finally {
      setSubmitting(false);
    }
  };

  /* ── 表格列 ── */
  const columns: any[] = [
    {
      title: '实例名称',
      dataIndex: 'name',
      key: 'name',
      render: (text: string) => (
        <Space>
          <DatabaseOutlined style={{ color: '#1890ff' }} />
          <strong>{text}</strong>
        </Space>
      ),
    },
    {
      title: '连接信息',
      key: 'connection',
      render: (_: any, r: any) => (
        <Text code style={{ fontSize: 12 }}>{r.host}:{r.port}</Text>
      ),
    },
    {
      title: (
        <Space size={4}>
          Agent 端口
          <Tooltip title="DBMaster 通过此端口与 Agent 通信，包括指标采集、慢查询分析、锁检测、诊断执行等所有操作，均经由 Agent HTTP 接口转发至 MySQL">
            <InfoCircleOutlined style={{ color: '#bbb' }} />
          </Tooltip>
        </Space>
      ),
      key: 'agentPort',
      render: (_: any, r: any) => <Text type="secondary">{r.agentPort || 9877}</Text>,
    },
    {
      title: '健康评分',
      dataIndex: 'healthScore',
      key: 'healthScore',
      render: (score: number) => (
        <Progress
          percent={score}
          size="small"
          strokeColor={score >= 80 ? '#52c41a' : score >= 60 ? '#faad14' : '#ff4d4f'}
          style={{ width: 90 }}
        />
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (status: string) => {
        const map: Record<string, { color: string; text: string }> = {
          active:   { color: 'success', text: '运行中' },
          inactive: { color: 'default', text: '已停止' },
          error:    { color: 'error',   text: '采集异常' },
          unknown:  { color: 'default', text: '未知' },
        };
        const { color, text } = map[status] || { color: 'default', text: status };
        return (
          <Tag color={color} icon={status === 'active' ? <SyncOutlined spin /> : undefined}>
            {text}
          </Tag>
        );
      },
    },
    {
      title: '更新时间',
      dataIndex: 'updatedAt',
      key: 'updatedAt',
      render: (t: string) => (t ? new Date(/Z|[+-]\d{2}:\d{2}$/.test(t) ? t : t + 'Z').toLocaleString('zh-CN') : '-'),
    },
    {
      title: '操作',
      key: 'action',
      width: 80,
      render: (_: any, r: Instance) => (
        <Popconfirm
          title="确定删除此实例吗？"
          onConfirm={() => handleDelete(r.id)}
          okText="确定"
          cancelText="取消"
        >
          <Button type="link" size="small" danger icon={<DeleteOutlined />}>删除</Button>
        </Popconfirm>
      ),
    },
  ];

  /* ── Step 0：填写信息 ── */
  const renderStep0 = () => (
    <Form
      form={form}
      layout="vertical"
      initialValues={{ port: 3306, agent_port: 9877 }}
      style={{ marginTop: 8 }}
    >
      <Form.Item name="name" label="实例名称" rules={[{ required: true, message: '请输入实例名称' }]}>
        <Input placeholder="例如：mysql-prod-01" />
      </Form.Item>

      <Form.Item
        name="host"
        label="MySQL 主机地址"
        rules={[{ required: true, message: '请输入主机地址' }]}
        extra="填写 DBMaster 服务器能访问到的 IP 或域名"
      >
        <Input placeholder="例如：101.43.96.94" />
      </Form.Item>

      <div style={{ display: 'flex', gap: 16 }}>
        <Form.Item name="port" label="MySQL 端口" rules={[{ required: true }]} style={{ flex: 1 }}>
          <InputNumber style={{ width: '100%' }} min={1} max={65535} />
        </Form.Item>
        <Form.Item
          name="agent_port"
          label={
            <Space size={4}>
              Agent 监听端口
              <Tooltip title="Agent 在目标主机暴露的 HTTP 端口，默认 9877。DBMaster 所有对目标 MySQL 的操作（指标采集、诊断分析、执行修复）均通过此端口经 Agent 转发，不直连 MySQL">
                <InfoCircleOutlined style={{ color: '#bbb' }} />
              </Tooltip>
            </Space>
          }
          rules={[{ required: true }]}
          style={{ flex: 1 }}
        >
          <InputNumber style={{ width: '100%' }} min={1} max={65535} />
        </Form.Item>
      </div>

      <div style={{ display: 'flex', gap: 16 }}>
        <Form.Item
          name="username"
          label="MySQL 用户名"
          rules={[{ required: true, message: '请输入用户名' }]}
          style={{ flex: 1 }}
        >
          <Input placeholder="root" />
        </Form.Item>
        <Form.Item
          name="password"
          label="MySQL 密码"
          rules={[{ required: true, message: '请输入密码' }]}
          style={{ flex: 1 }}
        >
          <Input.Password />
        </Form.Item>
      </div>

    </Form>
  );

  /* ── Step 1：连通测试 + 安装 Agent ── */
  const renderStep1 = () => {
    if (probing) {
      return (
        <div style={{ textAlign: 'center', padding: '40px 0' }}>
          <Spin size="large" />
          <div style={{ marginTop: 16, color: '#888' }}>正在探测连通性，请稍候…</div>
        </div>
      );
    }

    const agentOk = probeResult?.agent_ok ?? false;
    const mysqlOk = probeResult?.mysql_ok ?? false;
    const hasResult = probeResult !== null || probeFailed;

    return (
      <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 14 }}>
        {/* 连通结果 */}
        {hasResult && probeResult && (
          <div
            style={{
              display: 'flex',
              gap: 0,
              border: '1px solid #e8e8e8',
              borderRadius: 8,
              overflow: 'hidden',
            }}
          >
            {[
              { label: 'MySQL 连接', ok: mysqlOk, detail: mysqlOk ? probeResult.mysql_version : '' },
              { label: 'Agent 服务', ok: agentOk, detail: agentOk ? `v${probeResult.agent_version}` : '' },
            ].map(({ label, ok, detail }, i) => (
              <div
                key={label}
                style={{
                  flex: 1,
                  padding: '12px 16px',
                  background: ok ? '#f6ffed' : '#fff7e6',
                  borderLeft: i > 0 ? '1px solid #e8e8e8' : 'none',
                }}
              >
                <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>{label}</div>
                <Space size={4}>
                  {ok
                    ? <CheckCircleOutlined style={{ color: '#52c41a' }} />
                    : <CloseCircleOutlined style={{ color: '#faad14' }} />}
                  <Text style={{ color: ok ? '#389e0d' : '#d46b08' }}>
                    {ok ? `连通${detail ? `（${detail}）` : ''}` : '未连通'}
                  </Text>
                </Space>
              </div>
            ))}
          </div>
        )}

        {hasResult && probeFailed && (
          <Alert type="warning" showIcon message="无法连接到探测服务，请先安装 Agent 再重新检测" />
        )}

        {hasResult && probeResult && !mysqlOk && (
          <Alert
            type="error"
            showIcon
            message="MySQL 连接失败"
            description={probeResult.error || '请返回上一步检查主机地址、端口、账号密码'}
          />
        )}

        {/* MySQL 采集配置探测结果 */}
        {hasResult && probeResult && mysqlOk && (
          <div
            style={{
              border: '1px solid #e8e8e8',
              borderRadius: 8,
              padding: '12px 16px',
              background: '#fafafa',
            }}
          >
            <div style={{ fontSize: 12, color: '#888', marginBottom: 8 }}>MySQL 采集配置（自动探测）</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 24px' }}>
              <Space size={4}>
                {probeResult.performance_schema_enabled
                  ? <CheckCircleOutlined style={{ color: '#52c41a' }} />
                  : <CloseCircleOutlined style={{ color: '#ff4d4f' }} />}
                <Text style={{ fontSize: 13 }}>
                  performance_schema：{probeResult.performance_schema_enabled ? '已开启' : '未开启'}
                </Text>
              </Space>
              <Space size={4}>
                {probeResult.slow_log_enabled
                  ? <CheckCircleOutlined style={{ color: '#52c41a' }} />
                  : <CloseCircleOutlined style={{ color: '#faad14' }} />}
                <Text style={{ fontSize: 13 }}>
                  慢查询日志：{probeResult.slow_log_enabled ? '已开启' : '未开启'}
                </Text>
              </Space>
              {probeResult.long_query_time !== null && (
                <Text style={{ fontSize: 13, color: '#595959' }}>
                  慢查询阈值：<Text strong>{probeResult.long_query_time}s</Text>
                </Text>
              )}
            </div>
          </div>
        )}

        {/* performance_schema 未开启时的错误告警 */}
        {hasResult && probeResult && mysqlOk && probeResult.performance_schema_enabled === false && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 4 }}
            message="performance_schema 未开启，慢 SQL 采集将无法工作"
            description={
              <div style={{ fontSize: 12 }}>
                <div style={{ marginBottom: 6, color: '#595959' }}>
                  DBMaster 通过 <strong>performance_schema.events_statements_summary_by_digest</strong> 采集慢 SQL 聚合数据。
                  请开启 performance_schema（需重启 MySQL）：
                </div>
                <Text
                  code
                  copyable
                  style={{ display: 'block', fontSize: 12, background: '#f0f0f0', padding: '4px 8px', borderRadius: 4 }}
                >
                  SET GLOBAL performance_schema = ON;
                </Text>
              </div>
            }
          />
        )}

        {/* 慢查询日志未开启时的建议 */}
        {hasResult && probeResult && mysqlOk && !probeResult.slow_log_enabled && (
          <Alert
            type="warning"
            showIcon
            style={{ marginTop: 4 }}
            message="慢查询日志未开启（可选）"
            description={
              <div style={{ fontSize: 12 }}>
                <div style={{ marginBottom: 6, color: '#595959' }}>
                  即使未开启慢日志，performance_schema 也能正常采集慢 SQL 聚合数据。
                  如需同时开启慢日志以供参考：
                </div>
                <Text
                  code
                  copyable
                  style={{ display: 'block', fontSize: 12, background: '#f0f0f0', padding: '4px 8px', borderRadius: 4 }}
                >
                  SET PERSIST slow_query_log = ON;
                </Text>
              </div>
            }
          />
        )}

        {/* Agent 安装区块 */}
        <AgentInstallPanel
          installInfo={installInfo}
          loading={fetchingCmd}
          agentOk={agentOk}
          onReprobe={handleReprobe}
        />

        {/* MySQL 通但 agent 未就绪时的提示 */}
        {hasResult && mysqlOk && !agentOk && (
          <Alert
            type="warning"
            showIcon
            message="您仍可先添加实例，Agent 安装后 DBMaster 会自动开始采集指标"
          />
        )}
      </div>
    );
  };

  /* ── Step 2：确认摘要 ── */
  const renderStep2 = () => {
    const vals = form.getFieldsValue();
    return (
      <div style={{ marginTop: 8 }}>
        <Descriptions column={1} bordered size="small">
          <Descriptions.Item label="实例名称">{vals.name}</Descriptions.Item>
          <Descriptions.Item label="MySQL 地址">
            <Text code>{vals.host}:{vals.port}</Text>
          </Descriptions.Item>
          <Descriptions.Item label="Agent 端口">
            <Text code>{vals.agent_port}</Text>
          </Descriptions.Item>
          <Descriptions.Item label="MySQL 用户名">{vals.username}</Descriptions.Item>
          {probeResult && (
            <>
              <Descriptions.Item label="MySQL 连通">
                {probeResult.mysql_ok
                  ? <Tag color="success">✓ 正常（{probeResult.mysql_version}）</Tag>
                  : <Tag color="error">✗ 失败</Tag>}
              </Descriptions.Item>
              <Descriptions.Item label="Agent 状态">
                {probeResult.agent_ok
                  ? <Tag color="success">✓ 运行中</Tag>
                  : <Tag color="warning">尚未安装（添加后可随时安装）</Tag>}
              </Descriptions.Item>
            </>
          )}
        </Descriptions>
        <Alert
          type="info"
          showIcon
          style={{ marginTop: 16 }}
          message="确认后实例立即添加，DBMaster 每 60s 通过 performance_schema 采集慢 SQL 聚合数据，无需配置慢日志文件路径。诊断、执行、锁检测等所有操作经由 Agent 与 MySQL 交互。"
        />
      </div>
    );
  };

  /* ── 弹窗底部按钮 ── */
  const modalFooter = () => {
    if (currentStep === 0) {
      return [
        <Button key="cancel" onClick={() => setModalVisible(false)}>取消</Button>,
        <Button key="probe" type="primary" loading={probing} onClick={handleProbe}>
          测试连接 →
        </Button>,
      ];
    }
    if (currentStep === 1) {
      return [
        <Button key="back" onClick={() => setCurrentStep(0)}>← 上一步</Button>,
        <Tooltip key="next" title={probeResult && !probeResult.mysql_ok ? 'MySQL 连接失败，请返回修改' : ''}>
          <Button type="primary" disabled={!!probeResult && !probeResult.mysql_ok} onClick={() => setCurrentStep(2)}>
            下一步 →
          </Button>
        </Tooltip>,
      ];
    }
    return [
      <Button key="back" onClick={() => setCurrentStep(1)}>← 上一步</Button>,
      <Button key="confirm" type="primary" loading={submitting} onClick={handleConfirm}>
        确认添加
      </Button>,
    ];
  };

  const stepItems = [
    { title: '填写信息' },
    { title: '安装 Agent' },
    { title: '确认添加' },
  ];

  return (
    <div>
      <Card
        title="实例管理"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={handleOpenAdd}>
            添加实例
          </Button>
        }
      >
        <Table
          columns={columns}
          dataSource={instances}
          rowKey="id"
          loading={loading}
          pagination={{ pageSize: 10, showSizeChanger: true }}
          locale={{ emptyText: '暂无实例，点击右上角「添加实例」开始接入' }}
        />
      </Card>

      <Modal
        title="添加 MySQL 实例"
        open={modalVisible}
        footer={modalFooter()}
        onCancel={() => setModalVisible(false)}
        width={720}
        styles={{ body: { padding: '16px 24px 8px' } }}
      >
        <Steps
          current={currentStep}
          items={stepItems}
          size="small"
          style={{ marginBottom: 20 }}
        />
        {/* Step 0：始终渲染 Form，保持字段值 */}
        <div style={{ display: currentStep === 0 ? 'block' : 'none' }}>
          {renderStep0()}
        </div>
        {currentStep === 1 && renderStep1()}
        {currentStep === 2 && renderStep2()}
      </Modal>
    </div>
  );
};

export default Instances;
