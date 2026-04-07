# test_db.py
"""MySQL 数据库模块测试"""
import os
import sys
import pytest
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models.db import fetchall, fetchone, execute


class TestInitDb:
    def test_creates_tables(self, test_db):
        """验证建表 DDL 已成功执行"""
        # 查询 information_schema 确认表存在
        rows = fetchall(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name IN ('instances','metrics','incidents','skills')"
        )
        table_names = {r["table_name"] for r in rows}
        assert "instances" in table_names
        assert "metrics" in table_names
        assert "incidents" in table_names
        assert "skills" in table_names


class TestGetConn:
    def test_auto_commit(self, test_db):
        inst_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        execute(
            "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (inst_id, "t", "h", 3306, "u", "p", "active", 100, now, now),
        )
        row = fetchone("SELECT id FROM instances WHERE id=?", (inst_id,))
        assert row is not None
        # cleanup
        execute("DELETE FROM instances WHERE id=?", (inst_id,))


class TestCrudHelpers:
    def test_fetchall_returns_list(self, test_db):
        rows = fetchall("SELECT 1 AS n")
        assert isinstance(rows, list)

    def test_execute_and_fetchone(self, test_db):
        inst_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        execute(
            "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (inst_id, "test", "host", 3306, "u", "p", "active", 100, now, now),
        )
        row = fetchone("SELECT * FROM instances WHERE id=?", (inst_id,))
        assert row["name"] == "test"
        assert row["host"] == "host"
        # cleanup
        execute("DELETE FROM instances WHERE id=?", (inst_id,))

    def test_fetchone_missing(self, test_db):
        row = fetchone("SELECT * FROM instances WHERE id=?", ("nope",))
        assert row is None
