"""AgentExecutor — 通用 ReAct 循环执行器（Thought → Action → Observe）"""
from __future__ import annotations
import json
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


def _extract_json(text: str) -> dict | None:
    """从 LLM 输出文本中提取第一个 JSON 对象（兼容 markdown 代码块和裸 JSON）"""
    # 先尝试直接解析
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            return obj[0]
    except json.JSONDecodeError:
        pass

    # 从 markdown 代码块提取
    code_block = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if code_block:
        try:
            return json.loads(code_block.group(1))
        except json.JSONDecodeError:
            pass

    # 提取第一个 {...} 块（贪婪匹配最外层大括号）
    brace_match = re.search(r"\{[\s\S]*\}", text)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    return None


@dataclass
class AgentExecutorResult:
    success: bool
    answer: dict                    # final_answer 的 JSON 内容
    tool_results: list              # 所有工具调用记录
    rounds: int
    error: str | None = None


class AgentExecutor:
    """
    通用 ReAct 循环执行器。
    每轮 LLM 输出 JSON：
      {"action":"call_tool","tool":"...","params":{...},"thought":"..."}
      {"action":"final_answer", ...诊断结论字段...}
    """

    def __init__(self, tool_registry, llm_router, max_rounds: int = 8):
        self._tools = tool_registry
        self._llm = llm_router
        self._max_rounds = max_rounds

    def run(
        self,
        system_prompt: str,
        user_message: str,
        allowed_tools: list[str],
        context: dict | None = None,
        task_type: str = "rca_reasoning",
    ) -> AgentExecutorResult:
        """
        执行 ReAct 循环，返回 final_answer 或超轮次失败结果。
        messages 格式兼容 OpenAI chat，每轮追加 assistant + user(observe) 消息。
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_message},
        ]
        tool_results: list[dict] = []
        consecutive_errors = 0  # 连续格式错误计数

        for round_n in range(self._max_rounds):
            try:
                # 不使用 json_object 强制模式，改为从文本中提取 JSON（更兼容各模型）
                raw = self._llm.complete(
                    messages,
                    task_type=task_type,
                )
            except Exception as e:
                logger.warning("AgentExecutor LLM 调用失败 round=%d: %s", round_n, e)
                break

            step = _extract_json(raw)

            if step is None:
                consecutive_errors += 1
                logger.warning(
                    "AgentExecutor 无法从输出中提取 JSON，连续错误=%d round=%d raw=%r",
                    consecutive_errors, round_n, raw[:200],
                )
                if consecutive_errors >= 2:
                    logger.warning("AgentExecutor 连续格式错误 %d 次，退出循环", consecutive_errors)
                    break
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": (
                    "你的上一次输出中没有找到有效的 JSON 对象。"
                    "请只输出一个 JSON 对象（call_tool 或 final_answer），不要有其他内容。"
                )})
                continue

            consecutive_errors = 0  # 成功解析后重置

            # 兼容 LLM 把动作名作为顶层 key 的格式：{"call_tool": ..., "params": ...}
            if "action" not in step:
                for alt in ("call_tool", "final_answer"):
                    if alt in step:
                        step = {"action": alt, **step}
                        break

            action = step.get("action")
            thought = step.get("thought", "")
            logger.debug("AgentExecutor round=%d action=%s thought=%s", round_n, action, thought[:100])

            if action == "call_tool":
                tool_name = step.get("tool", "")
                if tool_name not in allowed_tools:
                    observe = f"[DENIED] tool '{tool_name}' not in allowed list: {allowed_tools}"
                    logger.warning("AgentExecutor: tool '%s' not in whitelist", tool_name)
                else:
                    try:
                        result = self._tools.get(tool_name).execute(
                            step.get("params", {}), context or {}
                        )
                        # 用代码块包裹防止 LLM 把结果数据误解析为下一轮 JSON 响应
                        observe = "```json\n" + json.dumps(result.data, ensure_ascii=False, default=str)[:2900] + "\n```"
                        tool_results.append({
                            "tool": tool_name,
                            "params": step.get("params", {}),
                            "result": result.data,
                            "status": result.status,
                        })
                    except Exception as e:
                        observe = f"[ERROR] {e}"
                        logger.warning("AgentExecutor tool '%s' 执行异常: %s", tool_name, e)

                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user",      "content": (
                    f"[Observe] 工具执行结果如下：\n{observe}\n\n"
                    "请根据以上结果继续分析。"
                    "若需要更多信息请继续调用工具（输出 call_tool JSON），"
                    "若已收集足够证据请输出 final_answer JSON。"
                    "只输出一个 JSON 对象，不要有其他文字。"
                )})

            elif action == "final_answer":
                return AgentExecutorResult(
                    success=True,
                    answer=step,
                    tool_results=tool_results,
                    rounds=round_n + 1,
                )
            else:
                logger.warning("AgentExecutor 未知 action='%s'，退出循环", action)
                break

        return AgentExecutorResult(
            success=False,
            answer={},
            tool_results=tool_results,
            rounds=self._max_rounds,
            error="max_rounds exceeded or parse error",
        )
