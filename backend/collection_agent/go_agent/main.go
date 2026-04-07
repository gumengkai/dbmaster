// DBMaster Agent — HTTP Exporter 模式（Go 实现）
// 无任何外部运行时依赖，编译为单个静态二进制。
//
// 用法:
//   dbmaster-agent [-config agent_config.yml]
//
// HTTP 接口:
//   GET /metrics  — 返回当前采集的指标 JSON
//   GET /health   — 健康检查

package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"sync"
	"time"
)

const Version = "2.1.0"

func main() {
	cfgPath := flag.String("config", "agent_config.yml", "配置文件路径")
	flag.Parse()

	cfg, err := LoadConfig(*cfgPath)
	if err != nil {
		log.Fatalf("加载配置失败: %v", err)
	}

	agent := NewAgent(cfg)
	agent.Start()

	addr := fmt.Sprintf(":%d", cfg.ListenPort)
	log.Printf("DBMaster Agent v%s 启动，监听 %s", Version, addr)
	log.Printf("  GET  /metrics               — 指标采集")
	log.Printf("  GET  /health                — 健康检查")
	log.Printf("  GET  /slow_queries/full      — 全量 PS 慢查询（初始化导入用）")
	log.Printf("  GET  /slow_queries/since     — 增量 PS 慢查询（?last_seen=<RFC3339>&min_query_time=<s>）")
	log.Printf("  GET  /sessions              — 实时会话")
	log.Printf("  POST /kill                  — Kill session")
	log.Printf("  GET  /space                 — 库表空间分析")
	log.Printf("  GET  /locks                 — 锁等待链")
	log.Printf("  GET  /long_trx              — 长事务（?min_seconds=10）")
	log.Printf("  POST /query                 — 通用只读查询")
	log.Printf("  POST /exec                  — 通用写操作（DDL/SET GLOBAL 等）")
	log.Printf("  GET  /innodb_status         — SHOW ENGINE INNODB STATUS")
	log.Printf("  GET  /replica_status        — SHOW REPLICA STATUS")

	mux := http.NewServeMux()
	mux.HandleFunc("/metrics", agent.HandleMetrics)
	mux.HandleFunc("/health", agent.HandleHealth)
	mux.HandleFunc("/slow_queries/full", agent.HandleSlowQueriesFull)
	mux.HandleFunc("/slow_queries/since", agent.HandleSlowQueriesSince)
	mux.HandleFunc("/sessions", agent.HandleSessions)
	mux.HandleFunc("/kill", agent.HandleKill)
	mux.HandleFunc("/space", agent.HandleSpace)
	mux.HandleFunc("/locks", agent.HandleLocks)
	mux.HandleFunc("/long_trx", agent.HandleLongTrx)
	mux.HandleFunc("/query", agent.HandleQuery)
	mux.HandleFunc("/exec", agent.HandleExec)
	mux.HandleFunc("/innodb_status", agent.HandleInnodbStatus)
	mux.HandleFunc("/replica_status", agent.HandleReplicaStatus)

	if err := http.ListenAndServe(addr, mux); err != nil {
		log.Fatalf("HTTP 服务启动失败: %v", err)
	}
}

// ─── Agent ────────────────────────────────────────────────────

type Agent struct {
	cfg        *Config
	mu         sync.RWMutex
	metrics    []Metric
	collAt     time.Time
	psLastSeen string // PS 增量游标：最大 LAST_SEEN 时间戳字符串（MySQL DATETIME 格式）

	// 速率计算快照（用于 QPS/TPS 增量计算）
	prevQuestions    float64
	prevCommit       float64
	prevRollback     float64
	prevComSelect    float64
	prevComInsert    float64
	prevComUpdate    float64
	prevComDelete    float64
	prevSlowQueries  float64
	prevTmpDiskTables float64
	prevTmpTables    float64
	prevBpReads      float64
	prevBpReadReqs   float64
	prevCollTime     time.Time

	// 网络 IO 速率快照
	prevNetSent uint64
	prevNetRecv uint64
	prevNetTime time.Time
}

func NewAgent(cfg *Config) *Agent {
	return &Agent{cfg: cfg}
}

// Start 启动后台定时采集
func (a *Agent) Start() {
	// 立刻采集一次，避免首次请求等待
	a.collect()
	go func() {
		ticker := time.NewTicker(time.Duration(a.cfg.CollectInterval) * time.Second)
		defer ticker.Stop()
		for range ticker.C {
			a.collect()
		}
	}()
}

func (a *Agent) collect() {
	metrics := []Metric{}

	// 主机指标
	hostMetrics, netSent, netRecv, err := CollectHost()
	if err != nil {
		log.Printf("[WARN] 主机指标采集失败: %v", err)
	} else {
		metrics = append(metrics, hostMetrics...)

		// 计算网络 IO 速率（bytes/s）
		now := time.Now()
		if !a.prevNetTime.IsZero() {
			interval := now.Sub(a.prevNetTime).Seconds()
			if interval > 0 {
				sentRate := maxf(0, float64(netSent-a.prevNetSent)/interval)
				recvRate := maxf(0, float64(netRecv-a.prevNetRecv)/interval)
				metrics = append(metrics,
					Metric{MetricType: "net_bytes_sent", Value: round2(sentRate)},
					Metric{MetricType: "net_bytes_recv", Value: round2(recvRate)},
				)
			}
		}
		a.prevNetSent = netSent
		a.prevNetRecv = netRecv
		a.prevNetTime = now
	}

	// MySQL 指标
	mysqlMetrics, err := CollectMySQL(a.cfg.MySQL.DSN())
	if err != nil {
		log.Printf("[WARN] MySQL 指标采集失败: %v", err)
	} else {
		metrics = append(metrics, mysqlMetrics...)

		// 计算 QPS/TPS 速率（增量 / 时间间隔）
		questions := metricValue(mysqlMetrics, "questions_total")
		commit := metricValue(mysqlMetrics, "com_commit")
		rollback := metricValue(mysqlMetrics, "com_rollback")
		comSelect := metricValue(mysqlMetrics, "com_select")
		comInsert := metricValue(mysqlMetrics, "com_insert")
		comUpdate := metricValue(mysqlMetrics, "com_update")
		comDelete := metricValue(mysqlMetrics, "com_delete")

		// 慢查询速率 / 临时表速率 / Buffer Pool 命中率（累计值快照，用于差值计算）
		slowQueries := metricValue(mysqlMetrics, "slow_queries")
		tmpDisk := metricValue(mysqlMetrics, "created_tmp_disk_tables")
		tmpTotal := metricValue(mysqlMetrics, "created_tmp_tables")
		bpReads := metricValue(mysqlMetrics, "innodb_buffer_pool_reads")
		bpReadReqs := metricValue(mysqlMetrics, "innodb_buffer_pool_read_requests")

		if !a.prevCollTime.IsZero() {
			interval := time.Since(a.prevCollTime).Seconds()
			if interval > 0 {
				qps := (questions - a.prevQuestions) / interval
				tps := (commit + rollback - a.prevCommit - a.prevRollback) / interval
				if qps < 0 {
					qps = 0
				}
				if tps < 0 {
					tps = 0
				}
				metrics = append(metrics,
					Metric{MetricType: "qps", Value: round2(qps)},
					Metric{MetricType: "tps", Value: round2(tps)},
					Metric{MetricType: "select_rate", Value: round2(maxf(0, (comSelect-a.prevComSelect)/interval))},
					Metric{MetricType: "insert_rate", Value: round2(maxf(0, (comInsert-a.prevComInsert)/interval))},
					Metric{MetricType: "update_rate", Value: round2(maxf(0, (comUpdate-a.prevComUpdate)/interval))},
					Metric{MetricType: "delete_rate", Value: round2(maxf(0, (comDelete-a.prevComDelete)/interval))},
					Metric{MetricType: "slow_query_rate", Value: round2(maxf(0, (slowQueries-a.prevSlowQueries)/interval))},
					Metric{MetricType: "tmp_disk_table_rate", Value: round2(maxf(0, (tmpDisk-a.prevTmpDiskTables)/interval))},
					Metric{MetricType: "tmp_table_rate", Value: round2(maxf(0, (tmpTotal-a.prevTmpTables)/interval))},
				)
				// 近期 Buffer Pool 命中率（基于差值）：替换 mysql.go 中的累计值版本，使近期命中率更准确
				dReqs := bpReadReqs - a.prevBpReadReqs
				if dReqs > 0 {
					dReads := bpReads - a.prevBpReads
					hitRate := (1 - dReads/dReqs) * 100
					metrics = replaceMetric(metrics, "innodb_buffer_pool_hit_rate", round2(hitRate))
				}
			}
		}

		// 更新快照
		a.prevQuestions = questions
		a.prevCommit = commit
		a.prevRollback = rollback
		a.prevComSelect = comSelect
		a.prevComInsert = comInsert
		a.prevComUpdate = comUpdate
		a.prevComDelete = comDelete
		a.prevSlowQueries = slowQueries
		a.prevTmpDiskTables = tmpDisk
		a.prevTmpTables = tmpTotal
		a.prevBpReads = bpReads
		a.prevBpReadReqs = bpReadReqs
		a.prevCollTime = time.Now()
	}

	// 慢日志采集已迁移到 performance_schema，通过 /slow_queries/since 接口按需拉取。
	// SlowLogPath 保留以便旧版本回滚，不再在 collect() 中读取文件。

	a.mu.Lock()
	a.metrics = metrics
	a.collAt = time.Now()
	a.mu.Unlock()

	log.Printf("指标刷新完成，共 %d 条", len(metrics))
}

func (a *Agent) HandleMetrics(w http.ResponseWriter, r *http.Request) {
	a.mu.RLock()
	metrics := make([]Metric, len(a.metrics))
	copy(metrics, a.metrics)
	collAt := a.collAt
	a.mu.RUnlock()

	resp := map[string]any{
		"collected_at": collAt.UTC().Format(time.RFC3339),
		"version":      Version,
		"metrics":      metrics,
	}
	writeJSON(w, http.StatusOK, resp)
}

func (a *Agent) HandleHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"ok":      true,
		"version": Version,
	})
}

// HandleSlowQueriesFull 和 HandleSlowQueriesSince 已迁移到 ps_slowquery.go
// （基于 performance_schema.events_statements_summary_by_digest）

// ─── 工具 ─────────────────────────────────────────────────────

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(v); err != nil {
		log.Printf("JSON 编码失败: %v", err)
	}
}

// metricValue 从指标列表中查找指定 MetricType 的 float64 值
func metricValue(metrics []Metric, metricType string) float64 {
	for _, m := range metrics {
		if m.MetricType == metricType {
			switch v := m.Value.(type) {
			case float64:
				return v
			case int:
				return float64(v)
			}
		}
	}
	return 0
}

func maxf(a, b float64) float64 {
	if a > b {
		return a
	}
	return b
}

// replaceMetric 将列表中第一个匹配 metricType 的条目的值替换为 newVal；
// 若未找到则 append 一条新指标。用于差值版本覆盖累计值版本。
func replaceMetric(metrics []Metric, metricType string, newVal float64) []Metric {
	for i, m := range metrics {
		if m.MetricType == metricType {
			metrics[i].Value = newVal
			return metrics
		}
	}
	return append(metrics, Metric{MetricType: metricType, Value: newVal})
}

// Metric 是统一的指标结构，与 Python 版保持一致
type Metric struct {
	MetricType string `json:"metric_type"`
	Value      any    `json:"value"`
	Extra      any    `json:"extra,omitempty"`
}

// ─── 配置 ─────────────────────────────────────────────────────

// LoadConfig 从 YAML 文件加载配置，不存在时返回默认值
func LoadConfig(path string) (*Config, error) {
	cfg := DefaultConfig()
	data, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			log.Printf("[WARN] 配置文件 %s 不存在，使用默认配置", path)
			return cfg, nil
		}
		return nil, err
	}
	if err := parseYAML(data, cfg); err != nil {
		return nil, fmt.Errorf("解析配置失败: %w", err)
	}
	return cfg, nil
}
