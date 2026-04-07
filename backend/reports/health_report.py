"""健康报告生成器 - 支持定时生成和手动触发"""
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from jinja2 import Environment, FileSystemLoader

from models import db as db_mod

logger = logging.getLogger(__name__)


class HealthReportGenerator:
    """实例健康报告生成器"""
    
    def __init__(self, template_path: str, output_path: str):
        self.template_path = Path(template_path)
        self.output_path = Path(output_path)
        self.output_path.mkdir(parents=True, exist_ok=True)
        
        # 初始化 Jinja2 环境
        self.env = Environment(
            loader=FileSystemLoader(str(self.template_path.parent)),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.template = self.env.get_template(self.template_path.name)

    def generate_report(self, instance_id: str, days: int = 7) -> dict:
        """生成单个实例的健康报告
        
        Args:
            instance_id: 实例 ID
            days: 报告周期（天数），默认 7 天
        
        Returns:
            报告字典（包含报告路径和元数据）
        """
        # 获取实例信息
        instance = db_mod.fetchone(
            "SELECT id, name, health_score FROM instances WHERE id=?",
            (instance_id,)
        )
        if not instance:
            raise ValueError(f"实例 {instance_id} 不存在")
        
        # 计算时间范围
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        # 收集指标数据
        metrics_summary = self._collect_metrics(instance_id, start_date, end_date)
        
        # 收集告警统计
        incident_stats = self._collect_incidents(instance_id, start_date, end_date)
        
        # 生成诊断建议
        suggestions = self._generate_suggestions(instance, metrics_summary, incident_stats)
        
        # 渲染模板
        report_data = {
            "instance_name": instance["name"],
            "instance_id": instance_id,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "health_score": instance["health_score"],
            "metrics_summary": metrics_summary,
            "total_incidents": incident_stats["total"],
            "resolved_incidents": incident_stats["resolved"],
            "open_incidents": incident_stats["open"],
            "suggestions": suggestions,
        }
        
        rendered = self.template.render(**report_data)
        
        # 保存报告
        report_filename = f"health_report_{instance_id}_{start_date.strftime('%Y%m%d')}.md"
        report_path = self.output_path / report_filename
        report_path.write_text(rendered, encoding="utf-8")
        
        # 记录到数据库
        report_id = db_mod.execute(
            "INSERT INTO health_reports(instance_id,report_path,start_date,end_date,health_score,generated_at) VALUES(?,?,?,?,?,?)",
            (instance_id, str(report_path), start_date.isoformat(), end_date.isoformat(),
             instance["health_score"], self._now()),
        )
        
        logger.info("生成健康报告 instance_id=%s, path=%s", instance_id, report_path)
        
        return {
            "id": report_id,
            "instance_id": instance_id,
            "path": str(report_path),
            "period": f"{start_date.strftime('%Y-%m-%d')} ~ {end_date.strftime('%Y-%m-%d')}",
        }

    def _collect_metrics(self, instance_id: str, start_date: datetime, end_date: datetime) -> list[dict]:
        """收集实例指标数据"""
        query = """
            SELECT metric_type, 
                   AVG(metric_value) as avg_value,
                   MAX(metric_value) as max_value,
                   COUNT(*) as count
            FROM metrics 
            WHERE instance_id = ? AND collected_at BETWEEN ? AND ?
            GROUP BY metric_type
        """
        rows = db_mod.fetchall(query, (instance_id, start_date.isoformat(), end_date.isoformat()))
        
        result = []
        for row in rows:
            status = "normal"
            # 简单阈值判断（可扩展）
            if row["metric_type"] == "cpu_pct" and row["avg_value"] > 80:
                status = "warning"
            elif row["metric_type"] == "mem_pct" and row["avg_value"] > 85:
                status = "warning"
            elif row["metric_type"] == "slow_queries" and row["avg_value"] > 10:
                status = "warning"
            
            result.append({
                "metric_type": row["metric_type"],
                "avg_value": round(row["avg_value"], 2),
                "max_value": round(row["max_value"], 2),
                "status": status,
            })
        
        return result

    def _collect_incidents(self, instance_id: str, start_date: datetime, end_date: datetime) -> dict:
        """收集告警统计"""
        # 总告警数
        total = db_mod.fetchone(
            "SELECT COUNT(*) as count FROM incidents WHERE instance_id=? AND created_at BETWEEN ? AND ?",
            (instance_id, start_date.isoformat(), end_date.isoformat())
        )["count"]
        
        # 已解决
        resolved = db_mod.fetchone(
            "SELECT COUNT(*) as count FROM incidents WHERE instance_id=? AND status='resolved' AND resolved_at BETWEEN ? AND ?",
            (instance_id, start_date.isoformat(), end_date.isoformat())
        )["count"]
        
        # 未解决（当前仍 open）
        open_count = db_mod.fetchone(
            "SELECT COUNT(*) as count FROM incidents WHERE instance_id=? AND status='open'",
            (instance_id,)
        )["count"]
        
        return {"total": total, "resolved": resolved, "open": open_count}

    def _generate_suggestions(self, instance: dict, metrics: list, incidents: dict) -> list[str]:
        """生成诊断建议"""
        suggestions = []
        
        # 基于健康分数
        if instance["health_score"] < 60:
            suggestions.append("实例健康评分较低，建议进行全面检查和优化")
        elif instance["health_score"] < 80:
            suggestions.append("实例健康评分中等，建议关注关键指标变化")
        
        # 基于指标
        for m in metrics:
            if m["status"] == "warning":
                suggestions.append(f"关注 {m['metric_type']} 指标，平均值 {m['avg_value']} 超过正常范围")
        
        # 基于告警
        if incidents["open"] > 0:
            suggestions.append(f"有 {incidents['open']} 个未解决的告警，请优先处理")
        
        # 默认建议
        if not suggestions:
            suggestions.append("实例运行状态良好，建议继续保持监控")
        
        return suggestions

    def _now(self) -> str:
        return datetime.now().isoformat()

    def generate_all_reports(self, days: int = 7) -> list[dict]:
        """为所有活跃实例生成健康报告"""
        instances = db_mod.fetchall(
            "SELECT id FROM instances WHERE status='active'"
        )
        reports = []
        for inst in instances:
            try:
                report = self.generate_report(inst["id"], days)
                reports.append(report)
            except Exception as e:
                logger.exception("生成报告失败 instance_id=%s: %s", inst["id"], e)
        return reports


# 全局实例
_generator: HealthReportGenerator | None = None


def get_generator() -> HealthReportGenerator:
    global _generator
    if _generator is None:
        from config import get_config
        config = get_config()
        template_path = Path(__file__).parent.parent / "llm" / "prompts" / "health_report.j2"
        output_path = Path(config.data_path) / "reports"
        _generator = HealthReportGenerator(template_path, output_path)
    return _generator