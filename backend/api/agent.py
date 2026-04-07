"""Blueprint: /api/agent — Agent 探测 & 安装命令生成"""
import logging
from flask import Blueprint, request, jsonify, current_app

import requests as http_requests
import pymysql

logger = logging.getLogger(__name__)

bp = Blueprint("agent", __name__, url_prefix="/api/agent")


@bp.route("/probe", methods=["POST"])
def probe():
    """测试 agent HTTP 接口 + MySQL 连通性

    请求体:
        host: str
        agent_port: int (默认 9877)
        mysql_port: int (默认 3306)
        mysql_user: str
        mysql_password: str
    返回:
        agent_ok, agent_version, mysql_ok, mysql_version, error
    """
    data = request.get_json(force=True) or {}
    host = data.get("host", "")
    agent_port = int(data.get("agent_port", 9877))
    mysql_port = int(data.get("mysql_port", 3306))
    mysql_user = data.get("mysql_user", "root")
    mysql_password = data.get("mysql_password", "")

    if not host:
        return jsonify({"error": "缺少 host 参数"}), 400

    result = {
        "agent_ok": False,
        "agent_version": "",
        "mysql_ok": False,
        "mysql_version": "",
        "slow_log_enabled": False,
        "long_query_time": None,
        "performance_schema_enabled": False,
        "error": "",
    }

    # 1. 探测 Agent HTTP 接口
    try:
        resp = http_requests.get(
            f"http://{host}:{agent_port}/health",
            timeout=3,
        )
        if resp.status_code == 200:
            body = resp.json()
            result["agent_ok"] = body.get("ok", False)
            result["agent_version"] = body.get("version", "")
    except Exception as e:
        result["error"] = f"Agent 连接失败: {e}"
        logger.info("Agent probe failed for %s:%s: %s", host, agent_port, e)

    # 2. 探测 MySQL 直连 + 自动读取慢日志配置
    try:
        conn = pymysql.connect(
            host=host,
            port=mysql_port,
            user=mysql_user,
            password=mysql_password,
            connect_timeout=5,
        )
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION()")
                row = cur.fetchone()
                result["mysql_ok"] = True
                result["mysql_version"] = row[0] if row else ""

                # 自动探测 MySQL 配置
                def _var(name):
                    cur.execute("SHOW GLOBAL VARIABLES LIKE %s", (name,))
                    r = cur.fetchone()
                    return r[1] if r else ""

                result["slow_log_enabled"] = _var("slow_query_log").upper() == "ON"
                lqt = _var("long_query_time")
                result["long_query_time"] = float(lqt) if lqt else None
                # performance_schema 是否开启（慢 SQL 采集前提）
                # 用 SHOW GLOBAL VARIABLES 而非 @@performance_schema，兼容性更好
                ps_val = _var("performance_schema").upper()
                result["performance_schema_enabled"] = ps_val == "ON"
        finally:
            conn.close()
    except Exception as e:
        if result["error"]:
            result["error"] += f"; MySQL 连接失败: {e}"
        else:
            result["error"] = f"MySQL 连接失败: {e}"
        logger.info("MySQL probe failed for %s:%s: %s", host, mysql_port, e)

    return jsonify(result)


@bp.route("/install-command", methods=["GET"])
def install_command():
    """生成一键安装命令（基于 tar.gz 安装包 + install.sh）

    查询参数:
        mysql_host (默认 127.0.0.1)
        mysql_port (默认 3306)
        mysql_user (默认 root)
        mysql_password
        listen_port (默认 9877)
        install_dir (可选，安装目录，默认 ~/dbmaster-agent)
    """
    mysql_host  = request.args.get("mysql_host",  "127.0.0.1")
    mysql_port  = request.args.get("mysql_port",  "3306")
    mysql_user  = request.args.get("mysql_user",  "root")
    mysql_password = request.args.get("mysql_password", "")
    listen_port = request.args.get("listen_port", "9877")
    install_dir = request.args.get("install_dir", "~/dbmaster-agent")

    # DBMaster 服务端地址，用于 curl 下载安装包
    try:
        from config import get_config
        cfg = get_config()
        dbmaster_host = getattr(cfg, "public_url", None) or f"http://{request.host}"
    except Exception:
        dbmaster_host = f"http://{request.host}"

    pkg_url = f"{dbmaster_host}/static/dbmaster-agent.tar.gz"

    # 转义密码中的单引号（用于 shell 单引号包裹）
    safe_password = mysql_password.replace("'", "'\\''")

    # 拼接 install.sh 参数
    install_args = (
        f"--mysql-host '{mysql_host}' "
        f"--mysql-port '{mysql_port}' "
        f"--mysql-user '{mysql_user}' "
        f"--mysql-password '{safe_password}' "
        f"--listen-port '{listen_port}'"
    )

    # 安装命令：用户已手动下载安装包并上传到目标主机，解压后执行 install.sh
    command = (
        f"# 解压安装包（假设已上传至 /tmp/dbmaster-agent.tar.gz）\n"
        f"mkdir -p {install_dir} && "
        f"tar xzf /tmp/dbmaster-agent.tar.gz -C {install_dir} --strip-components=1\n\n"
        f"# 安装并启动 Agent\n"
        f"chmod +x {install_dir}/install.sh && "
        f"{install_dir}/install.sh install {install_args}"
    )

    manage_commands = [
        {"label": "查看状态", "cmd": f"{install_dir}/install.sh status"},
        {"label": "启动",     "cmd": f"{install_dir}/install.sh start"},
        {"label": "停止",     "cmd": f"{install_dir}/install.sh stop"},
        {"label": "重启",     "cmd": f"{install_dir}/install.sh restart"},
        {"label": "实时日志", "cmd": f"tail -f {install_dir}/agent.log"},
        {"label": "健康检查", "cmd": f"curl -s http://127.0.0.1:{listen_port}/health"},
        {"label": "卸载",     "cmd": f"{install_dir}/install.sh uninstall"},
    ]

    return jsonify({
        "command": command,
        "pkg_url": pkg_url,
        "install_dir": install_dir,
        "manage_commands": manage_commands,
    })
