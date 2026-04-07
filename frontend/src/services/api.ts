import axios, { AxiosInstance } from 'axios';
import type { PageResponse } from '@/types';
import type { Instance, Incident, IncidentGroup, DiagnosisReport, ExecutionPlan, KnowledgeArticle } from '@/types';

export interface MetricRow {
  id: number;
  instance_id: string;
  metric_type: string;
  metric_value: number;
  extra_data: string | null;
  collected_at: string;
}

export interface SessionRow {
  id: number;
  user: string;
  host: string;
  db: string;
  command: string;
  time: number;
  state: string;
  sql_text: string | null;
}

export interface SessionSummary {
  total: number;
  sleep: number;
  active: number;
  max_time: number;
}

export interface TableSpaceRow {
  table_schema: string;
  table_name: string;
  table_rows: number;
  total_mb: number;
  data_mb: number;
  index_mb: number;
}

export interface SpaceAnalysis {
  disk_usage_pct: number;
  disk_free_gb: number;
  tables: TableSpaceRow[];
  no_pk_tables: { table_schema: string; table_name: string }[];
}

export interface LockWaitRow {
  waiting_trx_id: string;
  waiting_thread_id: number;
  waiting_pid: number;
  waiting_user: string;
  waiting_sql: string | null;
  wait_seconds: number;
  blocking_trx_id: string;
  blocking_thread_id: number;
  blocking_pid: number;
  blocking_user: string;
  blocking_sql: string | null;
}

export interface LongTrxRow {
  trx_id: string;
  thread_id: number;
  trx_started: string;
  running_seconds: number;
  trx_state: string;
  last_sql: string | null;
  trx_rows_locked: number;
  trx_rows_modified: number;
  user: string;
  host: string;
  db: string;
}

export interface SlowQueryRow {
  id: number;
  instance_id: string;
  sql_text: string;
  query_time: number;
  lock_time: number;
  rows_sent: number;
  rows_examined: number;
  rows_affected: number;
  thread_id: number | null;
  db_name: string | null;
  user_host: string;
  executed_at: string;
  collected_at: string;
  // performance_schema 新增聚合字段
  digest: string | null;
  digest_text: string | null;
  count_star: number;
  query_time_total: number;
  query_time_max: number;
  no_index_used: number;
  tmp_disk_tables: number;
  tmp_tables: number;
  first_seen: string | null;
  last_seen: string | null;
}

class ApiService {
  private api: AxiosInstance;

  constructor() {
    this.api = axios.create({
      baseURL: '/api',
      timeout: 30000,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // 请求拦截器
    this.api.interceptors.request.use(
      (config) => {
        // 可以在这里添加 token 等认证信息
        return config;
      },
      (error) => {
        return Promise.reject(error);
      }
    );

    // 响应拦截器
    this.api.interceptors.response.use(
      (response) => {
        return response.data;
      },
      (error) => {
        console.error('API Error:', error);
        return Promise.reject(error);
      }
    );
  }

  // 实例管理
  async getInstances(params?: { page?: number; pageSize?: number }): Promise<PageResponse<Instance>> {
    return this.api.get('/instances', { params });
  }

  async getInstance(id: string): Promise<Instance> {
    return this.api.get(`/instances/${id}`);
  }

  async createInstance(data: Partial<Instance>): Promise<Instance> {
    return this.api.post('/instances', data);
  }

  async updateInstance(id: string, data: Partial<Instance>): Promise<Instance> {
    return this.api.put(`/instances/${id}`, data);
  }

  async deleteInstance(id: string): Promise<void> {
    return this.api.delete(`/instances/${id}`);
  }

  // 告警管理
  async getIncidents(params?: { 
    page?: number; 
    pageSize?: number; 
    status?: string; 
    level?: string;
    instanceId?: string;
  }): Promise<PageResponse<Incident>> {
    return this.api.get('/incidents', { params });
  }

  async getIncident(id: string): Promise<Incident> {
    return this.api.get(`/incidents/${id}`);
  }

  async acknowledgeIncident(id: string): Promise<Incident> {
    return this.api.post(`/incidents/${id}/acknowledge`);
  }

  async resolveIncident(id: string, resolution: string): Promise<Incident> {
    return this.api.post(`/incidents/${id}/resolve`, { resolution });
  }

  async getIncidentGroups(params?: { instanceId?: string }): Promise<{ groups: IncidentGroup[]; total: number }> {
    return this.api.get('/incidents/groups', { params });
  }

  async getIncidentHistory(
    instanceId: string,
    title: string,
    firstAt?: string,
    lastAt?: string,
  ): Promise<{ items: Incident[]; total: number }> {
    return this.api.get('/incidents/history', { params: { instanceId, title, firstAt, lastAt } });
  }

  // 诊断报告
  async getDiagnosisReports(params?: { page?: number; pageSize?: number }): Promise<PageResponse<DiagnosisReport>> {
    return this.api.get('/diagnosis_reports', { params });
  }

  async getDiagnosisReport(id: string): Promise<DiagnosisReport> {
    return this.api.get(`/diagnosis_reports/${id}`);
  }

  async createDiagnosisReport(instanceId: string): Promise<DiagnosisReport> {
    return this.api.post('/diagnosis_reports', { instanceId });
  }

  // 执行计划
  async getExecutionPlans(params?: { page?: number; pageSize?: number; status?: string }): Promise<PageResponse<ExecutionPlan>> {
    return this.api.get('/execution_plans', { params });
  }

  async getExecutionPlan(id: string): Promise<ExecutionPlan> {
    return this.api.get(`/execution_plans/${id}`);
  }

  async approveExecutionPlan(id: string, approved: boolean, comment?: string): Promise<ExecutionPlan> {
    return this.api.post(`/execution_plans/${id}/approve`, { approved, comment });
  }

  async executePlan(id: string): Promise<ExecutionPlan> {
    return this.api.post(`/execution_plans/${id}/execute`);
  }

  // 知识库
  async getKnowledgeArticles(params?: { 
    page?: number; 
    pageSize?: number; 
    category?: string;
    search?: string;
  }): Promise<PageResponse<KnowledgeArticle>> {
    return this.api.get('/knowledge', { params });
  }

  async getKnowledgeArticle(id: string): Promise<KnowledgeArticle> {
    return this.api.get(`/knowledge/${id}`);
  }

  async searchKnowledge(query: string): Promise<KnowledgeArticle[]> {
    return this.api.get('/knowledge/search', { params: { q: query } });
  }

  async createKnowledgeArticle(data: Partial<KnowledgeArticle>): Promise<KnowledgeArticle> {
    return this.api.post('/knowledge', data);
  }

  async updateKnowledgeArticle(id: string, data: Partial<KnowledgeArticle>): Promise<KnowledgeArticle> {
    return this.api.put(`/knowledge/${id}`, data);
  }

  async deleteKnowledgeArticle(id: string): Promise<void> {
    return this.api.delete(`/knowledge/${id}`);
  }

  // 指标查询
  async getMetrics(params: {
    instance_id?: string;
    metric_type?: string;
    from?: string;
    to?: string;
    limit?: number;
  }): Promise<MetricRow[]> {
    return this.api.get('/metrics', { params });
  }

  // 每个实例每种指标的最新一条（用于 Dashboard）
  async getLatestMetrics(instance_id?: string): Promise<MetricRow[]> {
    return this.api.get('/metrics/latest', { params: instance_id ? { instance_id } : {} });
  }

  // 慢查询列表（专用表）
  async getSlowQueries(params: {
    instance_id?: string;
    from?: string;
    to?: string;
    min_query_time?: number;
    db_name?: string;
    limit?: number;
  }): Promise<SlowQueryRow[]> {
    return this.api.get('/slow_queries', { params });
  }

  // 慢查询统计摘要
  async getSlowQueryStats(params: {
    instance_id?: string;
    from?: string;
    to?: string;
  }): Promise<{ total: number; avg_query_time: number; max_query_time: number }> {
    return this.api.get('/slow_queries/stats', { params });
  }

  // Agent 探测 & 安装命令
  async probeAgent(params: {
    host: string;
    agent_port?: number;
    mysql_port?: number;
    mysql_user?: string;
    mysql_password?: string;
  }): Promise<{
    agent_ok: boolean;
    agent_version: string;
    mysql_ok: boolean;
    mysql_version: string;
    error: string;
  }> {
    return this.api.post('/agent/probe', params);
  }

  async getInstallCommand(params: {
    mysql_host?: string;
    mysql_port?: number;
    mysql_user?: string;
    mysql_password?: string;
    listen_port?: number;
    slow_log?: string;
    install_dir?: string;
  }): Promise<{
    command: string;
    pkg_url: string;
    install_dir: string;
    manage_commands: { label: string; cmd: string }[];
  }> {
    return this.api.get('/agent/install-command', { params });
  }

  // 实时会话
  async getSessions(instanceId: string): Promise<{ sessions: SessionRow[]; summary: SessionSummary }> {
    return this.api.get(`/instances/${instanceId}/sessions`);
  }

  async killSession(instanceId: string, sessionId: number, killType: 'query' | 'connection' = 'query'): Promise<{ ok: boolean; error?: string }> {
    return this.api.post(`/instances/${instanceId}/kill`, { session_id: sessionId, kill_type: killType });
  }

  // 空间分析
  async getSpaceAnalysis(instanceId: string): Promise<SpaceAnalysis> {
    return this.api.get(`/instances/${instanceId}/space`);
  }

  // 锁等待
  async getLocks(instanceId: string): Promise<{ locks: LockWaitRow[]; total: number }> {
    return this.api.get(`/instances/${instanceId}/locks`);
  }

  // 长事务
  async getLongTransactions(instanceId: string, minSeconds = 10): Promise<{ transactions: LongTrxRow[]; total: number; min_seconds: number }> {
    return this.api.get(`/instances/${instanceId}/long_trx`, { params: { min_seconds: minSeconds } });
  }

  // 按 incident_id 查询最新诊断报告
  async getDiagnosisReportByIncident(incidentId: string): Promise<DiagnosisReport | null> {
    return this.api.get(`/diagnosis_reports/by_incident/${incidentId}`)
      .then((r: any) => r as DiagnosisReport)
      .catch(() => null);
  }

  // 诊断详情（完整链路）
  async getDiagnosisReportDetail(id: number | string): Promise<DiagnosisDetail> {
    return this.api.get(`/diagnosis_reports/${id}/detail`);
  }

  // 执行计划状态（含 audit_logs）
  async getExecutionPlanStatus(planId: number | string): Promise<ExecutionPlanStatus> {
    return this.api.get(`/plans/${planId}/status`);
  }

  // 步骤级审批
  async approveExecutionStep(planId: number | string, stepIdx: number): Promise<void> {
    return this.api.post(`/plans/${planId}/steps/${stepIdx}/approve`);
  }

  async rejectExecutionStep(planId: number | string, stepIdx: number, reason?: string): Promise<void> {
    return this.api.post(`/plans/${planId}/steps/${stepIdx}/reject`, { reason });
  }
}

// ──────── Tool（Python 可执行工具）管理 ────────
export interface ToolMeta {
  name: string;
  version: string;
  category: string;          // perception | diagnosis | execution | evolution
  description: string;
  risk_level: string;        // low | medium | high | critical
  requires_approval: boolean;
  supports_rollback: boolean;
  tags: string[];
  total_executions: number;
  successful_executions: number;
  success_rate: number;
  review_needed: boolean;
}

const _toolsHttp = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
});
_toolsHttp.interceptors.response.use(r => r.data, e => Promise.reject(e));

export const toolsApi = {
  list: (): Promise<ToolMeta[]> => _toolsHttp.get('/tools'),
  get: (name: string): Promise<ToolMeta> => _toolsHttp.get(`/tools/${name}`),
};

// ──────── Skill（Markdown 诊断技能）管理 ────────
export interface SkillDoc {
  name: string;
  version: string;
  category: string;
  tags: string[];
  applicable_conditions: string[];
  related_tools: string[];
  body?: string;
  raw_content?: string;
  updated_at: string;
}

const _skillsHttp = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
});
_skillsHttp.interceptors.response.use(r => r.data, e => Promise.reject(e));

export const skillsApi = {
  list: (): Promise<SkillDoc[]> => _skillsHttp.get('/skills'),
  get: (name: string): Promise<SkillDoc> => _skillsHttp.get(`/skills/${name}`),
  create: (name: string, content: string): Promise<{ ok: boolean; name: string }> =>
    _skillsHttp.post('/skills', { name, content }),
  update: (name: string, content: string): Promise<{ ok: boolean; name: string }> =>
    _skillsHttp.put(`/skills/${name}`, { content }),
  delete: (name: string): Promise<{ ok: boolean }> =>
    _skillsHttp.delete(`/skills/${name}`),
};

// ──────── 诊断详情类型 ────────
export interface SkillMatched {
  name: string;
  displayName: string;
  applicableConditions: string[];
  relatedTools: string[];
  version: string;
}

export interface RagDocument {
  title: string;
  category: string;
  content: string;
}

export interface ReactChainItem {
  round: number;
  thought?: string;
  action: string;          // 'call_tool' | 'final_answer'
  tool?: string;
  params?: Record<string, unknown>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  observation?: any;
  status?: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  answer?: any;
}

export interface DiagnosisDetail {
  id: string;
  incidentId: string;
  skillMatched: SkillMatched | null;
  ragDocuments: RagDocument[];
  reactChain: ReactChainItem[];
  llmPrompt: string;
  llmResponse: string;
}

export interface ExecutionPlanStatus {
  id: string;
  status: string;
  risk_level: string;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  steps: { name: string; riskLevel?: string; risk_level?: string; description?: string; requiresApproval?: boolean; supportsRollback?: boolean }[];
  audit_logs: { tool_name: string; action: string; status: string; executed_at?: string }[];
}

export const apiService = new ApiService();
export default apiService;