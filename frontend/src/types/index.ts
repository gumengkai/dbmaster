// 实例类型
export interface Instance {
  id: string;
  name: string;
  type: 'OceanBase' | 'MySQL' | 'PostgreSQL';
  host: string;
  port: number;
  agentPort?: number;
  status: 'active' | 'inactive' | 'error' | 'unknown' | 'healthy' | 'warning' | 'critical';
  healthScore: number;
  version: string;
  createdAt: string;
  updatedAt: string;
}

// 告警类型
export interface Incident {
  id: string;
  instanceId: string;
  instanceName: string;
  level: 'critical' | 'warning' | 'info';
  title: string;
  description: string;
  status: 'active' | 'acknowledged' | 'resolved' | 'diagnosing';
  createdAt: string;
  resolvedAt?: string;
  metrics?: Record<string, any>;
}

/**
 * 连续触发的告警事件（episode）
 * 同类告警间隔 > 15 分钟则视为独立事件
 */
export interface IncidentGroup {
  latestId: string;
  /** 最新 incident 的真实状态，含 diagnosing / open / acknowledged / resolved 等 */
  latestIncidentStatus?: string;
  instanceId: string;
  instanceName: string;
  title: string;
  level: 'critical' | 'warning' | 'info';
  /** active = 仍在触发中；resolved = 已结束 */
  status: 'active' | 'resolved';
  /** 本次事件内的触发次数 */
  count: number;
  /** 事件开始时间 */
  firstAt: string;
  /** 最近一次触发时间 */
  lastAt: string;
  /** 事件结束时间（resolved 时有值） */
  resolvedAt?: string;
  description: string;
}

// 诊断报告类型
export interface DiagnosisReport {
  id: string;
  instanceId: string;
  instanceName: string;
  incidentId?: string;
  type: 'performance' | 'security' | 'capacity';
  summary: string;
  score: number;
  findings: Finding[];
  recommendations: Recommendation[];
  rootCause?: string;
  llmResponse?: string;
  executionPlan?: {
    id: string;
    riskLevel: string;
    status: string;
    steps: {
      id: string;
      order: number;
      name: string;
      description: string;
      riskLevel: string;
      requiresApproval: boolean;
      supportsRollback: boolean;
    }[];
  } | null;
  createdAt: string;
}

export interface Finding {
  id: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  title: string;
  description: string;
  evidence: string;
}

export interface Recommendation {
  id: string;
  priority: 'high' | 'medium' | 'low';
  title: string;
  description: string;
  estimatedImpact: string;
}

// 执行计划类型
export interface ExecutionPlan {
  id: string;
  instanceId: string;
  instanceName: string;
  type: string;
  description: string;
  steps: PlanStep[];
  status: 'pending' | 'approved' | 'executing' | 'completed' | 'failed';
  createdBy: string;
  createdAt: string;
  approvedBy?: string;
  approvedAt?: string;
}

export interface PlanStep {
  id: string;
  order: number;
  name: string;
  description: string;
  command?: string;
  rollback?: string;
  requiresApproval: boolean;
  riskLevel: string;
  supportsRollback: boolean;
}

// 知识库文章类型
export interface KnowledgeArticle {
  id: string;
  title: string;
  category: string;
  tags: string[];
  content: string;
  author: string;
  createdAt: string;
  updatedAt: string;
  views: number;
}

// API 响应类型
export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

export interface PageResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
}

// WebSocket 消息类型
export interface WebSocketMessage<T> {
  type: 
    | 'metrics'
    | 'incident'
    | 'agent-progress'
    | 'heartbeat'
    | 'connected'
    | 'disconnected'
    | 'info'
    | 'error'
    | 'approval-ack';
  timestamp: string;
  data: T;
  client_id?: string;
}

export interface MetricsData {
  instanceId?: string;
  instance?: string;
  cpu?: number;
  memory?: number;
  disk?: number;
  disk_io?: number;
  connections?: number;
  qps?: number;
  latency?: number;
  [key: string]: any;
}

// Agent 进度类型
export interface AgentProgress {
  task_id: string;
  step: 'starting' | 'analyzing' | 'waiting_approval' | 'executing' | 'verifying' | 'completed';
  message: string;
  progress: number;
  details?: Record<string, any>;
  needs_approval?: boolean;
  approval_request?: {
    action: string;
    description: string;
    risk_level: 'low' | 'medium' | 'high';
    estimated_impact?: string;
  };
  correlation_id?: string;
  summary?: {
    total_duration?: string;
    performance_improvement?: string;
    affected_queries?: number;
  };
}