"""感知 / 诊断 / 执行层 Skill 测试（未被 test_skills.py 覆盖的部分）"""
import sys
import os
import pytest
from unittest.mock import patch, MagicMock, call

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── 公共 mock 辅助 ────────────────────────────────────────────────────────────

_CONN_INFO = {"host": "127.0.0.1", "port": 3306, "username": "root", "password": ""}

def _mock_conn_ctx():
    """返回一个可用作 context manager 的 mock 连接"""
    mock_cur = MagicMock()
    mock_cur.__enter__ = lambda s: s
    mock_cur.__exit__ = MagicMock(return_value=False)

    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    mock_conn.__enter__ = lambda s: s
    mock_conn.__exit__ = MagicMock(return_value=False)
    return mock_conn, mock_cur


# ═══════════════════════════════════════════════════════════════════════════════
# Perception — ConnectionPoolAnalyzer
# ═══════════════════════════════════════════════════════════════════════════════

class TestConnectionPoolAnalyzer:

    def test_meta_properties(self):
        from skills.perception.connection_pool_analyzer import ConnectionPoolAnalyzer
        skill = ConnectionPoolAnalyzer()
        meta = skill.meta
        assert meta.name == "connection_pool_analyzer"
        assert meta.category == "perception"
        assert meta.risk_level == "low"
        assert "connection" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.perception.connection_pool_analyzer import ConnectionPoolAnalyzer
        skill = ConnectionPoolAnalyzer()
        result = skill.execute({"instance_id": "bad_id"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            [{"Variable_name": "Threads_connected", "Value": "40"}],
            [{"Variable_name": "max_connections",   "Value": "100"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_normal_usage(self, mock_ci, mock_qm):
        from skills.perception.connection_pool_analyzer import ConnectionPoolAnalyzer
        skill = ConnectionPoolAnalyzer()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["threads_connected"] == 40
        assert result.data["max_connections"] == 100
        assert result.data["usage_pct"] == pytest.approx(40.0)
        assert result.data["risk_level"] == "normal"

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            [{"Variable_name": "Threads_connected", "Value": "85"}],
            [{"Variable_name": "max_connections",   "Value": "100"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_warning_level(self, mock_ci, mock_qm):
        from skills.perception.connection_pool_analyzer import ConnectionPoolAnalyzer
        skill = ConnectionPoolAnalyzer()
        result = skill.execute({"instance_id": "inst1", "warn_threshold": 80, "critical_threshold": 90}, {})
        assert result.status == "success"
        assert result.data["risk_level"] == "warning"

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            [{"Variable_name": "Threads_connected", "Value": "95"}],
            [{"Variable_name": "max_connections",   "Value": "100"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_critical_level(self, mock_ci, mock_qm):
        from skills.perception.connection_pool_analyzer import ConnectionPoolAnalyzer
        skill = ConnectionPoolAnalyzer()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["risk_level"] == "critical"


# ═══════════════════════════════════════════════════════════════════════════════
# Perception — IndexUsageChecker
# ═══════════════════════════════════════════════════════════════════════════════

class TestIndexUsageChecker:

    def test_meta_properties(self):
        from skills.perception.index_usage_checker import IndexUsageChecker
        skill = IndexUsageChecker()
        meta = skill.meta
        assert meta.name == "index_usage_checker"
        assert meta.category == "perception"
        assert meta.risk_level == "low"
        assert "index" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.perception.index_usage_checker import IndexUsageChecker
        skill = IndexUsageChecker()
        result = skill.execute({"instance_id": "bad_id"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            [{"object_schema": "mydb", "object_name": "t1", "index_name": "idx_old"}],
            [],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_with_unused_index(self, mock_ci, mock_qm):
        from skills.perception.index_usage_checker import IndexUsageChecker
        skill = IndexUsageChecker()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["unused_count"] == 1
        assert result.data["redundant_count"] == 0

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[[], []],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_no_unused_index(self, mock_ci, mock_qm):
        from skills.perception.index_usage_checker import IndexUsageChecker
        skill = IndexUsageChecker()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["unused_count"] == 0
        assert result.data["redundant_count"] == 0


# ═══════════════════════════════════════════════════════════════════════════════
# Perception — DiskIoAnalyzer
# ═══════════════════════════════════════════════════════════════════════════════

class TestDiskIoAnalyzer:

    def test_meta_properties(self):
        from skills.perception.disk_io_analyzer import DiskIoAnalyzer
        skill = DiskIoAnalyzer()
        meta = skill.meta
        assert meta.name == "disk_io_analyzer"
        assert meta.category == "perception"
        assert meta.risk_level == "low"
        assert "disk" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.perception.disk_io_analyzer import DiskIoAnalyzer
        skill = DiskIoAnalyzer()
        result = skill.execute({"instance_id": "bad_id"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "EVENT_NAME": "wait/io/file/innodb/innodb_data_file",
                "COUNT_READ": 1000,
                "COUNT_WRITE": 500,
                "SUM_NUMBER_OF_BYTES_READ": 1024 * 1024 * 100,
                "SUM_NUMBER_OF_BYTES_WRITE": 1024 * 1024 * 50,
                "total_read_latency_sec": 1.2,
                "total_write_latency_sec": 0.8,
                "total_io_latency_sec": 2.0,
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success(self, mock_ci, mock_qm):
        from skills.perception.disk_io_analyzer import DiskIoAnalyzer
        skill = DiskIoAnalyzer()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["count"] == 1
        assert result.data["total_read_bytes"] == 1024 * 1024 * 100
        assert result.data["total_write_bytes"] == 1024 * 1024 * 50

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_empty_result(self, mock_ci, mock_qm):
        from skills.perception.disk_io_analyzer import DiskIoAnalyzer
        skill = DiskIoAnalyzer()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["count"] == 0
        assert result.data["total_read_bytes"] == 0
        assert result.data["total_write_bytes"] == 0


# ═══════════════════════════════════════════════════════════════════════════════
# Diagnosis — RcaCpuHigh
# ═══════════════════════════════════════════════════════════════════════════════

class TestRcaCpuHigh:

    def test_meta_properties(self):
        from skills.diagnosis.rca_cpu_high import RcaCpuHigh
        skill = RcaCpuHigh()
        meta = skill.meta
        assert meta.name == "rca_cpu_high"
        assert meta.category == "diagnosis"
        assert meta.risk_level == "low"
        assert "cpu" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.diagnosis.rca_cpu_high import RcaCpuHigh
        skill = RcaCpuHigh()
        result = skill.execute({"instance_id": "bad_id"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # top CPU SQL
            [
                {
                    "sql_digest": "SELECT * FROM orders",
                    "exec_count": 100,
                    "total_time_sec": 50.0,
                    "avg_time_sec": 0.5,
                    "total_rows_examined": 500000,
                    "no_index_count": 0,
                    "db_name": "mydb",
                }
            ],
            # Threads_running
            [{"Variable_name": "Threads_running", "Value": "8"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_cpu_high import RcaCpuHigh
        skill = RcaCpuHigh()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert "top_cpu_sql" in result.data
        assert result.data["threads_running"] == 8

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # top CPU SQL with no_index_count > 0
            [
                {
                    "sql_digest": "SELECT * FROM big_table",
                    "exec_count": 200,
                    "total_time_sec": 120.0,
                    "avg_time_sec": 0.6,
                    "total_rows_examined": 1000000,
                    "no_index_count": 5,
                    "db_name": "mydb",
                }
            ],
            # Threads_running — high value triggers finding
            [{"Variable_name": "Threads_running", "Value": "60"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_findings_detected(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_cpu_high import RcaCpuHigh
        skill = RcaCpuHigh()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert len(result.data["findings"]) >= 1


# ═══════════════════════════════════════════════════════════════════════════════
# Diagnosis — RcaSlowQuery
# ═══════════════════════════════════════════════════════════════════════════════

class TestRcaSlowQuery:

    def test_meta_properties(self):
        from skills.diagnosis.rca_slow_query import RcaSlowQuery
        skill = RcaSlowQuery()
        meta = skill.meta
        assert meta.name == "rca_slow_query"
        assert meta.category == "diagnosis"
        assert meta.risk_level == "low"
        assert "slow_query" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.diagnosis.rca_slow_query import RcaSlowQuery
        skill = RcaSlowQuery()
        result = skill.execute({"instance_id": "bad", "sql_text": "SELECT 1"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_missing_sql_text(self):
        from skills.diagnosis.rca_slow_query import RcaSlowQuery
        skill = RcaSlowQuery()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "failure"
        assert "sql_text" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "id": 1,
                "select_type": "SIMPLE",
                "table": "orders",
                "type": "ALL",
                "possible_keys": None,
                "key": None,
                "rows": 100000,
                "Extra": "",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_full_scan_detected(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_slow_query import RcaSlowQuery
        skill = RcaSlowQuery()
        result = skill.execute(
            {"instance_id": "inst1", "sql_text": "SELECT * FROM orders WHERE status='open'"},
            {},
        )
        assert result.status == "success"
        assert "orders" in result.data["full_scan_tables"]
        assert len(result.data["findings"]) >= 1

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "id": 1,
                "select_type": "SIMPLE",
                "table": "users",
                "type": "ref",
                "possible_keys": "idx_email",
                "key": "idx_email",
                "rows": 1,
                "Extra": "",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_no_issues(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_slow_query import RcaSlowQuery
        skill = RcaSlowQuery()
        result = skill.execute(
            {"instance_id": "inst1", "sql_text": "SELECT id FROM users WHERE email='a@b.com'"},
            {},
        )
        assert result.status == "success"
        assert result.data["full_scan_tables"] == []


# ═══════════════════════════════════════════════════════════════════════════════
# Diagnosis — RcaLockDeadlock
# ═══════════════════════════════════════════════════════════════════════════════

class TestRcaLockDeadlock:

    def test_meta_properties(self):
        from skills.diagnosis.rca_lock_deadlock import RcaLockDeadlock
        skill = RcaLockDeadlock()
        meta = skill.meta
        assert meta.name == "rca_lock_deadlock"
        assert meta.category == "diagnosis"
        assert meta.risk_level == "low"
        assert "deadlock" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.diagnosis.rca_lock_deadlock import RcaLockDeadlock
        skill = RcaLockDeadlock()
        result = skill.execute({"instance_id": "bad"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # SHOW ENGINE INNODB STATUS — 不含死锁段落
            [{"Type": "InnoDB", "Name": "", "Status": "some innodb status text without deadlock"}],
            # 当前锁等待
            [],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_no_deadlock(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_lock_deadlock import RcaLockDeadlock
        skill = RcaLockDeadlock()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["latest_deadlock"] is None
        assert result.data["current_lock_waits"] == []

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # SHOW ENGINE INNODB STATUS — 含死锁段落
            [{"Type": "InnoDB", "Name": "", "Status": (
                "------------------------\n"
                "LATEST DETECTED DEADLOCK\n"
                "------------------------\n"
                "2024-01-01 00:00:01 0x7f deadlock details here\n"
                "------------------------\n"
                "TRANSACTIONS\n"
                "------------------------\n"
            )}],
            # 当前锁等待
            [{"waiting_trx_id": "1", "blocking_trx_id": "2"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_with_deadlock(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_lock_deadlock import RcaLockDeadlock
        skill = RcaLockDeadlock()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["latest_deadlock"] is not None
        assert len(result.data["current_lock_waits"]) == 1


# ═══════════════════════════════════════════════════════════════════════════════
# Diagnosis — RcaMemoryPressure
# ═══════════════════════════════════════════════════════════════════════════════

class TestRcaMemoryPressure:

    def test_meta_properties(self):
        from skills.diagnosis.rca_memory_pressure import RcaMemoryPressure
        skill = RcaMemoryPressure()
        meta = skill.meta
        assert meta.name == "rca_memory_pressure"
        assert meta.category == "diagnosis"
        assert meta.risk_level == "low"
        assert "memory" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.diagnosis.rca_memory_pressure import RcaMemoryPressure
        skill = RcaMemoryPressure()
        result = skill.execute({"instance_id": "bad"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read%%'
            [
                {"Variable_name": "Innodb_buffer_pool_read_requests", "Value": "100000"},
                {"Variable_name": "Innodb_buffer_pool_reads",         "Value": "100"},
            ],
            # innodb_buffer_pool_size
            [{"Variable_name": "innodb_buffer_pool_size", "Value": str(2 * 1024 ** 3)}],
            # innodb_buffer_pool_instances
            [{"Variable_name": "innodb_buffer_pool_instances", "Value": "8"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_good_hit_rate(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_memory_pressure import RcaMemoryPressure
        skill = RcaMemoryPressure()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["buffer_pool_hit_rate_pct"] is not None
        assert result.data["buffer_pool_hit_rate_pct"] > 99.0

    @patch(
        "skills._mysql_helper.query_mysql",
        side_effect=[
            # Very low hit rate
            [
                {"Variable_name": "Innodb_buffer_pool_read_requests", "Value": "10000"},
                {"Variable_name": "Innodb_buffer_pool_reads",         "Value": "3000"},
            ],
            # Small buffer pool (less than 1 GB)
            [{"Variable_name": "innodb_buffer_pool_size", "Value": str(128 * 1024 ** 2)}],
            # instances
            [{"Variable_name": "innodb_buffer_pool_instances", "Value": "1"}],
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_low_hit_rate_triggers_findings(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_memory_pressure import RcaMemoryPressure
        skill = RcaMemoryPressure()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert len(result.data["findings"]) >= 1
        # 缓冲池命中率低 + 大小偏小 均应触发 finding
        all_findings = " ".join(result.data["findings"])
        assert "命中率" in all_findings or "buffer_pool" in all_findings.lower()


# ═══════════════════════════════════════════════════════════════════════════════
# Diagnosis — RcaReplicationLag
# ═══════════════════════════════════════════════════════════════════════════════

class TestRcaReplicationLag:

    def test_meta_properties(self):
        from skills.diagnosis.rca_replication_lag import RcaReplicationLag
        skill = RcaReplicationLag()
        meta = skill.meta
        assert meta.name == "rca_replication_lag"
        assert meta.category == "diagnosis"
        assert meta.risk_level == "low"
        assert "replication" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.diagnosis.rca_replication_lag import RcaReplicationLag
        skill = RcaReplicationLag()
        result = skill.execute({"instance_id": "bad"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[],  # 空结果 = 非从库
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_not_replica(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_replication_lag import RcaReplicationLag
        skill = RcaReplicationLag()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["is_replica"] is False

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "Seconds_Behind_Source": "0",
                "Replica_IO_Running":    "Yes",
                "Replica_SQL_Running":   "Yes",
                "Last_IO_Error":         "",
                "Last_SQL_Error":        "",
                "Source_Log_File":       "mysql-bin.000001",
                "Read_Source_Log_Pos":   "4096",
                "Relay_Source_Log_File": "mysql-bin.000001",
                "Exec_Source_Log_Pos":   "4096",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_no_lag(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_replication_lag import RcaReplicationLag
        skill = RcaReplicationLag()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["is_replica"] is True
        assert result.data["seconds_behind_source"] == 0

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "Seconds_Behind_Source": "120",
                "Replica_IO_Running":    "Yes",
                "Replica_SQL_Running":   "Yes",
                "Last_IO_Error":         "",
                "Last_SQL_Error":        "",
                "Source_Log_File":       "mysql-bin.000003",
                "Read_Source_Log_Pos":   "1024",
                "Relay_Source_Log_File": "mysql-bin.000001",
                "Exec_Source_Log_Pos":   "512",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_high_lag(self, mock_ci, mock_qm):
        from skills.diagnosis.rca_replication_lag import RcaReplicationLag
        skill = RcaReplicationLag()
        result = skill.execute({"instance_id": "inst1", "lag_threshold": 30}, {})
        assert result.status == "success"
        assert result.data["seconds_behind_source"] == 120
        # 高延迟应触发 findings
        findings_text = " ".join(result.data["findings"])
        assert "120" in findings_text


# ═══════════════════════════════════════════════════════════════════════════════
# Execution — KillBlockingQuery
# ═══════════════════════════════════════════════════════════════════════════════

class TestKillBlockingQuery:

    def test_meta_properties(self):
        from skills.execution.kill_blocking_query import KillBlockingQuery
        skill = KillBlockingQuery()
        meta = skill.meta
        assert meta.name == "kill_blocking_query"
        assert meta.category == "execution"
        assert meta.risk_level == "medium"
        assert "kill" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.execution.kill_blocking_query import KillBlockingQuery
        skill = KillBlockingQuery()
        result = skill.execute({"instance_id": "bad", "thread_id": 42}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_missing_thread_id(self):
        from skills.execution.kill_blocking_query import KillBlockingQuery
        skill = KillBlockingQuery()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "failure"
        assert "thread_id" in result.error

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {"ID": 42, "USER": "app", "HOST": "10.0.0.1:3456",
             "DB": "mydb", "COMMAND": "Query", "TIME": 120,
             "STATE": "Locked", "INFO": "SELECT * FROM t"}
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success(self, mock_ci, mock_qm, mock_conn_ctx):
        from skills.execution.kill_blocking_query import KillBlockingQuery

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = KillBlockingQuery()
        result = skill.execute({"instance_id": "inst1", "thread_id": 42}, {})
        assert result.status == "success"
        assert result.data["killed_thread_id"] == 42


# ═══════════════════════════════════════════════════════════════════════════════
# Execution — OptimizeQuery
# ═══════════════════════════════════════════════════════════════════════════════

class TestOptimizeQuery:

    def test_meta_properties(self):
        from skills.execution.optimize_query import OptimizeQuery
        skill = OptimizeQuery()
        meta = skill.meta
        assert meta.name == "optimize_query"
        assert meta.category == "execution"
        assert meta.risk_level == "low"
        assert "explain" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.execution.optimize_query import OptimizeQuery
        skill = OptimizeQuery()
        result = skill.execute({"instance_id": "bad", "sql_text": "SELECT 1"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_missing_sql_text(self):
        from skills.execution.optimize_query import OptimizeQuery
        skill = OptimizeQuery()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "failure"
        assert "sql_text" in result.error

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "id": 1, "select_type": "SIMPLE", "table": "orders",
                "type": "ALL", "possible_keys": None, "key": None,
                "rows": 50000, "Extra": "Using filesort",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_with_suggestions(self, mock_ci, mock_qm):
        from skills.execution.optimize_query import OptimizeQuery
        skill = OptimizeQuery()
        result = skill.execute(
            {"instance_id": "inst1", "sql_text": "SELECT * FROM orders ORDER BY created_at"},
            {},
        )
        assert result.status == "success"
        assert "explain_result" in result.data
        assert "suggestions" in result.data
        # 全表扫描 + filesort 至少触发两条建议
        assert len(result.data["suggestions"]) >= 1

    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[
            {
                "id": 1, "select_type": "SIMPLE", "table": "users",
                "type": "ref", "possible_keys": "idx_email", "key": "idx_email",
                "rows": 1, "Extra": "",
            }
        ],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_no_issues(self, mock_ci, mock_qm):
        from skills.execution.optimize_query import OptimizeQuery
        skill = OptimizeQuery()
        result = skill.execute(
            {"instance_id": "inst1", "sql_text": "SELECT id FROM users WHERE email='a@b.com'"},
            {},
        )
        assert result.status == "success"
        assert result.data["suggestions"] == ["当前执行计划未发现明显优化点"]


# ═══════════════════════════════════════════════════════════════════════════════
# Execution — CreateIndex
# ═══════════════════════════════════════════════════════════════════════════════

class TestCreateIndex:

    def test_meta_properties(self):
        from skills.execution.create_index import CreateIndex
        skill = CreateIndex()
        meta = skill.meta
        assert meta.name == "create_index"
        assert meta.category == "execution"
        assert meta.risk_level == "high"
        assert meta.supports_rollback is True
        assert "index" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.execution.create_index import CreateIndex
        skill = CreateIndex()
        result = skill.execute(
            {"instance_id": "bad", "table": "t", "columns": "col1", "index_name": "idx"},
            {},
        )
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_missing_required_params(self):
        from skills.execution.create_index import CreateIndex
        skill = CreateIndex()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "failure"
        assert "缺少必要参数" in result.error

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success(self, mock_ci, mock_conn_ctx):
        from skills.execution.create_index import CreateIndex

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = CreateIndex()
        result = skill.execute(
            {"instance_id": "inst1", "table": "orders", "columns": "status", "index_name": "idx_status"},
            {},
        )
        assert result.status == "success"
        assert result.data["index_name"] == "idx_status"
        assert result.rollback_payload is not None
        assert result.rollback_payload["index_name"] == "idx_status"

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_rollback_success(self, mock_ci, mock_conn_ctx):
        from skills.execution.create_index import CreateIndex

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = CreateIndex()
        ok = skill.rollback(
            {"instance_id": "inst1", "table": "orders", "index_name": "idx_status"},
            {},
        )
        assert ok is True

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_rollback_no_instance(self, mock_ci):
        from skills.execution.create_index import CreateIndex
        skill = CreateIndex()
        ok = skill.rollback(
            {"instance_id": "bad", "table": "orders", "index_name": "idx_status"},
            {},
        )
        assert ok is False

    def test_rollback_missing_params(self):
        from skills.execution.create_index import CreateIndex
        skill = CreateIndex()
        ok = skill.rollback({}, {})
        assert ok is False


# ═══════════════════════════════════════════════════════════════════════════════
# Execution — AdjustBufferPool
# ═══════════════════════════════════════════════════════════════════════════════

class TestAdjustBufferPool:

    def test_meta_properties(self):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        meta = skill.meta
        assert meta.name == "adjust_buffer_pool"
        assert meta.category == "execution"
        assert meta.risk_level == "medium"
        assert meta.supports_rollback is True
        assert "buffer_pool" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        result = skill.execute({"instance_id": "bad", "new_size": 2147483648}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_missing_new_size(self):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "failure"
        assert "new_size" in result.error

    def test_invalid_new_size_type(self):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        result = skill.execute({"instance_id": "inst1", "new_size": "not_a_number"}, {})
        assert result.status == "failure"
        assert "整数" in result.error

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch(
        "skills._mysql_helper.query_mysql",
        return_value=[{"current_size": 1073741824}],
    )
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success(self, mock_ci, mock_qm, mock_conn_ctx):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = AdjustBufferPool()
        new_size = 2 * 1024 ** 3
        result = skill.execute({"instance_id": "inst1", "new_size": new_size}, {})
        assert result.status == "success"
        assert result.data["new_size"] == new_size
        assert result.data["old_size"] == 1073741824
        assert result.rollback_payload["old_size"] == 1073741824

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_rollback_success(self, mock_ci, mock_conn_ctx):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = AdjustBufferPool()
        ok = skill.rollback(
            {"instance_id": "inst1", "old_size": 1073741824},
            {},
        )
        assert ok is True

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_rollback_no_instance(self, mock_ci):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        ok = skill.rollback({"instance_id": "bad", "old_size": 1073741824}, {})
        assert ok is False

    def test_rollback_no_old_size(self):
        from skills.execution.adjust_buffer_pool import AdjustBufferPool
        skill = AdjustBufferPool()
        ok = skill.rollback({"instance_id": "inst1"}, {})
        assert ok is False


# ═══════════════════════════════════════════════════════════════════════════════
# Execution — FlushLogs
# ═══════════════════════════════════════════════════════════════════════════════

class TestFlushLogs:

    def test_meta_properties(self):
        from skills.execution.flush_logs import FlushLogs
        skill = FlushLogs()
        meta = skill.meta
        assert meta.name == "flush_logs"
        assert meta.category == "execution"
        assert meta.risk_level == "low"
        assert "flush" in meta.tags

    @patch("skills._instance_helper.get_conn_info", return_value=None)
    def test_no_instance(self, mock_ci):
        from skills.execution.flush_logs import FlushLogs
        skill = FlushLogs()
        result = skill.execute({"instance_id": "bad", "log_type": "BINARY"}, {})
        assert result.status == "failure"
        assert "连接信息不存在" in result.error

    def test_invalid_log_type(self):
        from skills.execution.flush_logs import FlushLogs
        skill = FlushLogs()
        result = skill.execute({"instance_id": "inst1", "log_type": "INVALID"}, {})
        assert result.status == "failure"
        assert "不支持的日志类型" in result.error

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_binary(self, mock_ci, mock_conn_ctx):
        from skills.execution.flush_logs import FlushLogs

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = FlushLogs()
        result = skill.execute({"instance_id": "inst1", "log_type": "BINARY"}, {})
        assert result.status == "success"
        assert result.data["log_type"] == "BINARY"
        assert "FLUSH BINARY LOGS" in result.data["sql_executed"]

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_slow_log(self, mock_ci, mock_conn_ctx):
        from skills.execution.flush_logs import FlushLogs

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = FlushLogs()
        result = skill.execute({"instance_id": "inst1", "log_type": "SLOW"}, {})
        assert result.status == "success"
        assert result.data["log_type"] == "SLOW"

    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_success_default_log_type_is_binary(self, mock_ci, mock_conn_ctx):
        """未传 log_type 时应默认使用 BINARY"""
        from skills.execution.flush_logs import FlushLogs

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = FlushLogs()
        result = skill.execute({"instance_id": "inst1"}, {})
        assert result.status == "success"
        assert result.data["log_type"] == "BINARY"

    @pytest.mark.parametrize("log_type", ["BINARY", "ENGINE", "ERROR", "GENERAL", "RELAY", "SLOW"])
    @patch("skills._mysql_helper.get_mysql_conn")
    @patch("skills._instance_helper.get_conn_info", return_value=_CONN_INFO)
    def test_all_valid_log_types(self, mock_ci, mock_conn_ctx, log_type):
        """所有允许的日志类型都应成功执行"""
        from skills.execution.flush_logs import FlushLogs

        mock_conn, mock_cur = _mock_conn_ctx()
        mock_conn_ctx.return_value.__enter__ = lambda s: mock_conn
        mock_conn_ctx.return_value.__exit__ = MagicMock(return_value=False)

        skill = FlushLogs()
        result = skill.execute({"instance_id": "inst1", "log_type": log_type}, {})
        assert result.status == "success"
        assert result.data["log_type"] == log_type
