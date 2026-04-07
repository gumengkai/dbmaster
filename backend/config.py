"""配置读取模块：支持 config.yml + 环境变量覆盖"""
from __future__ import annotations
import os
import yaml
from pathlib import Path
from typing import Optional


_BASE_DIR = Path(__file__).parent.parent


def _load_yaml(path: Path) -> dict:
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def _deep_get(d: dict, *keys, default=None):
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k, {})
    return d if d != {} else default


class Config:
    """全局配置，支持 YAML 文件 + 环境变量覆盖"""

    def __init__(self, config_path: Optional[str] = None):
        if config_path is None:
            config_path = os.environ.get(
                "DBMASTER_CONFIG", str(_BASE_DIR / "config.yml")
            )
        self._data = _load_yaml(Path(config_path))

    # ── App ──────────────────────────────────────────────────────────────────
    @property
    def debug(self) -> bool:
        return os.environ.get("FLASK_DEBUG", str(_deep_get(self._data, "app", "debug", default=False))).lower() in ("1", "true")

    @property
    def host(self) -> str:
        return os.environ.get("FLASK_HOST", _deep_get(self._data, "app", "host", default="0.0.0.0"))

    @property
    def port(self) -> int:
        return int(os.environ.get("FLASK_PORT", _deep_get(self._data, "app", "port", default=5000)))

    @property
    def secret_key(self) -> str:
        return os.environ.get("SECRET_KEY", _deep_get(self._data, "app", "secret_key", default="dbmaster-dev-secret"))

    # ── Database ─────────────────────────────────────────────────────────────
    @property
    def mysql_config(self) -> dict:
        """返回 DBMaster 自身存储数据库的 MySQL 连接配置"""
        return {
            "host": os.environ.get("DB_HOST", _deep_get(self._data, "database", "mysql", "host", default="127.0.0.1")),
            "port": int(os.environ.get("DB_PORT", _deep_get(self._data, "database", "mysql", "port", default=3306))),
            "user": os.environ.get("DB_USER", _deep_get(self._data, "database", "mysql", "user", default="root")),
            "password": os.environ.get("DB_PASSWORD", _deep_get(self._data, "database", "mysql", "password", default="")),
            "db": os.environ.get("DB_NAME", _deep_get(self._data, "database", "mysql", "db", default="dbmaster")),
        }

    @property
    def chroma_path(self) -> str:
        raw = os.environ.get("CHROMA_PATH", _deep_get(self._data, "database", "chroma_path", default="../data/chroma"))
        p = Path(raw)
        if not p.is_absolute():
            p = _BASE_DIR / raw
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    @property
    def data_path(self) -> str:
        """数据目录路径，用于存放报告等生成的数据文件"""
        raw = os.environ.get("DATA_PATH", _deep_get(self._data, "database", "data_path", default="../data"))
        p = Path(raw)
        if not p.is_absolute():
            p = _BASE_DIR / raw
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    # ── LLM ──────────────────────────────────────────────────────────────────
    @property
    def llm_default_provider(self) -> str:
        return os.environ.get("LLM_PROVIDER", _deep_get(self._data, "llm", "default_provider", default="openai"))

    def llm_provider_config(self, provider: str) -> dict:
        return _deep_get(self._data, "llm", "providers", provider, default={})

    @property
    def openai_api_key(self) -> str:
        return os.environ.get("OPENAI_API_KEY", _deep_get(self._data, "llm", "providers", "openai", "api_key", default=""))

    @property
    def openai_base_url(self) -> str:
        return os.environ.get("OPENAI_BASE_URL", _deep_get(self._data, "llm", "providers", "openai", "base_url", default="https://api.openai.com/v1"))

    # ── Perception thresholds ─────────────────────────────────────────────────
    @property
    def thresholds(self) -> dict:
        return _deep_get(self._data, "perception", "thresholds", default={
            "slow_query_count": 10,
            "cpu_usage_pct": 80,
            "memory_usage_pct": 85,
            "connection_usage_pct": 80,
            "lock_wait_count": 5,
            "replication_lag_seconds": 30,
        })

    @property
    def check_interval_seconds(self) -> int:
        return int(_deep_get(self._data, "perception", "check_interval_seconds", default=60))

    @property
    def metrics_retention_days(self) -> int:
        return int(_deep_get(self._data, "perception", "metrics_retention_days", default=30))

    # ── Execution ─────────────────────────────────────────────────────────────
    @property
    def approval_timeout_minutes(self) -> int:
        return int(_deep_get(self._data, "execution", "approval_timeout_minutes", default=10))

    # ── Evolution ────────────────────────────────────────────────────────────
    @property
    def min_success_rate(self) -> float:
        return float(_deep_get(self._data, "evolution", "min_success_rate", default=0.6))


# 全局单例（可被测试替换）
_config: Config | None = None


def get_config(config_path: str | None = None) -> Config:
    global _config
    if _config is None:
        _config = Config(config_path)
    return _config


def reset_config():
    """测试时重置全局配置单例"""
    global _config
    _config = None
