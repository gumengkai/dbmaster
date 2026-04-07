package main

import (
	"fmt"
	"strings"

	"gopkg.in/yaml.v3"
)

// Config 是 agent_config.yml 的结构
type Config struct {
	ListenPort      int         `yaml:"listen_port"`
	CollectInterval int         `yaml:"collect_interval"`
	MySQL           MySQLConfig `yaml:"mysql"`
	SlowLogPath     string      `yaml:"slow_log_path"`
}

type MySQLConfig struct {
	Host     string `yaml:"host"`
	Port     int    `yaml:"port"`
	User     string `yaml:"user"`
	Password string `yaml:"password"`
}

// DSN 返回 go-sql-driver 格式的 DSN（不指定数据库，供 SHOW STATUS 等通用查询使用）
func (m *MySQLConfig) DSN() string {
	return fmt.Sprintf("%s:%s@tcp(%s:%d)/", m.User, m.Password, m.Host, m.Port)
}

// PSDSN 返回连接 performance_schema 数据库的 DSN，开启 parseTime 以正确解析时间列
func (m *MySQLConfig) PSDSN() string {
	return fmt.Sprintf("%s:%s@tcp(%s:%d)/performance_schema?parseTime=true", m.User, m.Password, m.Host, m.Port)
}

// DefaultConfig 返回合理的默认值
func DefaultConfig() *Config {
	return &Config{
		ListenPort:      9877,
		CollectInterval: 30,
		MySQL: MySQLConfig{
			Host: "127.0.0.1",
			Port: 3306,
			User: "root",
		},
	}
}

// parseYAML 解析 YAML 数据到 cfg，缺失字段保持默认值
func parseYAML(data []byte, cfg *Config) error {
	// yaml.v3 会将字符串 "true"/"false" 解析为 bool，直接 Unmarshal 到结构体即可
	if err := yaml.Unmarshal(data, cfg); err != nil {
		return err
	}
	// 补齐零值为合理默认值
	if cfg.ListenPort == 0 {
		cfg.ListenPort = 9877
	}
	if cfg.CollectInterval == 0 {
		cfg.CollectInterval = 30
	}
	if strings.TrimSpace(cfg.MySQL.Host) == "" {
		cfg.MySQL.Host = "127.0.0.1"
	}
	if cfg.MySQL.Port == 0 {
		cfg.MySQL.Port = 3306
	}
	if strings.TrimSpace(cfg.MySQL.User) == "" {
		cfg.MySQL.User = "root"
	}
	return nil
}
