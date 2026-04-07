"""采集 Agent 模块测试"""
import sys
import os
import tempfile
import textwrap
import pytest
from unittest.mock import patch, MagicMock, call

# 将 collection_agent/ 目录放入 sys.path 以便直接 import collectors
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "collection_agent"))
# 也将 backend/ 放入 sys.path（agent.py 本身的依赖）
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── 辅助函数 ──────────────────────────────────────────────────────────────────

def _make_psutil_stubs():
    """返回 psutil 各 API 的 stub 对象"""
    cpu_pct = 42.0

    mem = MagicMock()
    mem.percent = 55.0
    mem.used = 4 * 1024 ** 3
    mem.total = 8 * 1024 ** 3

    io = MagicMock()
    io.read_bytes = 1024
    io.write_bytes = 2048
    io.read_count = 10
    io.write_count = 20

    disk = MagicMock()
    disk.percent = 70.0

    return cpu_pct, mem, io, disk


# ═══════════════════════════════════════════════════════════════════════════════
# 1. host_metrics
# ═══════════════════════════════════════════════════════════════════════════════

class TestHostMetrics:

    def test_host_metrics_returns_list(self):
        """collect_host_metrics 应返回列表"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, io, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=io), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        assert isinstance(result, list)
        assert len(result) > 0

    def test_host_metrics_has_correct_types(self):
        """返回值中必须包含 cpu_pct / mem_pct / disk_usage_pct 等 metric_type"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, io, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=io), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        types = {m["metric_type"] for m in result}
        assert "cpu_pct" in types
        assert "mem_pct" in types
        assert "disk_usage_pct" in types

    def test_host_metrics_cpu_value(self):
        """cpu_pct 指标的 value 应等于 psutil.cpu_percent 返回值"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, io, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=io), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        cpu_entries = [m for m in result if m["metric_type"] == "cpu_pct"]
        assert len(cpu_entries) == 1
        assert cpu_entries[0]["value"] == 42.0

    def test_host_metrics_mem_values(self):
        """mem_pct 与 mem_used_bytes 指标应反映 virtual_memory 数据"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, io, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=io), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        by_type = {m["metric_type"]: m["value"] for m in result}
        assert by_type["mem_pct"] == 55.0
        assert by_type["mem_used_bytes"] == 4 * 1024 ** 3

    def test_host_metrics_disk_io_present_when_available(self):
        """当 disk_io_counters 返回非 None 时，应包含 disk_read_bytes 等条目"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, io, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=io), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        types = {m["metric_type"] for m in result}
        assert "disk_read_bytes" in types
        assert "disk_write_bytes" in types

    def test_host_metrics_no_disk_io_when_none(self):
        """当 disk_io_counters 返回 None 时，不应包含 disk_read_bytes 等条目"""
        from collectors.host_metrics import collect_host_metrics

        cpu_pct, mem, _, disk = _make_psutil_stubs()
        with patch("psutil.cpu_percent", return_value=cpu_pct), \
             patch("psutil.virtual_memory", return_value=mem), \
             patch("psutil.disk_io_counters", return_value=None), \
             patch("psutil.disk_usage", return_value=disk):
            result = collect_host_metrics()

        types = {m["metric_type"] for m in result}
        assert "disk_read_bytes" not in types
        assert "disk_write_bytes" not in types


# ═══════════════════════════════════════════════════════════════════════════════
# 2. mysql_metrics
# ═══════════════════════════════════════════════════════════════════════════════

class TestMysqlMetrics:

    def _make_mock_conn(self):
        """构造模拟的 pymysql 连接，fetchone 按调用顺序返回不同行"""
        mock_cur = MagicMock()
        # SHOW GLOBAL STATUS LIKE 'Questions'
        # SHOW GLOBAL STATUS LIKE 'Threads_connected'
        # SHOW GLOBAL VARIABLES LIKE 'max_connections'
        # SHOW GLOBAL STATUS LIKE 'Slow_queries'
        # SELECT COUNT(*) ... (lock_waits)
        # SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_reads'
        # SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read_requests'
        # SHOW GLOBAL STATUS LIKE 'Threads_running'
        mock_cur.fetchone.side_effect = [
            {"Variable_name": "Questions",         "Value": "1000"},
            {"Variable_name": "Threads_connected", "Value": "50"},
            {"Variable_name": "max_connections",   "Value": "200"},
            {"Variable_name": "Slow_queries",      "Value": "5"},
            {"cnt": 3},
            {"Variable_name": "Innodb_buffer_pool_reads",          "Value": "100"},
            {"Variable_name": "Innodb_buffer_pool_read_requests",  "Value": "10000"},
            {"Variable_name": "Threads_running",   "Value": "10"},
        ]
        mock_cur.rowcount = 1
        mock_cur.__enter__ = lambda s: s
        mock_cur.__exit__ = MagicMock(return_value=False)

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur
        mock_conn.__enter__ = lambda s: s
        mock_conn.__exit__ = MagicMock(return_value=False)
        mock_conn.close = MagicMock()
        return mock_conn, mock_cur

    def test_mysql_metrics_mock_success(self):
        """mock pymysql.connect，验证指标正确解析"""
        from collectors.mysql_metrics import collect_mysql_metrics

        mock_conn, _ = self._make_mock_conn()
        with patch("pymysql.connect", return_value=mock_conn):
            result = collect_mysql_metrics({
                "host": "127.0.0.1", "port": 3306,
                "user": "root", "password": ""
            })

        assert isinstance(result, list)
        types = {m["metric_type"] for m in result}
        assert "questions" in types
        assert "threads_connected" in types
        assert "slow_queries" in types
        assert "lock_waits" in types
        assert "buffer_pool_hit_rate" in types

    def test_mysql_metrics_questions_value(self):
        """questions 指标值应等于 Status 中的 Questions"""
        from collectors.mysql_metrics import collect_mysql_metrics

        mock_conn, _ = self._make_mock_conn()
        with patch("pymysql.connect", return_value=mock_conn):
            result = collect_mysql_metrics({
                "host": "127.0.0.1", "port": 3306,
                "user": "root", "password": ""
            })

        by_type = {m["metric_type"]: m["value"] for m in result}
        assert by_type["questions"] == 1000

    def test_mysql_metrics_connection_error(self):
        """连接抛出异常时，函数本身应向上传播（调用层 collect_and_report 会捕获）"""
        from collectors.mysql_metrics import collect_mysql_metrics

        with patch("pymysql.connect", side_effect=Exception("Connection refused")):
            with pytest.raises(Exception, match="Connection refused"):
                collect_mysql_metrics({
                    "host": "127.0.0.1", "port": 3306,
                    "user": "root", "password": ""
                })

    def test_mysql_metrics_threads_connected(self):
        """threads_connected 指标值应等于 Status 中的 Threads_connected"""
        from collectors.mysql_metrics import collect_mysql_metrics

        mock_conn, _ = self._make_mock_conn()
        with patch("pymysql.connect", return_value=mock_conn):
            result = collect_mysql_metrics({
                "host": "127.0.0.1", "port": 3306,
                "user": "root", "password": ""
            })

        by_type = {m["metric_type"]: m["value"] for m in result}
        assert by_type["threads_connected"] == 50


# ═══════════════════════════════════════════════════════════════════════════════
# 3. slow_log_tailer
# ═══════════════════════════════════════════════════════════════════════════════

_SLOW_LOG_SAMPLE = textwrap.dedent("""\
    # Time: 2024-01-01T00:00:01.000000Z
    # User@Host: root[root] @  [127.0.0.1]  Id: 12
    # Query_time: 2.500000  Lock_time: 0.000100  Rows_sent: 100  Rows_examined: 50000
    SET timestamp=1704067201;
    SELECT * FROM orders WHERE status = 'pending';
    # Time: 2024-01-01T00:01:00.000000Z
    # User@Host: app_user[app_user] @  [10.0.0.1]  Id: 13
    # Query_time: 1.200000  Lock_time: 0.000050  Rows_sent: 1  Rows_examined: 10000
    SET timestamp=1704067260;
    SELECT id FROM users WHERE email = 'test@example.com';
""")


class TestSlowLogTailer:

    def test_slow_log_tail_nonexistent_file(self):
        """文件不存在时返回 ([], 0)"""
        from collectors.slow_log_tailer import tail_slow_log

        queries, pos = tail_slow_log("/nonexistent/path/slow.log", 0)
        assert queries == []
        assert pos == 0

    def test_slow_log_tail_empty_file(self, tmp_path):
        """空文件返回空列表，位置为 0"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text("", encoding="utf-8")

        queries, pos = tail_slow_log(str(log_file), 0)
        assert queries == []
        assert pos == 0

    def test_slow_log_tail_parses_entries(self, tmp_path):
        """写入标准慢日志，验证解析出正确数量的条目"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        queries, pos = tail_slow_log(str(log_file), 0)
        assert len(queries) == 2

    def test_slow_log_tail_parses_query_time(self, tmp_path):
        """解析的第一条 query_time 应为 2.5"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        queries, _ = tail_slow_log(str(log_file), 0)
        assert queries[0]["query_time"] == pytest.approx(2.5)

    def test_slow_log_tail_parses_rows_examined(self, tmp_path):
        """解析的第一条 rows_examined 应为 50000"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        queries, _ = tail_slow_log(str(log_file), 0)
        assert queries[0]["rows_examined"] == 50000

    def test_slow_log_tail_parses_sql(self, tmp_path):
        """解析结果中应包含 sql 字段"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        queries, _ = tail_slow_log(str(log_file), 0)
        assert "sql" in queries[0]
        assert "SELECT" in queries[0]["sql"]

    def test_slow_log_tail_parses_user(self, tmp_path):
        """解析结果中应包含 user 字段"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        queries, _ = tail_slow_log(str(log_file), 0)
        assert queries[0].get("user") == "root[root]"

    def test_slow_log_tail_incremental(self, tmp_path):
        """第二次调用从上次位置开始，不重复解析已读条目"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        # 第一次读取
        queries1, pos1 = tail_slow_log(str(log_file), 0)
        assert len(queries1) == 2
        assert pos1 > 0

        # 不追加内容，第二次读取应返回空
        queries2, pos2 = tail_slow_log(str(log_file), pos1)
        assert queries2 == []
        assert pos2 == pos1

    def test_slow_log_tail_incremental_new_entry(self, tmp_path):
        """追加新条目后，第二次调用只返回新增条目"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        _, pos1 = tail_slow_log(str(log_file), 0)

        new_entry = textwrap.dedent("""\
            # User@Host: newuser[newuser] @  [192.168.1.1]  Id: 99
            # Query_time: 3.000000  Lock_time: 0.000200  Rows_sent: 5  Rows_examined: 100000
            SET timestamp=1704067300;
            SELECT * FROM big_table;
        """)
        with open(str(log_file), "a", encoding="utf-8") as f:
            f.write(new_entry)

        queries2, pos2 = tail_slow_log(str(log_file), pos1)
        assert len(queries2) == 1
        assert queries2[0]["query_time"] == pytest.approx(3.0)
        assert pos2 > pos1

    def test_slow_log_tail_position_advances(self, tmp_path):
        """每次调用返回的 new_position 应不小于上次位置"""
        from collectors.slow_log_tailer import tail_slow_log

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        _, pos1 = tail_slow_log(str(log_file), 0)
        assert pos1 > 0


# ═══════════════════════════════════════════════════════════════════════════════
# 4. agent.py — load_config
# ═══════════════════════════════════════════════════════════════════════════════

class TestLoadConfig:

    def test_load_config_defaults(self, tmp_path):
        """不存在的文件应返回含默认值的 dict"""
        # 使用 collection_agent 目录中的 agent 模块
        import importlib, types
        # 重新加载以确保获取最新的模块（避免 import cache）
        if "agent" in sys.modules:
            agent_mod = sys.modules["agent"]
        else:
            import agent as agent_mod

        non_existent = str(tmp_path / "does_not_exist.yml")
        cfg = agent_mod.load_config(non_existent)

        assert isinstance(cfg, dict)
        assert "server_url" in cfg
        assert "instance_id" in cfg
        assert "mysql" in cfg
        assert "collect_interval" in cfg

    def test_load_config_default_server_url(self, tmp_path):
        """默认 server_url 应指向 localhost:5000"""
        import agent as agent_mod

        cfg = agent_mod.load_config(str(tmp_path / "no_file.yml"))
        assert cfg["server_url"] == "http://localhost:5000"

    def test_load_config_from_yaml(self, tmp_path):
        """从 YAML 文件加载配置"""
        import agent as agent_mod

        yaml_content = textwrap.dedent("""\
            server_url: http://10.0.0.1:5000
            instance_id: prod-db-01
            collect_interval: 60
            mysql:
              host: 10.0.0.2
              port: 3307
              user: monitor
              password: secret
            slow_log_path: /var/log/mysql/slow.log
        """)
        cfg_file = tmp_path / "agent_config.yml"
        cfg_file.write_text(yaml_content, encoding="utf-8")

        cfg = agent_mod.load_config(str(cfg_file))

        assert cfg["server_url"] == "http://10.0.0.1:5000"
        assert cfg["instance_id"] == "prod-db-01"
        assert cfg["collect_interval"] == 60
        assert cfg["mysql"]["host"] == "10.0.0.2"
        assert cfg["mysql"]["port"] == 3307

    def test_load_config_yaml_overwrites_all_keys(self, tmp_path):
        """YAML 文件中的键应完全覆盖默认值"""
        import agent as agent_mod

        yaml_content = "server_url: http://custom:9999\n"
        cfg_file = tmp_path / "custom.yml"
        cfg_file.write_text(yaml_content, encoding="utf-8")

        cfg = agent_mod.load_config(str(cfg_file))
        assert cfg["server_url"] == "http://custom:9999"


# ═══════════════════════════════════════════════════════════════════════════════
# 5. agent.py — collect_and_report
# ═══════════════════════════════════════════════════════════════════════════════

class TestCollectAndReport:

    def _base_config(self):
        return {
            "server_url": "http://testserver:5000",
            "instance_id": "test-instance",
            "collect_interval": 30,
            "mysql": {"host": "127.0.0.1", "port": 3306, "user": "root", "password": ""},
            "slow_log_path": "",
        }

    def test_collect_and_report_success(self):
        """mock 采集函数和 requests.post，验证正常上报流程"""
        import agent as agent_mod

        fake_host_metrics = [
            {"metric_type": "cpu_pct", "value": 30.0},
            {"metric_type": "mem_pct", "value": 60.0},
        ]
        fake_mysql_metrics = [
            {"metric_type": "questions", "value": 500},
        ]

        mock_resp = MagicMock()
        mock_resp.status_code = 201

        with patch.object(agent_mod, "collect_host_metrics", return_value=fake_host_metrics), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=fake_mysql_metrics), \
             patch("requests.post", return_value=mock_resp) as mock_post:
            agent_mod.collect_and_report(self._base_config())

        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args
        payload = call_kwargs[1]["json"] if "json" in call_kwargs[1] else call_kwargs[0][1]
        assert payload["instance_id"] == "test-instance"
        assert len(payload["metrics"]) == 3

    def test_collect_and_report_server_error(self):
        """服务端返回 500 时不抛出异常，记录 warning"""
        import agent as agent_mod

        fake_metrics = [{"metric_type": "cpu_pct", "value": 20.0}]
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"

        with patch.object(agent_mod, "collect_host_metrics", return_value=fake_metrics), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=[]), \
             patch("requests.post", return_value=mock_resp):
            # 不应抛出异常
            agent_mod.collect_and_report(self._base_config())

    def test_collect_and_report_empty_metrics(self):
        """所有采集器都返回空列表时，不应调用 requests.post"""
        import agent as agent_mod

        with patch.object(agent_mod, "collect_host_metrics", return_value=[]), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=[]), \
             patch("requests.post") as mock_post:
            agent_mod.collect_and_report(self._base_config())

        mock_post.assert_not_called()

    def test_collect_and_report_host_collector_error(self):
        """主机采集抛异常时，MySQL 指标仍上报"""
        import agent as agent_mod

        fake_mysql_metrics = [{"metric_type": "questions", "value": 100}]
        mock_resp = MagicMock()
        mock_resp.status_code = 201

        with patch.object(agent_mod, "collect_host_metrics", side_effect=RuntimeError("psutil error")), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=fake_mysql_metrics), \
             patch("requests.post", return_value=mock_resp) as mock_post:
            agent_mod.collect_and_report(self._base_config())

        mock_post.assert_called_once()

    def test_collect_and_report_post_exception(self):
        """requests.post 抛出网络异常时不传播，函数正常返回"""
        import agent as agent_mod

        fake_metrics = [{"metric_type": "cpu_pct", "value": 10.0}]

        with patch.object(agent_mod, "collect_host_metrics", return_value=fake_metrics), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=[]), \
             patch("requests.post", side_effect=ConnectionError("timeout")):
            # 不应抛出异常
            agent_mod.collect_and_report(self._base_config())

    def test_collect_and_report_posts_to_correct_url(self):
        """上报请求应发往 {server_url}/api/collect"""
        import agent as agent_mod

        fake_metrics = [{"metric_type": "cpu_pct", "value": 5.0}]
        mock_resp = MagicMock()
        mock_resp.status_code = 201

        config = self._base_config()
        config["server_url"] = "http://my-server:8080"

        with patch.object(agent_mod, "collect_host_metrics", return_value=fake_metrics), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=[]), \
             patch("requests.post", return_value=mock_resp) as mock_post:
            agent_mod.collect_and_report(config)

        called_url = mock_post.call_args[0][0]
        assert called_url == "http://my-server:8080/api/collect"

    def test_collect_and_report_slow_log_included(self, tmp_path):
        """存在慢日志时，slow_log_entries 指标应被追加并上报"""
        import agent as agent_mod

        # 重置模块级的 _slow_log_position
        agent_mod._slow_log_position = 0

        log_file = tmp_path / "slow.log"
        log_file.write_text(_SLOW_LOG_SAMPLE, encoding="utf-8")

        mock_resp = MagicMock()
        mock_resp.status_code = 201

        config = self._base_config()
        config["slow_log_path"] = str(log_file)

        with patch.object(agent_mod, "collect_host_metrics", return_value=[]), \
             patch.object(agent_mod, "collect_mysql_metrics", return_value=[]), \
             patch("requests.post", return_value=mock_resp) as mock_post:
            agent_mod.collect_and_report(config)

        mock_post.assert_called_once()
        payload = mock_post.call_args[1]["json"]
        metric_types = {m["metric_type"] for m in payload["metrics"]}
        assert "slow_log_entries" in metric_types
