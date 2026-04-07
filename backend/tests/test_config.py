# test_config.py
"""Config 模块测试"""
import os
import tempfile
import yaml
import pytest
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import Config, get_config, reset_config, _deep_get, _load_yaml


class TestDeepGet:
    def test_simple_key(self):
        assert _deep_get({"a": 1}, "a") == 1

    def test_nested_keys(self):
        assert _deep_get({"a": {"b": {"c": 3}}}, "a", "b", "c") == 3

    def test_missing_key_returns_default(self):
        assert _deep_get({"a": 1}, "b", default="x") == "x"

    def test_non_dict_returns_default(self):
        assert _deep_get({"a": "string"}, "a", "b", default=None) is None

    def test_empty_dict_returns_default(self):
        assert _deep_get({}, "a", default=42) == 42


class TestLoadYaml:
    def test_existing_file(self, tmp_path):
        f = tmp_path / "test.yml"
        f.write_text("key: value\n")
        assert _load_yaml(f) == {"key": "value"}

    def test_nonexistent_file(self, tmp_path):
        assert _load_yaml(tmp_path / "nope.yml") == {}

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.yml"
        f.write_text("")
        assert _load_yaml(f) == {}


class TestConfig:
    def test_defaults_with_no_file(self, tmp_path):
        cfg = Config(str(tmp_path / "nonexist.yml"))
        assert cfg.host == "0.0.0.0"
        assert cfg.port == 5000
        assert cfg.debug is False
        assert cfg.secret_key == "dbmaster-dev-secret"
        assert cfg.llm_default_provider == "openai"

    def test_from_yaml(self, tmp_path):
        f = tmp_path / "cfg.yml"
        f.write_text(yaml.dump({
            "app": {"debug": True, "host": "127.0.0.1", "port": 8080, "secret_key": "s"},
            "llm": {"default_provider": "ollama"},
            "perception": {"check_interval_seconds": 120, "metrics_retention_days": 7},
            "execution": {"approval_timeout_minutes": 5},
            "evolution": {"min_success_rate": 0.8},
        }))
        cfg = Config(str(f))
        assert cfg.debug is True
        assert cfg.host == "127.0.0.1"
        assert cfg.port == 8080
        assert cfg.secret_key == "s"
        assert cfg.llm_default_provider == "ollama"
        assert cfg.check_interval_seconds == 120
        assert cfg.metrics_retention_days == 7
        assert cfg.approval_timeout_minutes == 5
        assert cfg.min_success_rate == 0.8

    def test_env_overrides(self, monkeypatch, tmp_path):
        cfg = Config(str(tmp_path / "nope.yml"))
        monkeypatch.setenv("FLASK_DEBUG", "1")
        monkeypatch.setenv("FLASK_HOST", "1.2.3.4")
        monkeypatch.setenv("FLASK_PORT", "9999")
        monkeypatch.setenv("SECRET_KEY", "env-sec")
        monkeypatch.setenv("LLM_PROVIDER", "qwen")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        monkeypatch.setenv("OPENAI_BASE_URL", "https://example.com/v1")
        assert cfg.debug is True
        assert cfg.host == "1.2.3.4"
        assert cfg.port == 9999
        assert cfg.secret_key == "env-sec"
        assert cfg.llm_default_provider == "qwen"
        assert cfg.openai_api_key == "sk-test"
        assert cfg.openai_base_url == "https://example.com/v1"

    def test_chroma_path_relative(self, tmp_path):
        f = tmp_path / "cfg.yml"
        f.write_text(yaml.dump({"database": {"chroma_path": str(tmp_path / "chroma")}}))
        cfg = Config(str(f))
        assert "chroma" in cfg.chroma_path

    def test_thresholds_default(self, tmp_path):
        cfg = Config(str(tmp_path / "nope.yml"))
        t = cfg.thresholds
        assert t["slow_query_count"] == 10
        assert t["cpu_usage_pct"] == 80

    def test_llm_provider_config(self, tmp_path):
        f = tmp_path / "cfg.yml"
        f.write_text(yaml.dump({"llm": {"providers": {"openai": {"api_key": "k"}}}}))
        cfg = Config(str(f))
        assert cfg.llm_provider_config("openai") == {"api_key": "k"}
        assert cfg.llm_provider_config("nonexist") == {}

    def test_env_var_config_path(self, monkeypatch, tmp_path):
        f = tmp_path / "env_cfg.yml"
        f.write_text(yaml.dump({"app": {"port": 7777}}))
        monkeypatch.setenv("DBMASTER_CONFIG", str(f))
        cfg = Config()
        assert cfg.port == 7777


class TestGetConfig:
    def test_singleton(self, tmp_path):
        reset_config()
        c1 = get_config(str(tmp_path / "nope.yml"))
        c2 = get_config()
        assert c1 is c2

    def test_reset(self, tmp_path):
        reset_config()
        c1 = get_config(str(tmp_path / "nope.yml"))
        reset_config()
        c2 = get_config(str(tmp_path / "nope.yml"))
        assert c1 is not c2
