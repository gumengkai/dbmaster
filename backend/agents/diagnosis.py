"""DiagnosisAgent — RCA + ReAct + Skill MD + LLM 推理 + 报告生成"""
import uuid
import json
import logging
from datetime import datetime

from agents.base_agent import BaseAgent, AgentTask, AgentTaskResult
from core.event_bus import EventBus
from models import db as db_mod

logger = logging.getLogger(__name__)


class DiagnosisContext:
    """维护诊断会话的 skill 调用步骤 + 检索知识，支持 token_budget 压缩"""

    def __init__(self, incident_id: str, instance_id: str):
        self.incident_id = incident_id
        self.instance_id = instance_id
        self.steps: list[dict] = []
        self.retrieved_knowledge: list[str] = []

    def add_step(self, skill_name: str, result: dict) -> None:
        self.steps.append({"skill": skill_name, "result": result})

    def to_llm_context(self, token_budget: int = 4000) -> str:
        """将诊断上下文压缩为 LLM 可用的文本（保留首尾，中间压缩为摘要）"""
        lines = [f"实例ID: {self.instance_id}", f"告警ID: {self.incident_id}", ""]

        if self.retrieved_knowledge:
            lines.append("=== 相关历史案例 ===")
            for k in self.retrieved_knowledge[:3]:
                lines.append(k)
            lines.append("")

        lines.append("=== 诊断步骤 ===")
        if len(self.steps) <= 4:
            for s in self.steps:
                lines.append(f"[{s['skill']}]: {json.dumps(s['result'], ensure_ascii=False, default=str)[:500]}")
        else:
            # 保留首尾，中间压缩
            for s in self.steps[:2]:
                lines.append(f"[{s['skill']}]: {json.dumps(s['result'], ensure_ascii=False, default=str)[:300]}")
            lines.append(f"... (中间 {len(self.steps)-4} 步已省略) ...")
            for s in self.steps[-2:]:
                lines.append(f"[{s['skill']}]: {json.dumps(s['result'], ensure_ascii=False, default=str)[:300]}")

        return "\n".join(lines)


class DiagnosisAgent(BaseAgent):
    agent_id = "diagnosis_agent"

    def __init__(self, event_bus: EventBus, tool_registry, config, llm_router=None):
        self._config = config
        super().__init__(event_bus, tool_registry, llm_router)
        # 延迟加载 SkillDocManager，避免启动时 DB 未就绪
        self._skill_manager = None

    def subscribed_events(self) -> list[str]:
        return ["DIAGNOSE_INCIDENT"]

    def handle_task(self, task: AgentTask) -> AgentTaskResult:
        if task.task_type == "DIAGNOSE_INCIDENT":
            return self._diagnose(task)
        return AgentTaskResult(status="failure", error=f"未知任务类型 {task.task_type}")

    def _get_skill_manager(self):
        if self._skill_manager is None:
            from skills.doc_manager import get_skill_doc_manager
            self._skill_manager = get_skill_doc_manager()
        return self._skill_manager

    def _diagnose(self, task: AgentTask) -> AgentTaskResult:
        incident_id = task.payload.get("incident_id")
        instance_id_hint = task.payload.get("instance_id")

        if not incident_id:
            if not instance_id_hint:
                return AgentTaskResult(status="failure", error="缺少 incident_id 和 instance_id")
            # 没有 incident_id：自动创建一条手动诊断 incident
            incident_id = str(uuid.uuid4())
            now = self._now()
            db_mod.execute(
                "INSERT INTO incidents(id,instance_id,title,description,severity,status,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (incident_id, instance_id_hint, "手动触发诊断", "由 API 手动触发的诊断请求",
                 "low", "diagnosing", now, now),
            )
            logger.info("DiagnosisAgent: 已为实例 %s 创建手动 incident %s", instance_id_hint, incident_id)

        incident = db_mod.fetchone("SELECT * FROM incidents WHERE id=?", (incident_id,))
        if not incident:
            return AgentTaskResult(status="failure", error=f"告警 {incident_id} 不存在")

        instance_id = incident["instance_id"]

        # 更新 incident 状态为 diagnosing
        db_mod.execute(
            "UPDATE incidents SET status='diagnosing', updated_at=? WHERE id=?",
            (self._now(), incident_id),
        )

        # 1. 匹配 Skill MD
        skill_doc = None
        try:
            mgr = self._get_skill_manager()
            matched = mgr.match_by_incident(incident["title"], incident.get("description", ""))
            skill_doc = matched[0] if matched else None
            if skill_doc:
                logger.info("DiagnosisAgent: 匹配到 Skill '%s'", skill_doc.name)
        except Exception as e:
            logger.warning("Skill MD 匹配失败: %s", e)

        # 2. 如有 Skill 且已注入 LLM → ReAct 循环
        if skill_doc and self._executor:
            return self._diagnose_react(task, incident, skill_doc)

        # 3. Fallback：原有逻辑
        if not skill_doc:
            logger.info("DiagnosisAgent: 未匹配到 Skill MD，使用 fallback 路径")
        if not self._executor:
            logger.warning("DiagnosisAgent: AgentExecutor 未初始化（llm_router=%s, registry=%s），使用 fallback 路径",
                           self._llm_router is not None, self._registry is not None)
        return self._diagnose_fallback(task, incident)

    def _diagnose_react(self, task: AgentTask, incident: dict, skill_doc) -> AgentTaskResult:
        """基于 ReAct 循环 + Skill MD 的诊断主流程"""
        from llm.prompts import render_template

        incident_id = incident["id"]
        instance_id = incident["instance_id"]

        # RAG 检索历史案例
        rag_knowledge = ""
        try:
            kr = self.call_tool("knowledge_retrieval", {
                "query": incident["title"],
                "collection": "knowledge_base",
                "n_results": 3,
            })
            if hasattr(kr, "data") and kr.data.get("documents"):
                rag_knowledge = "\n".join(kr.data["documents"][:3])
        except Exception as e:
            logger.warning("知识检索失败: %s", e)

        # 构建 available_tools 描述列表
        allowed_tools = skill_doc.related_tools
        tool_descriptions = self._tool_descriptions(allowed_tools)

        # 渲染 system prompt
        system_prompt = render_template("rca_analysis_v2.j2", {
            "incident_title": incident["title"],
            "incident_description": incident.get("description", ""),
            "instance_id": instance_id,
            "skill_doc_body": skill_doc.body,
            "available_tools": tool_descriptions,
            "rag_knowledge": rag_knowledge,
            "max_rounds": 6,
        })

        user_message = (
            f"告警：{incident['title']}\n"
            f"描述：{incident.get('description', '')}\n"
            f"实例ID：{instance_id}"
        )

        # 执行 ReAct 循环
        exec_result = self.run_react(
            system_prompt=system_prompt,
            user_message=user_message,
            allowed_tools=allowed_tools,
            context={"instance_id": instance_id},
            task_type="rca_reasoning",
        )

        if not exec_result.success:
            logger.warning("ReAct 循环失败 (%s)，回退到 fallback", exec_result.error)
            # 把 ReAct 执行过的步骤和错误信息保存进 llm_response，供 fallback 路径写入报告
            partial_response = json.dumps({
                "react_rounds": [
                    {
                        "round": i + 1,
                        "action": "call_tool",
                        "tool": tr["tool"],
                        "params": tr.get("params", {}),
                        "observation": tr.get("result", {}),
                        "status": tr.get("status", "success"),
                    }
                    for i, tr in enumerate(exec_result.tool_results)
                ],
                "error": str(exec_result.error),
            }, ensure_ascii=False, default=str)
            return self._diagnose_fallback(task, incident, react_error_response=partial_response)

        # 解析 final_answer
        answer = exec_result.answer
        root_cause = answer.get("root_cause", f"告警 {incident['title']} 的根因分析")
        suggestions = answer.get("suggestions", [
            {"action": "检查慢查询日志", "tool": "slow_query_analyzer", "risk": "low"}
        ])
        confidence = float(answer.get("confidence", 0.7))

        # 组装 evidence（包含 tool_results 摘要）
        evidence_steps = [
            {"skill": tr["tool"], "result": tr["result"]}
            for tr in exec_result.tool_results
        ]

        # 构建 llm_response（ReAct 完整记录，供详情页展示）
        react_rounds_list = [
            {
                "round": i + 1,
                "thought": "",
                "action": "call_tool",
                "tool": tr["tool"],
                "params": tr.get("params", {}),
                "observation": tr.get("result", {}),
                "status": tr.get("status", "success"),
            }
            for i, tr in enumerate(exec_result.tool_results)
        ]
        # 追加最终答案轮次
        react_rounds_list.append({
            "round": len(react_rounds_list) + 1,
            "action": "final_answer",
            "answer": answer,
        })
        llm_response = json.dumps({
            "react_rounds": react_rounds_list,
            "final_answer": answer,
        }, ensure_ascii=False, default=str)

        return self._save_and_publish(
            task, incident, root_cause, suggestions, confidence,
            evidence_steps, system_prompt, llm_response
        )

    def _diagnose_fallback(self, task: AgentTask, incident: dict,
                           react_error_response: str | None = None) -> AgentTaskResult:
        """原有诊断逻辑：固定 Skill 收集 + 一次性 LLM 调用（兜底）"""
        incident_id = incident["id"]
        instance_id = incident["instance_id"]
        ctx = DiagnosisContext(incident_id, instance_id)

        # 收集证据
        for skill_name in self._select_evidence_skills(incident):
            try:
                result = self.call_tool(skill_name, {"instance_id": instance_id})
                ctx.add_step(skill_name, result.data if hasattr(result, "data") else result)
            except Exception as e:
                logger.warning("证据收集 tool %s 失败: %s", skill_name, e)
                ctx.add_step(skill_name, {"error": str(e)})

        try:
            kr = self.call_tool("knowledge_retrieval", {
                "query": incident["title"],
                "collection": "knowledge_base",
                "n_results": 3,
            })
            if hasattr(kr, "data"):
                ctx.retrieved_knowledge = kr.data.get("documents", [])
        except Exception as e:
            logger.warning("知识检索失败: %s", e)

        root_cause, suggestions, confidence, prompt_text, llm_response = self._run_llm_rca(incident, ctx)

        # 若 ReAct 阶段有部分执行记录，拼接到最终 llm_response 中一并展示
        if react_error_response:
            combined = {
                "react_phase": json.loads(react_error_response),
                "fallback_response": llm_response,
            }
            llm_response = json.dumps(combined, ensure_ascii=False, default=str)

        return self._save_and_publish(
            task, incident, root_cause, suggestions, confidence,
            ctx.steps, prompt_text, llm_response
        )

    def _save_and_publish(
        self, task: AgentTask, incident: dict,
        root_cause: str, suggestions: list, confidence: float,
        evidence_steps: list, prompt_text: str, llm_response: str
    ) -> AgentTaskResult:
        """持久化诊断报告 + 生成执行计划 + 发布事件"""
        incident_id = incident["id"]
        instance_id = incident["instance_id"]

        # 规范化 suggestions 中的 tool → skill 字段（向后兼容）
        for s in suggestions:
            if "tool" in s and "skill" not in s:
                s["skill"] = s["tool"]

        report_id = str(uuid.uuid4())
        db_mod.execute(
            "INSERT INTO diagnosis_reports(id,incident_id,instance_id,root_cause,evidence,suggestions,"
            "confidence,llm_prompt,llm_response,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (report_id, incident_id, instance_id, root_cause,
             json.dumps(evidence_steps, ensure_ascii=False),
             json.dumps(suggestions, ensure_ascii=False),
             confidence, prompt_text, llm_response, self._now()),
        )

        plan_id = self._create_execution_plan(incident_id, instance_id, report_id, suggestions)

        db_mod.execute(
            "UPDATE incidents SET status='open', updated_at=? WHERE id=?",
            (self._now(), incident_id),
        )

        plan = db_mod.fetchone("SELECT risk_level, steps FROM execution_plans WHERE id=?", (plan_id,))
        risk_level = plan["risk_level"] if plan else "low"
        # 判断是否所有步骤都不需要审批
        steps_data = json.loads(plan["steps"]) if plan and plan.get("steps") else []
        needs_any_approval = any(s.get("requires_approval", False) for s in steps_data)

        if needs_any_approval:
            # 含需审批步骤：进入审批流
            self.publish_event("APPROVAL_REQUIRED", {
                "incident_id": incident_id,
                "report_id": report_id,
                "plan_id": plan_id,
                "instance_id": instance_id,
                "risk_level": risk_level,
            }, correlation_id=task.correlation_id)
        else:
            # 全部为只读/低风险步骤：自动批准并直接执行
            db_mod.execute(
                "UPDATE execution_plans SET status='approved', updated_at=? WHERE id=?",
                (self._now(), plan_id),
            )
            self.publish_event("EXECUTE_PLAN", {
                "incident_id": incident_id,
                "plan_id": plan_id,
                "instance_id": instance_id,
            }, correlation_id=task.correlation_id)

        return AgentTaskResult(
            status="success",
            data={"report_id": report_id, "plan_id": plan_id, "root_cause": root_cause},
            task_type="DIAGNOSE_INCIDENT",
        )

    def _tool_descriptions(self, tool_names: list[str]) -> list[dict]:
        """构建工具描述列表，供 Prompt 使用"""
        descriptions = []
        if self._registry is None:
            return descriptions
        for name in tool_names:
            try:
                meta = self._registry.get(name).meta
                descriptions.append({
                    "name": meta.name,
                    "description": meta.description or name,
                    "params_hint": f"instance_id (required), category={meta.category}",
                })
            except Exception:
                descriptions.append({"name": name, "description": name, "params_hint": ""})
        return descriptions

    def _select_evidence_skills(self, incident: dict) -> list[str]:
        """根据告警标题选择证据收集 Tool（fallback 用）"""
        title = incident.get("title", "").lower()
        skills = []
        if "慢查询" in title or "slow" in title:
            skills.extend(["slow_query_analyzer", "index_usage_checker"])
        if "锁" in title or "lock" in title:
            skills.extend(["lock_wait_detector"])
        if "cpu" in title:
            skills.extend(["slow_query_analyzer"])
        if "内存" in title or "memory" in title:
            skills.extend(["connection_pool_analyzer"])
        if "连接" in title or "connection" in title:
            skills.extend(["connection_pool_analyzer"])
        if not skills:
            skills = ["slow_query_analyzer", "connection_pool_analyzer"]
        return list(dict.fromkeys(skills))

    def _run_llm_rca(self, incident: dict, ctx: DiagnosisContext):
        """调用 LLM 进行根因分析，返回 (root_cause, suggestions, confidence, prompt, response)"""
        from llm.prompts import render_template

        prompt = render_template("rca_analysis.j2", {
            "incident_title": incident["title"],
            "incident_description": incident.get("description", ""),
            "context": ctx.to_llm_context(),
        })

        llm_response = ""
        root_cause = f"根据{incident['title']}的指标异常，初步判断为资源竞争或配置问题"
        suggestions = [{"action": "检查慢查询日志", "skill": "slow_query_analyzer", "risk": "low"}]
        confidence = 0.6

        if self._llm_router:
            try:
                resp = self._llm_router.complete(
                    messages=[{"role": "user", "content": prompt}],
                    task_type="rca_reasoning",
                    response_format={"type": "json_object"},
                )
                llm_response = resp
                parsed = json.loads(resp)
                root_cause = parsed.get("root_cause", root_cause)
                suggestions = parsed.get("suggestions", suggestions)
                confidence = float(parsed.get("confidence", confidence))
            except Exception as e:
                logger.warning("LLM RCA 调用失败，使用默认分析: %s", e)
                llm_response = f"[ERROR] {type(e).__name__}: {e}"

        return root_cause, suggestions, confidence, prompt, llm_response

    @staticmethod
    def _build_step_command(skill_name: str, params: dict) -> str:
        """根据工具名和参数预生成可读的执行命令（供 DBA 审批时查看）"""
        if skill_name == "create_index":
            db = params.get("db_name") or params.get("db", "")
            table = params.get("table_name") or params.get("table", "")
            columns = params.get("columns", "")
            # 归一化 columns：列表 → 逗号分隔字符串
            if isinstance(columns, list):
                columns = ", ".join(str(c).strip("`") for c in columns)
            columns = str(columns).strip()
            index_name = params.get("index_name", "")
            if not index_name and table and columns:
                col_part = columns.split(",")[0].strip().strip("`")
                index_name = f"idx_{table}_{col_part}"
            if db and table and columns:
                return (
                    f"CREATE INDEX `{index_name}` ON `{db}`.`{table}`({columns})"
                    " ALGORITHM=INPLACE, LOCK=NONE"
                )
            elif table and columns:
                return f"CREATE INDEX `{index_name}` ON `{table}`({columns}) ALGORITHM=INPLACE, LOCK=NONE"
        elif skill_name == "kill_blocking_query":
            thread_id = params.get("thread_id") or params.get("trx_id") or params.get("processlist_id")
            if thread_id:
                return f"KILL QUERY {thread_id}"
            return "KILL QUERY <thread_id>"
        elif skill_name == "adjust_buffer_pool":
            new_size = params.get("new_size_bytes") or params.get("new_size")
            if new_size:
                size_gb = int(new_size) // (1024 ** 3)
                size_mb = int(new_size) // (1024 ** 2)
                readable = f"{size_gb}G" if size_gb >= 1 else f"{size_mb}M"
                return f"SET GLOBAL innodb_buffer_pool_size = {new_size};  -- {readable}"
            return "SET GLOBAL innodb_buffer_pool_size = <new_size_bytes>"
        elif skill_name == "flush_logs":
            log_type = params.get("log_type", "BINARY").upper()
            return f"FLUSH {log_type} LOGS"
        elif skill_name == "optimize_query":
            sql_text = params.get("sql_text") or params.get("query", "")
            if sql_text:
                preview = sql_text[:200] + ("..." if len(sql_text) > 200 else "")
                return f"EXPLAIN {preview}"
            return "EXPLAIN <target_sql>"
        return ""

    @staticmethod
    def _build_step_rollback(skill_name: str, params: dict) -> str:
        """根据工具名和参数预生成回滚命令"""
        if skill_name == "create_index":
            db = params.get("db_name") or params.get("db", "")
            table = params.get("table_name") or params.get("table", "")
            columns = params.get("columns", "")
            index_name = params.get("index_name", "")
            if not index_name and table and columns:
                col_part = columns.split(",")[0].strip().strip("`")
                index_name = f"idx_{table}_{col_part}"
            if db and table and index_name:
                return f"DROP INDEX `{index_name}` ON `{db}`.`{table}`"
            elif table and index_name:
                return f"DROP INDEX `{index_name}` ON `{table}`"
        elif skill_name == "adjust_buffer_pool":
            current_size = params.get("current_size_bytes") or params.get("current_size")
            if current_size:
                return f"SET GLOBAL innodb_buffer_pool_size = {current_size};  -- 恢复原值"
            return "SET GLOBAL innodb_buffer_pool_size = <original_size>"
        return ""

    def _create_execution_plan(self, incident_id: str, instance_id: str,
                               report_id: str, suggestions: list) -> str:
        """根据诊断建议生成执行计划"""
        steps = []
        risk_level = "low"
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        # 合法工具名集合（与 tools/execution/ 保持一致）
        _valid_tools = {
            "kill_blocking_query", "optimize_query", "create_index",
            "adjust_buffer_pool", "flush_logs",
        }
        # 常见 LLM 幻觉名称 → 真实工具名映射
        _tool_aliases = {
            "add_index": "create_index",
            "create_indexes": "create_index",
            "index_create": "create_index",
            "procedure_optimization": "optimize_query",
            "query_optimization": "optimize_query",
            "sql_optimize": "optimize_query",
            "drop_index": "optimize_query",
            "kill_query": "kill_blocking_query",
            "kill_session": "kill_blocking_query",
            "buffer_pool_adjust": "adjust_buffer_pool",
            "innodb_buffer_pool": "adjust_buffer_pool",
        }
        # 只读/分析类工具：不涉及数据库变更，直接从执行计划中排除
        _readonly_tools = {"optimize_query"}

        for s in suggestions:
            skill_name = s.get("skill") or s.get("tool", "optimize_query")
            # 如果工具名不合法，尝试别名映射；最终兜底为 optimize_query
            if skill_name not in _valid_tools:
                skill_name = _tool_aliases.get(skill_name, "optimize_query")
            # 只读工具不加入执行计划
            if skill_name in _readonly_tools:
                continue
            step_risk = s.get("risk", "low")
            needs_approval = True
            step_params = s.get("params", {})
            steps.append({
                "skill_name": skill_name,
                "params": step_params,
                "description": s.get("action", ""),
                "command": self._build_step_command(skill_name, step_params),
                "rollback": self._build_step_rollback(skill_name, step_params),
                "risk_level": step_risk,
                "requires_approval": needs_approval,
                "supports_rollback": s.get("supports_rollback", False),
            })
            if risk_order.get(step_risk, 0) > risk_order.get(risk_level, 0):
                risk_level = step_risk

        plan_id = str(uuid.uuid4())
        now = self._now()
        db_mod.execute(
            "INSERT INTO execution_plans(id,incident_id,diagnosis_id,instance_id,steps,risk_level,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (plan_id, incident_id, report_id, instance_id,
             json.dumps(steps, ensure_ascii=False), risk_level, "pending", now, now),
        )
        return plan_id

    def _now(self) -> str:
        return datetime.utcnow().isoformat()
