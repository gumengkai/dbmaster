import React, { useState, useEffect, useCallback } from 'react';
import {
  Card,
  Tag,
  Button,
  Modal,
  Descriptions,
  Space,
  Input,
  Select,
  Table,
  Badge,
  Tooltip,
  message,
  Timeline,
  Typography,
  DatePicker,
  Divider,
  Spin,
  Alert,
  Steps,
  Empty,
  Row,
  Col,
  Drawer,
  Collapse,
  Tabs,
} from 'antd';
import {
  AlertOutlined,
  SearchOutlined,
  FileSearchOutlined,
  ExclamationCircleOutlined,
  RobotOutlined,
  CheckOutlined,
  CloseOutlined,
  ReloadOutlined,
  BranchesOutlined,
  BookOutlined,
  CodeOutlined,
  BulbOutlined,
  ToolOutlined,
  EyeOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
} from '@ant-design/icons';
import type { DiagnosisDetail, ReactChainItem } from '@/services/api';
import type { Dayjs } from 'dayjs';
import { useWebSocketIncidents } from '@/hooks/useWebSocket';
import apiService from '@/services/api';
import type { Incident, IncidentGroup, DiagnosisReport } from '@/types';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';
import 'dayjs/locale/zh-cn';

dayjs.extend(relativeTime);
dayjs.locale('zh-cn');

const { Text, Title } = Typography;

// ─── 颜色/标签工具 ───────────────────────────────────────────────────────────

const LEVEL_COLOR: Record<string, string> = {
  critical: 'red',
  high: 'volcano',
  warning: 'orange',
  medium: 'gold',
  info: 'blue',
  low: 'cyan',
};

const RISK_COLOR: Record<string, string> = {
  low: 'green',
  medium: 'gold',
  high: 'orange',
  critical: 'red',
};

const PLAN_STATUS: Record<string, { color: 'default' | 'processing' | 'success' | 'error' | 'warning'; text: string }> = {
  pending:   { color: 'warning',    text: '待审批' },
  approved:  { color: 'processing', text: '已批准/执行中' },
  executing: { color: 'processing', text: '执行中' },
  completed: { color: 'success',    text: '已完成' },
  failed:    { color: 'error',      text: '执行失败' },
  rejected:  { color: 'default',    text: '已拒绝' },
};

function LevelTag({ level }: { level: string }) {
  return (
    <Tag color={LEVEL_COLOR[level] ?? 'default'} style={{ fontWeight: 600 }}>
      {level.toUpperCase()}
    </Tag>
  );
}

function StatusBadge({ status }: { status: string }) {
  const cfgMap: Record<string, { status: any; text: string }> = {
    active:       { status: 'error',      text: '活跃中' },
    resolved:     { status: 'success',    text: '已结束' },
    acknowledged: { status: 'warning',    text: '已确认' },
    diagnosing:   { status: 'processing', text: '诊断中' },
  };
  const cfg = cfgMap[status] ?? { status: 'default', text: status };
  return <Badge status={cfg.status} text={cfg.text} />;
}

// ─── 诊断详情 Drawer ──────────────────────────────────────────────────────────

const { Panel } = Collapse;

interface DiagnosisDetailDrawerProps {
  reportId: string;
  open: boolean;
  onClose: () => void;
}

const DiagnosisDetailDrawer: React.FC<DiagnosisDetailDrawerProps> = ({ reportId, open, onClose }) => {
  const [detail, setDetail] = useState<DiagnosisDetail | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !reportId) return;
    setLoading(true);
    apiService.getDiagnosisReportDetail(reportId)
      .then(d => setDetail(d))
      .catch(() => message.error('加载诊断详情失败'))
      .finally(() => setLoading(false));
  }, [open, reportId]);

  const renderReactItem = (item: ReactChainItem) => {
    const isFinal = item.action === 'final_answer';
    return (
      <div
        key={item.round}
        style={{
          padding: '10px 14px',
          marginBottom: 8,
          background: isFinal ? '#f6ffed' : '#fafafa',
          border: `1px solid ${isFinal ? '#b7eb8f' : '#e8e8e8'}`,
          borderRadius: 6,
        }}
      >
        {/* 轮次标题 */}
        <Space style={{ marginBottom: 6 }}>
          <Tag color={isFinal ? 'success' : 'blue'} style={{ fontWeight: 600 }}>
            Round {item.round}
          </Tag>
          {isFinal ? (
            <Space size={4}>
              <BulbOutlined style={{ color: '#52c41a' }} />
              <Text strong style={{ color: '#52c41a' }}>最终答案</Text>
            </Space>
          ) : (
            <Space size={4}>
              <ToolOutlined style={{ color: '#1890ff' }} />
              <Text strong>{item.tool || item.action}</Text>
              {item.status === 'success' ? (
                <CheckCircleOutlined style={{ color: '#52c41a' }} />
              ) : item.status === 'error' ? (
                <CloseCircleOutlined style={{ color: '#ff4d4f' }} />
              ) : null}
            </Space>
          )}
        </Space>

        {/* Thought */}
        {item.thought && (
          <div style={{ marginBottom: 6 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>💭 思考：</Text>
            <Text italic style={{ fontSize: 12, color: '#595959' }}> {item.thought}</Text>
          </div>
        )}

        {/* 工具调用参数 */}
        {!isFinal && item.params && (
          <div style={{ marginBottom: 6 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>📥 参数：</Text>
            <pre style={{
              margin: '4px 0 0',
              padding: '6px 8px',
              background: '#fff',
              border: '1px solid #f0f0f0',
              borderRadius: 4,
              fontSize: 11,
              maxHeight: 120,
              overflow: 'auto',
            }}>
              {Object.keys(item.params).length === 0
                ? '（无参数）'
                : JSON.stringify(item.params, null, 2)}
            </pre>
          </div>
        )}

        {/* Observation / Answer */}
        {!isFinal && item.observation !== undefined && item.observation !== null && (
          <div>
            <Text type="secondary" style={{ fontSize: 11 }}>📤 结果：</Text>
            <pre style={{
              margin: '4px 0 0',
              padding: '6px 8px',
              background: '#fff',
              border: '1px solid #f0f0f0',
              borderRadius: 4,
              fontSize: 11,
              maxHeight: 200,
              overflow: 'auto',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-all',
            }}>
              {(() => {
                const obs = item.observation;
                if (typeof obs === 'string') {
                  // 尝试格式化 JSON 字符串
                  try { return JSON.stringify(JSON.parse(obs), null, 2); } catch { return obs; }
                }
                if (typeof obs === 'object') {
                  const s = JSON.stringify(obs, null, 2);
                  return s === '{}' || s === '[]' ? '（工具返回为空）' : s;
                }
                return String(obs);
              })()}
            </pre>
          </div>
        )}
        {isFinal && item.answer && (
          <pre style={{
            margin: '4px 0 0',
            padding: '6px 8px',
            background: '#fff',
            border: '1px solid #b7eb8f',
            borderRadius: 4,
            fontSize: 11,
            maxHeight: 200,
            overflow: 'auto',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-all',
          }}>
            {typeof item.answer === 'string'
              ? item.answer
              : JSON.stringify(item.answer as object, null, 2)}
          </pre>
        )}
      </div>
    );
  };

  const tabItems = [
    // ① Skill 匹配
    {
      key: 'skill',
      label: (
        <Space size={4}>
          <BranchesOutlined />
          Skill 匹配
        </Space>
      ),
      children: detail?.skillMatched ? (
        <Descriptions bordered size="small" column={1}>
          <Descriptions.Item label="技能名称">
            <Space>
              <Text strong>{detail.skillMatched.displayName || detail.skillMatched.name}</Text>
              <Tag>{detail.skillMatched.version}</Tag>
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label="适用条件">
            <Space wrap>
              {detail.skillMatched.applicableConditions.length > 0
                ? detail.skillMatched.applicableConditions.map((c, i) => (
                    <Tag key={i} color="blue">{c}</Tag>
                  ))
                : <Text type="secondary">-</Text>}
            </Space>
          </Descriptions.Item>
          <Descriptions.Item label="关联工具">
            <Space wrap>
              {detail.skillMatched.relatedTools.length > 0
                ? detail.skillMatched.relatedTools.map((t, i) => (
                    <Tag key={i} icon={<ToolOutlined />} color="geekblue">{t}</Tag>
                  ))
                : <Text type="secondary">-</Text>}
            </Space>
          </Descriptions.Item>
        </Descriptions>
      ) : (
        <Empty description="无 Skill 匹配信息" style={{ padding: '24px 0' }} />
      ),
    },
    // ② RAG 检索
    {
      key: 'rag',
      label: (
        <Space size={4}>
          <BookOutlined />
          知识库检索
          {detail?.ragDocuments?.length ? (
            <Badge count={detail.ragDocuments.length} style={{ backgroundColor: '#52c41a' }} />
          ) : null}
        </Space>
      ),
      children: detail?.ragDocuments?.length ? (
        <Collapse size="small" ghost>
          {detail.ragDocuments.map((doc, i) => (
            <Panel
              key={i}
              header={
                <Space>
                  <BookOutlined style={{ color: '#1890ff' }} />
                  <Text strong>{doc.title || `文档 ${i + 1}`}</Text>
                  {doc.category && <Tag color="cyan">{doc.category}</Tag>}
                </Space>
              }
            >
              <pre style={{
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-all',
                fontSize: 12,
                background: '#fafafa',
                padding: '8px 12px',
                borderRadius: 4,
                maxHeight: 200,
                overflow: 'auto',
                margin: 0,
              }}>
                {doc.content}
              </pre>
            </Panel>
          ))}
        </Collapse>
      ) : (
        <Empty description="无知识库检索结果" style={{ padding: '24px 0' }} />
      ),
    },
    // ③ ReAct 调用链
    {
      key: 'react',
      label: (
        <Space size={4}>
          <BranchesOutlined />
          Agent 推理链
          {detail?.reactChain?.length ? (
            <Badge count={detail.reactChain.length} style={{ backgroundColor: '#1890ff' }} />
          ) : null}
        </Space>
      ),
      children: detail?.reactChain?.length ? (
        <div style={{ maxHeight: 480, overflowY: 'auto', paddingRight: 4 }}>
          {detail.reactChain.map(item => renderReactItem(item))}
        </div>
      ) : (
        <Empty description="无 ReAct 调用记录" style={{ padding: '24px 0' }} />
      ),
    },
    // ④ LLM 原文
    {
      key: 'llm',
      label: (
        <Space size={4}>
          <CodeOutlined />
          LLM 原始交互
        </Space>
      ),
      children: (
        <Collapse size="small" defaultActiveKey={detail?.llmResponse ? [] : []}>
          <Panel key="prompt" header={<Space><EyeOutlined />完整 Prompt</Space>}>
            <pre style={{
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-all',
              fontSize: 11,
              background: '#fafafa',
              padding: '8px 12px',
              borderRadius: 4,
              maxHeight: 300,
              overflow: 'auto',
              margin: 0,
              color: '#595959',
            }}>
              {detail?.llmPrompt || '（无 Prompt 记录）'}
            </pre>
          </Panel>
          <Panel key="response" header={<Space><CodeOutlined />LLM 原始输出</Space>}>
            {(() => {
              const raw = detail?.llmResponse;
              if (!raw) {
                return <Text type="secondary" style={{ fontSize: 12 }}>（无 LLM 响应记录）</Text>;
              }
              const isError = raw.startsWith('[ERROR]');
              // 尝试格式化 JSON
              let display = raw;
              if (!isError) {
                try { display = JSON.stringify(JSON.parse(raw), null, 2); } catch { /* 纯文本，不处理 */ }
              }
              return (
                <pre style={{
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-all',
                  fontSize: 11,
                  background: isError ? '#fff2f0' : '#fafafa',
                  padding: '8px 12px',
                  borderRadius: 4,
                  maxHeight: 300,
                  overflow: 'auto',
                  margin: 0,
                  color: isError ? '#cf1322' : '#595959',
                  border: isError ? '1px solid #ffccc7' : 'none',
                }}>
                  {display}
                </pre>
              );
            })()}
          </Panel>
        </Collapse>
      ),
    },
  ];

  return (
    <Drawer
      title={
        <Space>
          <RobotOutlined style={{ color: '#1890ff' }} />
          诊断详情
        </Space>
      }
      width={680}
      open={open}
      onClose={onClose}
      destroyOnClose
    >
      {loading ? (
        <div style={{ textAlign: 'center', paddingTop: 80 }}>
          <Spin tip="加载中..." size="large" />
        </div>
      ) : (
        <Tabs items={tabItems} defaultActiveKey="react" size="small" />
      )}
    </Drawer>
  );
};

// ─── 诊断面板 ─────────────────────────────────────────────────────────────────

interface DiagnosisPanelProps {
  incidentId: string;
  incidentStatus?: string;
}

const DiagnosisPanel: React.FC<DiagnosisPanelProps> = ({ incidentId, incidentStatus }) => {
  const [report, setReport] = useState<DiagnosisReport | null | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [approving, setApproving] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [planStatus, setPlanStatus] = useState<import('@/services/api').ExecutionPlanStatus | null>(null);
  const pollTimerRef = React.useRef<ReturnType<typeof setInterval> | null>(null);

  const fetchReport = useCallback(async () => {
    setLoading(true);
    try {
      const r = await apiService.getDiagnosisReportByIncident(incidentId);
      setReport(r);
    } catch {
      setReport(null);
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => { fetchReport(); }, [fetchReport]);

  // 轮询执行计划状态
  const fetchPlanStatus = useCallback(async (planId: string) => {
    try {
      const s = await apiService.getExecutionPlanStatus(planId);
      setPlanStatus(s);
      // 终态停止轮询
      if (['completed', 'failed', 'cancelled', 'rejected'].includes(s.status)) {
        if (pollTimerRef.current) { clearInterval(pollTimerRef.current); pollTimerRef.current = null; }
        fetchReport(); // 刷新 report 拿最新状态
      }
    } catch { /* ignore */ }
  }, [fetchReport]);

  useEffect(() => {
    const planId = report?.executionPlan?.id;
    if (!planId) { setPlanStatus(null); return; }
    const activeStatuses = ['approved', 'executing'];
    if (activeStatuses.includes(report?.executionPlan?.status ?? '')) {
      fetchPlanStatus(planId);
      pollTimerRef.current = setInterval(() => fetchPlanStatus(planId), 3000);
    } else {
      fetchPlanStatus(planId);
    }
    return () => { if (pollTimerRef.current) { clearInterval(pollTimerRef.current); pollTimerRef.current = null; } };
  }, [report?.executionPlan?.id, report?.executionPlan?.status, fetchPlanStatus]);

  const handleApprove = async (planId: string) => {
    setApproving(true);
    try {
      await apiService.approveExecutionPlan(planId, true);
      message.success('执行计划已批准，开始执行');
      fetchReport();
      // 批准后立即开始轮询
      fetchPlanStatus(planId);
      pollTimerRef.current = setInterval(() => fetchPlanStatus(planId), 3000);
    } catch {
      message.error('操作失败');
    } finally {
      setApproving(false);
    }
  };

  const handleReject = async (planId: string) => {
    setApproving(true);
    try {
      await apiService.approveExecutionPlan(planId, false);
      message.warning('执行计划已拒绝');
      fetchReport();
    } catch {
      message.error('操作失败');
    } finally {
      setApproving(false);
    }
  };

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '24px 0' }}>
        <Spin tip="加载诊断报告中..." />
      </div>
    );
  }

  // 正在诊断中：不展示可能过期的旧报告，直接显示诊断中动画
  if (incidentStatus === 'diagnosing') {
    return (
      <div style={{ textAlign: 'center', padding: '24px 0' }}>
        <Spin tip="AI 正在诊断中，请稍候..." />
      </div>
    );
  }

  if (!report) {
    return (
      <Empty
        image={<RobotOutlined style={{ fontSize: 40, color: '#bbb' }} />}
        imageStyle={{ height: 50 }}
        description={
          <Space direction="vertical" size={4}>
            <Text type="secondary">暂无诊断报告</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              告警触发后系统会自动诊断，或手动触发诊断
            </Text>
          </Space>
        }
        style={{ padding: '16px 0' }}
      >
        <Button size="small" icon={<ReloadOutlined />} onClick={fetchReport}>
          重新查询
        </Button>
      </Empty>
    );
  }

  const plan = report.executionPlan;
  const planStatusDisplay = plan ? (PLAN_STATUS[plan.status] ?? { color: 'default' as const, text: plan.status }) : null;

  // 从 audit_logs 里构建每个步骤的执行状态
  const stepStatusMap: Record<string, 'finish' | 'error' | 'process' | 'wait'> = {};
  if (planStatus?.audit_logs) {
    for (const log of planStatus.audit_logs) {
      const m = log.action?.match(/^STEP_(\d+)_/);
      if (m) {
        const idx = m[1];
        stepStatusMap[idx] = log.status === 'success' ? 'finish' : log.status === 'rejected' ? 'error' : 'process';
      } else if (log.status === 'success') {
        plan?.steps.forEach((s, i) => {
          if (s.name === log.tool_name || log.action?.includes(s.name)) {
            if (!stepStatusMap[String(i)]) stepStatusMap[String(i)] = 'finish';
          }
        });
      } else if (log.status === 'failed' || log.status === 'error') {
        plan?.steps.forEach((s, i) => {
          if (s.name === log.tool_name || log.action?.includes(s.name)) {
            if (!stepStatusMap[String(i)]) stepStatusMap[String(i)] = 'error';
          }
        });
      }
    }
  }

  return (
    <div>
      {/* 根因摘要 */}
      <Alert
        type="info"
        showIcon
        icon={<RobotOutlined />}
        message={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Space>
              <Text strong>根因分析</Text>
              {report.score != null && (
                <Tag color={report.score >= 80 ? 'green' : report.score >= 60 ? 'gold' : 'orange'}>
                  置信度 {report.score}%
                </Tag>
              )}
              <Text type="secondary" style={{ fontSize: 12 }}>
                {dayjs(report.createdAt).format('YYYY-MM-DD HH:mm:ss')}
              </Text>
            </Space>
            <Button
              type="link"
              size="small"
              icon={<EyeOutlined />}
              onClick={() => setDetailOpen(true)}
              style={{ padding: '0 4px' }}
            >
              诊断详情
            </Button>
          </div>
        }
        description={
          <div style={{ marginTop: 4 }}>
            {report.rootCause || report.summary || '正在分析中...'}
          </div>
        }
        style={{ marginBottom: 16 }}
      />

      {/* 诊断详情 Drawer */}
      <DiagnosisDetailDrawer
        reportId={report.id}
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
      />

      <Row gutter={16}>
        {/* 修复建议 */}
        {report.recommendations && report.recommendations.length > 0 && (
          <Col span={plan ? 12 : 24}>
            <Title level={5} style={{ marginTop: 0, marginBottom: 8 }}>修复建议</Title>
            {report.recommendations.map((rec, i) => (
              <div
                key={rec.id ?? i}
                style={{
                  padding: '8px 12px',
                  background: '#fafafa',
                  borderRadius: 6,
                  marginBottom: 8,
                  borderLeft: `3px solid ${LEVEL_COLOR[rec.priority] === 'red' ? '#ff4d4f' : LEVEL_COLOR[rec.priority] === 'volcano' ? '#fa541c' : LEVEL_COLOR[rec.priority] === 'orange' ? '#fa8c16' : '#faad14'}`,
                }}
              >
                <Space size={4}>
                  <Tag color={LEVEL_COLOR[rec.priority] ?? 'default'} style={{ fontSize: 11 }}>
                    {rec.priority}
                  </Tag>
                  <Text style={{ fontSize: 13 }}>{rec.title}</Text>
                </Space>
                {rec.estimatedImpact && (
                  <div style={{ fontSize: 12, color: '#888', marginTop: 2 }}>
                    {rec.estimatedImpact}
                  </div>
                )}
              </div>
            ))}
          </Col>
        )}

        {/* 执行计划 */}
        {plan && (
          <Col span={report.recommendations && report.recommendations.length > 0 ? 12 : 24}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
              <Title level={5} style={{ margin: 0 }}>执行计划</Title>
              <Tag color={RISK_COLOR[plan.riskLevel] ?? 'default'}>
                风险: {plan.riskLevel}
              </Tag>
              <Badge status={planStatusDisplay!.color} text={planStatusDisplay!.text} />
              {['approved', 'executing'].includes(plan.status) && (
                <Spin size="small" />
              )}
            </div>

            {plan.steps.length > 0 && (
              <Steps
                size="small"
                direction="vertical"
                style={{ marginBottom: 12 }}
                items={plan.steps.map((s, i) => {
                  const ss = stepStatusMap[String(i)];
                  const isExecuting = plan.status === 'executing' && !ss;
                  return {
                    title: (
                      <Space size={4} wrap>
                        <span style={{ fontSize: 13 }}>{s.name}</span>
                        <Tag color={RISK_COLOR[s.riskLevel] ?? 'default'} style={{ fontSize: 11 }}>
                          {s.riskLevel}
                        </Tag>
                        {s.requiresApproval && <Tag color="orange" style={{ fontSize: 11 }}>需审批</Tag>}
                        {s.supportsRollback && <Tag color="cyan" style={{ fontSize: 11 }}>可回滚</Tag>}
                      </Space>
                    ),
                    description: (
                      <div style={{ marginTop: 2 }}>
                        {s.description && (
                          <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>{s.description}</Text>
                        )}
                        {s.command && (
                          <pre style={{
                            margin: '4px 0 0',
                            padding: '4px 8px',
                            background: '#f5f5f5',
                            border: '1px solid #e8e8e8',
                            borderRadius: 3,
                            fontSize: 11,
                            fontFamily: 'monospace',
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-all',
                          }}>
                            {s.command}
                          </pre>
                        )}
                        {s.supportsRollback && s.rollback && (
                          <div style={{ marginTop: 2 }}>
                            <Text type="secondary" style={{ fontSize: 11 }}>回滚: </Text>
                            <Text style={{ fontSize: 11, fontFamily: 'monospace', color: '#888' }}>{s.rollback}</Text>
                          </div>
                        )}
                      </div>
                    ),
                    status: ss ?? (isExecuting ? 'process' : 'wait'),
                  };
                })}
              />
            )}

            {/* 审计日志（执行后才有） */}
            {planStatus && (planStatus.audit_logs ?? []).length > 0 && (
              <Collapse size="small" style={{ marginBottom: 8 }}>
                <Panel key="audit" header={
                  <Space size={4}>
                    <FileSearchOutlined />
                    <span style={{ fontSize: 12 }}>执行记录</span>
                  </Space>
                }>
                  {planStatus.audit_logs.map((log, i) => (
                    <div key={i} style={{
                      padding: '5px 8px',
                      marginBottom: 4,
                      background: log.status === 'success' ? '#f6ffed' : (log.status === 'failed' || log.status === 'error') ? '#fff2f0' : '#fafafa',
                      border: `1px solid ${log.status === 'success' ? '#b7eb8f' : (log.status === 'failed' || log.status === 'error') ? '#ffccc7' : '#f0f0f0'}`,
                      borderRadius: 4,
                    }}>
                      <Space size={6}>
                        {log.status === 'success'
                          ? <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 12 }} />
                          : (log.status === 'failed' || log.status === 'error')
                            ? <CloseCircleOutlined style={{ color: '#ff4d4f', fontSize: 12 }} />
                            : null}
                        <Text style={{ fontSize: 12 }}>{log.tool_name || log.action}</Text>
                        {log.executed_at && (
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            {dayjs(log.executed_at + (log.executed_at.endsWith('Z') ? '' : '+00:00')).format('HH:mm:ss')}
                          </Text>
                        )}
                      </Space>
                    </div>
                  ))}
                </Panel>
              </Collapse>
            )}

            {/* 审批按钮：仅当计划 pending 且有步骤需要审批时显示 */}
            {plan.status === 'pending' && plan.steps.some((s: any) => s.requiresApproval) && (
              <Space>
                <Button
                  size="small"
                  type="primary"
                  icon={<CheckOutlined />}
                  loading={approving}
                  onClick={() => handleApprove(plan.id)}
                >
                  批准执行
                </Button>
                <Button
                  size="small"
                  danger
                  icon={<CloseOutlined />}
                  loading={approving}
                  onClick={() => handleReject(plan.id)}
                >
                  拒绝
                </Button>
              </Space>
            )}

            {/* 执行结果摘要 */}
            {plan.status === 'completed' && (
              <Alert type="success" showIcon message="执行完成" style={{ marginTop: 8 }} />
            )}
            {plan.status === 'failed' && (
              <Alert type="error" showIcon message="执行失败，请查看审计日志" style={{ marginTop: 8 }} />
            )}
            {plan.status === 'rejected' && (
              <Alert type="warning" showIcon message="已拒绝执行" style={{ marginTop: 8 }} />
            )}
          </Col>
        )}
      </Row>
    </div>
  );
};

// ─── 详情弹窗 ─────────────────────────────────────────────────────────────────

interface DetailModalProps {
  group: IncidentGroup | null;
  onClose: () => void;
}

const DetailModal: React.FC<DetailModalProps> = ({ group, onClose }) => {
  const [history, setHistory] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(false);
  const [detailInc, setDetailInc] = useState<Incident | null>(null);

  useEffect(() => {
    if (!group) { setHistory([]); return; }
    setLoading(true);
    apiService.getIncidentHistory(group.instanceId, group.title, group.firstAt, group.lastAt)
      .then(r => setHistory(r.items))
      .catch(() => message.error('加载历史失败'))
      .finally(() => setLoading(false));
  }, [group]);

  const handleAck = async (id: string) => {
    await apiService.acknowledgeIncident(id);
    message.success('已确认');
    setHistory(h => h.map(i => i.id === id ? { ...i, status: 'acknowledged' as const } : i));
  };

  const handleResolve = async (id: string) => {
    await apiService.resolveIncident(id, '');
    message.success('已解决');
    setHistory(h => h.map(i => i.id === id ? { ...i, status: 'resolved' as const } : i));
  };

  const histCols: any[] = [
    {
      title: '发生时间',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 160,
      render: (t: string) => dayjs(t).format('MM-DD HH:mm:ss'),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <StatusBadge status={s} />,
    },
    {
      title: '描述',
      dataIndex: 'description',
      key: 'description',
      ellipsis: true,
    },
    {
      title: '结束时间',
      dataIndex: 'resolvedAt',
      key: 'resolvedAt',
      width: 140,
      render: (t?: string) =>
        t ? dayjs(t + (t.endsWith('Z') ? '' : '+00:00')).format('MM-DD HH:mm:ss') : <Text type="secondary">-</Text>,
    },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_: any, rec: Incident) => (
        <Space size="small">
          <Button type="link" size="small" onClick={() => setDetailInc(rec)}>详情</Button>
          {rec.status === 'active' && (
            <Button type="link" size="small" onClick={() => handleAck(rec.id)}>确认</Button>
          )}
          {rec.status === 'acknowledged' && (
            <Button type="link" size="small" danger onClick={() => handleResolve(rec.id)}>解决</Button>
          )}
        </Space>
      ),
    },
  ];

  return (
    <>
      <Modal
        title={
          <Space>
            <FileSearchOutlined />
            <span>{group?.title}</span>
            {group && <LevelTag level={group.level} />}
            <StatusBadge status={group?.status ?? ''} />
          </Space>
        }
        open={!!group}
        onCancel={onClose}
        footer={<Button onClick={onClose}>关闭</Button>}
        width={1000}
        destroyOnClose
        styles={{ body: { maxHeight: '75vh', overflowY: 'auto' } }}
      >
        {/* 基本信息 */}
        <Descriptions size="small" column={3} style={{ marginBottom: 16 }}>
          <Descriptions.Item label="实例">{group?.instanceName}</Descriptions.Item>
          <Descriptions.Item label="触发次数">
            <Tag color="geekblue">{group?.count} 次</Tag>
          </Descriptions.Item>
          <Descriptions.Item label="首次发生">
            {group ? dayjs(group.firstAt).format('YYYY-MM-DD HH:mm:ss') : '-'}
          </Descriptions.Item>
          <Descriptions.Item label="最近触发">
            {group ? dayjs(group.lastAt).format('YYYY-MM-DD HH:mm:ss') : '-'}
          </Descriptions.Item>
          <Descriptions.Item label="结束时间">
            {group?.resolvedAt ? dayjs(group.resolvedAt + (group.resolvedAt.endsWith('Z') ? '' : '+00:00')).format('YYYY-MM-DD HH:mm:ss') : (
              <Text type="danger">仍在持续</Text>
            )}
          </Descriptions.Item>
        </Descriptions>

        {/* 智能诊断 */}
        <Divider orientation="left" style={{ margin: '12px 0' }}>
          <Space>
            <RobotOutlined style={{ color: '#1890ff' }} />
            <span>智能诊断</span>
          </Space>
        </Divider>
        {group?.latestId && (
          <DiagnosisPanel incidentId={group.latestId} incidentStatus={group.latestIncidentStatus} />
        )}

        {/* 触发历史 */}
        <Divider orientation="left" style={{ margin: '16px 0 12px' }}>
          触发历史（共 {group?.count ?? 0} 次）
        </Divider>
        <Table
          rowKey="id"
          columns={histCols}
          dataSource={history}
          loading={loading}
          size="small"
          pagination={{ pageSize: 10, showSizeChanger: false, showTotal: t => `共 ${t} 条` }}
          rowClassName={(rec: Incident) =>
            rec.status === 'active' || rec.status === 'diagnosing'
              ? 'incident-row-active'
              : ''
          }
        />
      </Modal>

      {/* 单条告警详情 */}
      <Modal
        title="告警详情"
        open={!!detailInc}
        onCancel={() => setDetailInc(null)}
        footer={<Button onClick={() => setDetailInc(null)}>关闭</Button>}
        width={600}
        destroyOnClose
      >
        {detailInc && (
          <Descriptions bordered column={1} size="small">
            <Descriptions.Item label="级别"><LevelTag level={detailInc.level} /></Descriptions.Item>
            <Descriptions.Item label="状态"><StatusBadge status={detailInc.status} /></Descriptions.Item>
            <Descriptions.Item label="发生时间">
              {dayjs(detailInc.createdAt).format('YYYY-MM-DD HH:mm:ss')}
            </Descriptions.Item>
            {detailInc.resolvedAt && (
              <Descriptions.Item label="结束时间">
                {dayjs(detailInc.resolvedAt + (detailInc.resolvedAt.endsWith('Z') ? '' : '+00:00')).format('YYYY-MM-DD HH:mm:ss')}
              </Descriptions.Item>
            )}
            <Descriptions.Item label="描述">{detailInc.description}</Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </>
  );
};

// ─── 主组件 ───────────────────────────────────────────────────────────────────

const { RangePicker } = DatePicker;

const Incidents: React.FC = () => {
  const [groups, setGroups] = useState<IncidentGroup[]>([]);
  const [instances, setInstances] = useState<{ value: string; label: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchText, setSearchText] = useState('');
  const [instanceFilter, setInstanceFilter] = useState<string>('');
  const [timeRange, setTimeRange] = useState<[Dayjs, Dayjs] | null>(null);
  const [selectedGroup, setSelectedGroup] = useState<IncidentGroup | null>(null);
  const { latestIncident } = useWebSocketIncidents();

  const fetchGroups = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await apiService.getIncidentGroups();
      setGroups(resp.groups);
    } catch {
      message.error('加载告警列表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchGroups();
    apiService.getInstances().then(r => {
      setInstances(r.items.map(i => ({ value: i.id, label: i.name })));
    }).catch(() => {});
  }, [fetchGroups]);

  useEffect(() => {
    if (latestIncident) {
      message.warning(`新告警：${latestIncident.title ?? '未知告警'}`);
      fetchGroups();
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [latestIncident]);

  const filtered = groups.filter(g => {
    const matchSearch =
      g.title.toLowerCase().includes(searchText.toLowerCase()) ||
      g.instanceName.toLowerCase().includes(searchText.toLowerCase());
    const matchInstance = !instanceFilter || g.instanceId === instanceFilter;
    const matchTime = !timeRange || (() => {
      const t = dayjs(g.lastAt);
      return t.isAfter(timeRange[0]) && t.isBefore(timeRange[1]);
    })();
    return matchSearch && matchInstance && matchTime;
  });

  const activeGroups = filtered.filter(g => g.status === 'active');

  const columns: any[] = [
    {
      title: '级别',
      dataIndex: 'level',
      key: 'level',
      width: 90,
      render: (l: string) => <LevelTag level={l} />,
      filters: [
        { text: 'CRITICAL', value: 'critical' },
        { text: 'WARNING',  value: 'warning' },
        { text: 'INFO',     value: 'info' },
      ],
      onFilter: (v: any, r: IncidentGroup) => r.level === v,
    },
    {
      title: '告警类型',
      dataIndex: 'title',
      key: 'title',
      render: (text: string, rec: IncidentGroup) => (
        <Space>
          <AlertOutlined style={{ color: rec.level === 'critical' ? '#ff4d4f' : '#faad14' }} />
          <strong>{text}</strong>
          {rec.status === 'active' && (
            <Badge dot title="仍在触发中" style={{ backgroundColor: '#ff4d4f' }} />
          )}
        </Space>
      ),
    },
    {
      title: '实例',
      dataIndex: 'instanceName',
      key: 'instanceName',
      width: 140,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 95,
      render: (s: string) => <StatusBadge status={s} />,
    },
    {
      title: '触发次数',
      dataIndex: 'count',
      key: 'count',
      width: 90,
      align: 'center' as const,
      render: (cnt: number) => <Tag color="geekblue">{cnt} 次</Tag>,
      sorter: (a: IncidentGroup, b: IncidentGroup) => a.count - b.count,
    },
    {
      title: '首次发生',
      dataIndex: 'firstAt',
      key: 'firstAt',
      width: 155,
      render: (t: string) => (
        <Tooltip title={dayjs(t).format('YYYY-MM-DD HH:mm:ss')}>
          <Text type="secondary" style={{ fontSize: 12 }}>{dayjs(t).fromNow()}</Text>
        </Tooltip>
      ),
    },
    {
      title: '最近触发',
      dataIndex: 'lastAt',
      key: 'lastAt',
      width: 155,
      defaultSortOrder: 'descend' as const,
      sorter: (a: IncidentGroup, b: IncidentGroup) =>
        new Date(a.lastAt).getTime() - new Date(b.lastAt).getTime(),
      render: (t: string) => dayjs(t).format('MM-DD HH:mm:ss'),
    },
    {
      title: '结束时间',
      dataIndex: 'resolvedAt',
      key: 'resolvedAt',
      width: 145,
      render: (t?: string) =>
        t ? dayjs(t + (t.endsWith('Z') ? '' : '+00:00')).format('MM-DD HH:mm:ss') : (
          <Text type="danger" style={{ fontSize: 12 }}>仍在持续</Text>
        ),
    },
    {
      title: '操作',
      key: 'action',
      width: 80,
      render: (_: any, rec: IncidentGroup) => (
        <Button
          type="link"
          size="small"
          icon={<FileSearchOutlined />}
          onClick={() => setSelectedGroup(rec)}
        >
          详情
        </Button>
      ),
    },
  ];

  return (
    <div>
      <Card
        title="告警时间线"
        extra={
          <Space wrap>
            <Input
              placeholder="搜索告警..."
              prefix={<SearchOutlined />}
              style={{ width: 180 }}
              value={searchText}
              onChange={e => setSearchText(e.target.value)}
              allowClear
            />
            <Select
              style={{ width: 150 }}
              placeholder="全部实例"
              value={instanceFilter || undefined}
              onChange={v => setInstanceFilter(v ?? '')}
              allowClear
              options={instances}
            />
            <RangePicker
              showTime={{ format: 'HH:mm' }}
              format="MM-DD HH:mm"
              placeholder={['开始时间', '结束时间']}
              onChange={val => setTimeRange(val as [Dayjs, Dayjs] | null)}
            />
            <Button onClick={fetchGroups} loading={loading}>刷新</Button>
          </Space>
        }
      >
        {/* 活跃告警时间线 */}
        {activeGroups.length > 0 && (
          <Card
            type="inner"
            title={
              <Space>
                <ExclamationCircleOutlined style={{ color: '#ff4d4f' }} />
                活跃告警
                <Badge count={activeGroups.length} style={{ backgroundColor: '#ff4d4f' }} />
              </Space>
            }
            style={{ marginBottom: 16, borderColor: '#ffa39e' }}
          >
            <Timeline
              mode="left"
              items={activeGroups.map(g => ({
                color: g.level === 'critical' ? 'red' : 'orange',
                dot: g.level === 'critical' ? (
                  <ExclamationCircleOutlined style={{ fontSize: 16, color: '#ff4d4f' }} />
                ) : undefined,
                children: (
                  <div>
                    <Space wrap style={{ marginBottom: 4 }}>
                      <strong>{g.title}</strong>
                      <LevelTag level={g.level} />
                      <Tag color="geekblue">触发 {g.count} 次</Tag>
                    </Space>
                    <div style={{ fontSize: 12, color: '#666', marginBottom: 6 }}>
                      实例：{g.instanceName}
                      &nbsp;·&nbsp;首次 {dayjs(g.firstAt).format('MM-DD HH:mm')}
                      &nbsp;·&nbsp;最近 {dayjs(g.lastAt).format('MM-DD HH:mm')}
                    </div>
                    {g.description && (
                      <div style={{ fontSize: 12, color: '#888', marginBottom: 6, maxWidth: 500 }}>
                        {g.description}
                      </div>
                    )}
                    <Button
                      size="small"
                      icon={<FileSearchOutlined />}
                      onClick={() => setSelectedGroup(g)}
                    >
                      查看详情
                    </Button>
                  </div>
                ),
              }))}
            />
          </Card>
        )}

        {/* 完整聚合列表 */}
        <Table
          columns={columns}
          dataSource={filtered}
          rowKey={r => `${r.instanceId}-${r.title}`}
          loading={loading}
          size="small"
          pagination={{
            pageSize: 20,
            showSizeChanger: true,
            showTotal: total => `共 ${total} 条`,
            pageSizeOptions: ['10', '20', '50'],
          }}
          rowClassName={(rec: IncidentGroup) =>
            rec.status === 'active' ? 'incident-row-active' : 'incident-row-resolved'
          }
        />
      </Card>

      <DetailModal
        group={selectedGroup}
        onClose={() => setSelectedGroup(null)}
      />

      <style>{`
        .incident-row-active > td { background: #fff7e6 !important; }
        .incident-row-resolved > td { color: #888; }
      `}</style>
    </div>
  );
};

export default Incidents;
