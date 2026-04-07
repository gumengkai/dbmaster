"""Flask 入口 + Blueprint 注册 + 系统初始化"""
import sys
import os
import logging
from flask import Flask
from flask_cors import CORS

# 确保 backend/ 在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import get_config
from models.db import init_db
import pymysql
from models.chroma import init_chroma
from core.event_bus import get_event_bus
from core.agent_manager import AgentManager
from core.scheduler import add_job, start_scheduler
from tools.registry import get_registry
from llm.router import LLMRouter

logger = logging.getLogger(__name__)


def create_app(config_path: str | None = None, skip_agents: bool = False) -> Flask:
    """Flask 应用工厂"""
    config = get_config(config_path)

    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.secret_key
    CORS(app)

    # 初始化数据层（先确保 MySQL 数据库存在，再建表）
    _ensure_mysql_database(config.mysql_config)
    init_db(config.mysql_config)
    init_chroma(config.chroma_path)

    # Tool 注册
    registry = get_registry()
    registry.discover_and_load()

    # Skill MD 文件同步到 DB
    try:
        from skills.doc_manager import get_skill_doc_manager
        skill_doc_mgr = get_skill_doc_manager()
        skill_doc_mgr.sync_files_to_db()
    except Exception as e:
        logger.warning("Skill MD 同步失败（可能 DB 未初始化）: %s", e)

    # 注册 API Blueprints
    from api.instances import bp as instances_bp
    from api.metrics import bp as metrics_bp
    from api.incidents import bp as incidents_bp
    from api.diagnose import bp as diagnose_bp, bp_reports as diagnosis_reports_bp
    from api.execute import bp as execute_bp, bp_plans as execution_plans_bp
    from api.knowledge import bp as knowledge_bp
    from api.tools import bp as tools_bp
    from api.skills import bp as skills_bp
    from api.audit import bp as audit_bp
    from api.ws import bp as ws_bp, init_ws
    from api.reports import bp as reports_bp
    from api.agent import bp as agent_bp
    from api.slow_queries import bp as slow_queries_bp

    app.register_blueprint(instances_bp)
    app.register_blueprint(metrics_bp)
    app.register_blueprint(incidents_bp)
    app.register_blueprint(diagnose_bp)
    app.register_blueprint(diagnosis_reports_bp)
    app.register_blueprint(execute_bp)
    app.register_blueprint(execution_plans_bp)
    app.register_blueprint(knowledge_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(skills_bp)
    app.register_blueprint(audit_bp)
    app.register_blueprint(ws_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(slow_queries_bp)
    init_ws(app)

    # 提供 Agent 安装包下载（打包 Go 二进制 + install.sh + 配置模板）
    _agent_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "collection_agent")
    _go_dir = os.path.join(_agent_dir, "go_agent")

    @app.route("/static/dbmaster-agent.tar.gz")
    def download_agent_package():
        import tarfile
        import io
        from flask import Response

        buf = io.BytesIO()
        # 只包含必要文件：install.sh + Go 二进制（两个架构）+ 配置模板
        include_files = [
            ("install.sh", os.path.join(_agent_dir, "install.sh")),
            ("agent_config.yml.example", os.path.join(_agent_dir, "agent_config.yml")),
            ("dbmaster-agent-linux-amd64", os.path.join(_go_dir, "dbmaster-agent-linux-amd64")),
            ("dbmaster-agent-linux-arm64", os.path.join(_go_dir, "dbmaster-agent-linux-arm64")),
        ]
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for arcname_rel, fpath in include_files:
                if os.path.isfile(fpath):
                    tar.add(fpath, arcname=os.path.join("dbmaster-agent", arcname_rel))
        buf.seek(0)
        return Response(
            buf.read(),
            mimetype="application/gzip",
            headers={"Content-Disposition": "attachment; filename=dbmaster-agent.tar.gz"},
        )

    @app.route("/static/dbmaster-agent-linux-amd64")
    def download_binary_amd64():
        from flask import Response, send_file
        fpath = os.path.join(_go_dir, "dbmaster-agent-linux-amd64")
        return send_file(fpath, as_attachment=True, download_name="dbmaster-agent")

    @app.route("/static/dbmaster-agent-linux-arm64")
    def download_binary_arm64():
        from flask import Response, send_file
        fpath = os.path.join(_go_dir, "dbmaster-agent-linux-arm64")
        return send_file(fpath, as_attachment=True, download_name="dbmaster-agent")

    # 健康检查
    @app.route("/api/health")
    def health():
        return {"status": "ok", "tools": len(registry.list_all())}

    if not skip_agents:
        # 初始化 Agent 层
        bus = get_event_bus()
        llm_router = LLMRouter(config)
        manager = AgentManager(bus, registry, config)
        manager.start_all(llm_router)
        app.extensions["agent_manager"] = manager

        # 定时异常检测
        def _run_detection():
            with app.app_context():
                manager.perception.run_anomaly_detection()

        add_job(_run_detection, config.check_interval_seconds, "anomaly_detection")

        # 定时生成健康报告（每周一次）
        def _generate_weekly_reports():
            with app.app_context():
                try:
                    from reports.health_report import get_generator
                    generator = get_generator()
                    generator.generate_all_reports(days=7)
                    logger.info("周报生成完成")
                except Exception as e:
                    logger.exception("周报生成失败：%s", e)

        add_job(_generate_weekly_reports, 604800, "weekly_health_report")

        # 恢复所有 active 实例的指标拉取任务
        _restore_pull_jobs(app)

        start_scheduler()

    return app


def _ensure_mysql_database(cfg: dict) -> None:
    """确保 DBMaster 数据库存在（不存在则创建）"""
    try:
        conn = pymysql.connect(
            host=cfg["host"], port=cfg["port"],
            user=cfg["user"], password=cfg["password"],
            charset="utf8mb4", connect_timeout=10,
        )
        with conn.cursor() as cur:
            db_name = cfg.get("db", "dbmaster")
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()
        conn.close()
        logger.info("MySQL 数据库 `%s` 已就绪", cfg.get("db"))
    except Exception as e:
        logger.error("创建 MySQL 数据库失败: %s", e)
        raise


def _restore_pull_jobs(app: Flask) -> None:
    """应用启动时，为所有 active 实例恢复定时拉取任务"""
    try:
        from models import db as db_mod
        from core.scheduler import add_job
        from core.collector import pull_instance_metrics

        rows = db_mod.fetchall("SELECT id FROM instances WHERE status='active'")
        for row in rows:
            inst_id = row["id"]

            def _make_pull(iid):
                def _pull():
                    with app.app_context():
                        pull_instance_metrics(iid)
                return _pull

            add_job(_make_pull(inst_id), 30, f"collect_{inst_id}")
            logger.info("已恢复实例 %s 的指标拉取任务", inst_id)
    except Exception as e:
        logger.warning("恢复拉取任务失败: %s", e)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    config = get_config()
    app = create_app()
    app.run(host=config.host, port=config.port, debug=config.debug)
