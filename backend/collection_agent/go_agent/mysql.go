package main

import (
	"database/sql"
	"fmt"
	"strconv"

	_ "github.com/go-sql-driver/mysql"
)

// CollectMySQL 采集 MySQL 核心指标
func CollectMySQL(dsn string) ([]Metric, error) {
	db, err := sql.Open("mysql", dsn)
	if err != nil {
		return nil, fmt.Errorf("open: %w", err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)

	if err := db.Ping(); err != nil {
		return nil, fmt.Errorf("ping: %w", err)
	}

	var metrics []Metric

	// SHOW GLOBAL STATUS
	statusMap, err := showStatus(db)
	if err != nil {
		return nil, err
	}

	// SHOW GLOBAL VARIABLES（只取少数几个）
	varMap, err := showVariables(db, []string{
		"max_connections",
		"innodb_buffer_pool_size",
	})
	if err != nil {
		varMap = map[string]string{}
	}

	// 线程 / 连接
	metrics = appendFloat(metrics, statusMap, "Threads_connected", "threads_connected")
	metrics = appendFloat(metrics, statusMap, "Threads_running", "threads_running")
	metrics = appendFloat(metrics, statusMap, "Threads_cached", "threads_cached")
	metrics = appendFloat(metrics, varMap, "max_connections", "max_connections")

	// QPS 相关（累计值，供调用方计算差值）
	metrics = appendFloat(metrics, statusMap, "Questions", "questions_total")
	metrics = appendFloat(metrics, statusMap, "Com_select", "com_select")
	metrics = appendFloat(metrics, statusMap, "Com_insert", "com_insert")
	metrics = appendFloat(metrics, statusMap, "Com_update", "com_update")
	metrics = appendFloat(metrics, statusMap, "Com_delete", "com_delete")
	metrics = appendFloat(metrics, statusMap, "Queries", "queries_total")
	metrics = appendFloat(metrics, statusMap, "Uptime", "uptime_seconds")

	// 事务相关（用于 TPS 速率计算）
	metrics = appendFloat(metrics, statusMap, "Com_commit", "com_commit")
	metrics = appendFloat(metrics, statusMap, "Com_rollback", "com_rollback")

	// 慢查询
	metrics = appendFloat(metrics, statusMap, "Slow_queries", "slow_queries")

	// InnoDB 缓冲池
	metrics = appendFloat(metrics, statusMap, "Innodb_buffer_pool_reads", "innodb_buffer_pool_reads")
	metrics = appendFloat(metrics, statusMap, "Innodb_buffer_pool_read_requests", "innodb_buffer_pool_read_requests")
	metrics = appendFloat(metrics, statusMap, "Innodb_buffer_pool_pages_total", "innodb_buffer_pool_pages_total")
	metrics = appendFloat(metrics, statusMap, "Innodb_buffer_pool_pages_free", "innodb_buffer_pool_pages_free")
	metrics = appendFloat(metrics, varMap, "innodb_buffer_pool_size", "innodb_buffer_pool_size_bytes")

	// 锁等待
	metrics = appendFloat(metrics, statusMap, "Innodb_row_lock_waits", "innodb_row_lock_waits")
	metrics = appendFloat(metrics, statusMap, "Innodb_row_lock_time_avg", "innodb_row_lock_time_avg_ms")

	// 网络 IO
	metrics = appendFloat(metrics, statusMap, "Bytes_sent", "bytes_sent")
	metrics = appendFloat(metrics, statusMap, "Bytes_received", "bytes_received")

	// 临时表
	metrics = appendFloat(metrics, statusMap, "Created_tmp_disk_tables", "created_tmp_disk_tables")
	metrics = appendFloat(metrics, statusMap, "Created_tmp_tables", "created_tmp_tables")

	// innodb_buffer_pool_hit_rate：基于累计值计算全局命中率，作为兜底（每次采集必出）
	// main.go 中会用差值近期命中率覆盖（若差值有效）
	bpReads := toFloat(statusMap["Innodb_buffer_pool_reads"])
	bpReadReqs := toFloat(statusMap["Innodb_buffer_pool_read_requests"])
	if bpReadReqs > 0 {
		metrics = append(metrics, Metric{
			MetricType: "innodb_buffer_pool_hit_rate",
			Value:      round2((1 - bpReads/bpReadReqs) * 100),
		})
	}

	// 连接使用率（max_connections 查不到时用 MySQL 默认值 151 兜底）
	maxConn := toFloat(varMap["max_connections"])
	if maxConn <= 0 {
		maxConn = 151
	}
	curConn := toFloat(statusMap["Threads_connected"])
	metrics = append(metrics, Metric{
		MetricType: "connection_usage_percent",
		Value:      round2(curConn / maxConn * 100),
	})
	// 同时也补充 max_connections 到指标，供调用方参考
	metrics = append(metrics, Metric{MetricType: "max_connections", Value: maxConn})

	// SQL 操作平均耗时（performance_schema）
	stmtMetrics, err := collectStmtLatency(db)
	if err == nil {
		metrics = append(metrics, stmtMetrics...)
	}

	// MySQL 版本（字符串值放在 Extra 中，collector 会处理）
	ver, err := mysqlVersion(db)
	if err == nil {
		metrics = append(metrics, Metric{
			MetricType: "mysql_version",
			Value:      ver,
			Extra:      map[string]any{"string_value": ver},
		})
	}

	return metrics, nil
}

// collectStmtLatency 从 performance_schema 采集各语句类型平均耗时
// 若 performance_schema 未开启则静默返回空（不报错）
func collectStmtLatency(db *sql.DB) ([]Metric, error) {
	query := `SELECT event_name,
		ROUND(AVG_TIMER_WAIT/1000000000, 3) AS avg_latency_ms,
		ROUND(MAX_TIMER_WAIT/1000000000, 3) AS max_latency_ms
	FROM performance_schema.events_statements_summary_global_by_event_name
	WHERE event_name IN (
		'statement/sql/select',
		'statement/sql/insert',
		'statement/sql/update',
		'statement/sql/delete'
	)`
	rows, err := db.Query(query)
	if err != nil {
		// performance_schema 未开启或无权限，静默忽略
		return nil, nil
	}
	defer rows.Close()

	nameMap := map[string]string{
		"statement/sql/select": "select",
		"statement/sql/insert": "insert",
		"statement/sql/update": "update",
		"statement/sql/delete": "delete",
	}

	var metrics []Metric
	for rows.Next() {
		var eventName string
		var avgMs, maxMs float64
		if err := rows.Scan(&eventName, &avgMs, &maxMs); err != nil {
			continue
		}
		prefix, ok := nameMap[eventName]
		if !ok {
			continue
		}
		metrics = append(metrics,
			Metric{MetricType: prefix + "_avg_ms", Value: avgMs},
			Metric{MetricType: prefix + "_max_ms", Value: maxMs},
		)
	}
	return metrics, rows.Err()
}

// ─── helpers ────────────────────────────────────────────────────────────────

func showStatus(db *sql.DB) (map[string]string, error) {
	rows, err := db.Query("SHOW GLOBAL STATUS")
	if err != nil {
		return nil, fmt.Errorf("SHOW GLOBAL STATUS: %w", err)
	}
	defer rows.Close()
	m := map[string]string{}
	for rows.Next() {
		var k, v string
		if err := rows.Scan(&k, &v); err == nil {
			m[k] = v
		}
	}
	return m, rows.Err()
}

func showVariables(db *sql.DB, names []string) (map[string]string, error) {
	m := map[string]string{}
	for _, name := range names {
		var k, v string
		row := db.QueryRow("SHOW GLOBAL VARIABLES LIKE ?", name)
		if err := row.Scan(&k, &v); err == nil {
			m[k] = v
		}
	}
	return m, nil
}

func mysqlVersion(db *sql.DB) (string, error) {
	var ver string
	row := db.QueryRow("SELECT VERSION()")
	if err := row.Scan(&ver); err != nil {
		return "", err
	}
	return ver, nil
}

func appendFloat(metrics []Metric, m map[string]string, key, metricType string) []Metric {
	v, ok := m[key]
	if !ok {
		return metrics
	}
	f, err := strconv.ParseFloat(v, 64)
	if err != nil {
		return metrics
	}
	return append(metrics, Metric{MetricType: metricType, Value: f})
}

func toFloat(s string) float64 {
	f, _ := strconv.ParseFloat(s, 64)
	return f
}
