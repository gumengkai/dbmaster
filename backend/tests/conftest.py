"""测试公共 fixtures"""
import sys
import os
import tempfile
import json
import pytest

# 确保 backend/ 在 sys.path 中
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import Config, reset_config
from models.db import init_db, get_conn
from models.chroma import init_chroma, reset_client
from core.event_bus import EventBus, reset_event_bus
from skills.registry import SkillRegistry, reset_registry


@pytest.fixture(autouse=True)
def _reset_globals():
    """每个测试后重置全局单例"""
    yield
    reset_config()
    reset_event_bus()
    reset_registry()
    reset_client()


@pytest.fixture
def tmp_dir():
    """创建临时目录"""
    with tempfile.TemporaryDirectory() as d:
        yield d


@pytest.fixture
def test_config(tmp_dir):
    """测试用配置"""
    cfg = Config.__new__(Config)
    cfg._data = {
        "app": {"debug": True, "host": "127.0.0.1", "port": 5001, "secret_key": "test-secret"},
        "database": {
            "mysql": {
                "host": os.environ.get("TEST_DB_HOST", "127.0.0.1"),
                "port": int(os.environ.get("TEST_DB_PORT", 3306)),
                "user": os.environ.get("TEST_DB_USER", "root"),
                "password": os.environ.get("TEST_DB_PASSWORD", ""),
                "db": os.environ.get("TEST_DB_NAME", "dbmaster_test"),
            },
            "chroma_path": os.path.join(tmp_dir, "chroma"),
        },
        "llm": {"default_provider": "mock", "providers": {}},
        "perception": {
            "thresholds": {
                "slow_query_count": 10,
                "cpu_usage_pct": 80,
                "memory_usage_pct": 85,
                "connection_usage_pct": 80,
                "lock_wait_count": 5,
                "replication_lag_seconds": 30,
            },
            "check_interval_seconds": 60,
            "metrics_retention_days": 30,
        },
        "execution": {"approval_timeout_minutes": 1},
        "evolution": {"min_success_rate": 0.6},
    }
    return cfg


@pytest.fixture
def test_db(test_config):
    """初始化测试 MySQL 数据库"""
    init_db(test_config.mysql_config)
    return test_config.mysql_config


@pytest.fixture
def test_chroma(test_config):
    """初始化测试 ChromaDB"""
    client = init_chroma(test_config.chroma_path)
    return client


@pytest.fixture
def event_bus():
    bus = EventBus()
    return bus


@pytest.fixture
def skill_registry(test_db):
    """带自动发现的 SkillRegistry"""
    registry = SkillRegistry()
    registry.discover_and_load()
    return registry


@pytest.fixture
def sample_instance_id(test_db):
    """创建一个示例实例，返回 ID"""
    import uuid
    from datetime import datetime, timezone
    inst_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    from models import db as db_mod
    db_mod.execute(
        "INSERT INTO instances(id,name,host,port,username,password,status,health_score,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (inst_id, "test-instance", "101.43.96.94", 3306, "root", "C#t+>gNg9poD", "active", 100, now, now),
    )
    return inst_id


@pytest.fixture
def sample_incident(test_db, sample_instance_id):
    """创建一个示例告警"""
    import uuid
    from datetime import datetime, timezone
    from models import db as db_mod
    incident_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    db_mod.execute(
        "INSERT INTO incidents(id,instance_id,title,description,severity,status,trigger_metrics,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (incident_id, sample_instance_id, "慢查询数量超阈值", "slow_queries = 25 > 10",
         "medium", "open", json.dumps({"slow_queries": 25}), now, now),
    )
    return {"id": incident_id, "instance_id": sample_instance_id}


@pytest.fixture
def flask_app(test_config, test_db, test_chroma):
    """创建测试用 Flask app"""
    from app import create_app
    # 临时覆盖全局 config
    import config as cfg_mod
    cfg_mod._config = test_config
    app = create_app(skip_agents=True)
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(flask_app):
    """Flask 测试客户端"""
    return flask_app.test_client()
