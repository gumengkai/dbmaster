package main

import (
	"database/sql"
	"fmt"
	"log"
	"net/http"
	"time"

	_ "github.com/go-sql-driver/mysql"
)

// CollectPSDigestQueries 从 performance_schema.events_statements_summary_by_digest 采集慢查询聚合数据。
// lastSeen: 上次采集时间（"2006-01-02 15:04:05" 格式），空串表示全量采集。
// slowThresholdSec: 慢查询阈值（秒），即 @@slow_query_time 值。
// 返回: queries 列表、新的最大 LAST_SEEN 字符串、错误。
func CollectPSDigestQueries(dsn string, lastSeen string, slowThresholdSec float64) ([]map[string]any, string, error) {
	db, err := sql.Open("mysql", dsn)
	if err != nil {
		return nil, lastSeen, fmt.Errorf("open db: %w", err)
	}
	defer db.Close()
	db.SetMaxOpenConns(2)
	db.SetConnMaxLifetime(10 * time.Second)

	// 增量游标：若 lastSeen 为空则取一个极早时间以获取全量
	since := lastSeen
	if since == "" {
		since = "1970-01-01 00:00:00"
	}

	query := `
SELECT
  COALESCE(SCHEMA_NAME, '') AS db,
  COALESCE(DIGEST, '')      AS digest,
  COALESCE(DIGEST_TEXT, '') AS digest_text,
  COUNT_STAR                AS count_star,
  SUM_TIMER_WAIT / 1e12     AS query_time_total,
  AVG_TIMER_WAIT / 1e12     AS query_time_avg,
  MAX_TIMER_WAIT / 1e12     AS query_time_max,
  SUM_LOCK_TIME  / 1e12     AS lock_time_total,
  SUM_ROWS_SENT             AS rows_sent_total,
  SUM_ROWS_EXAMINED         AS rows_examined_total,
  SUM_ROWS_AFFECTED         AS rows_affected_total,
  SUM_NO_INDEX_USED         AS no_index_used,
  SUM_CREATED_TMP_DISK_TABLES AS tmp_disk_tables,
  SUM_CREATED_TMP_TABLES    AS tmp_tables,
  COALESCE(DATE_FORMAT(CONVERT_TZ(FIRST_SEEN, @@time_zone, '+00:00'), '%Y-%m-%dT%H:%i:%sZ'), '') AS first_seen,
  COALESCE(DATE_FORMAT(CONVERT_TZ(LAST_SEEN,  @@time_zone, '+00:00'), '%Y-%m-%dT%H:%i:%sZ'), '') AS last_seen,
  COALESCE(QUERY_SAMPLE_TEXT, '') AS sql_sample,
  COALESCE(DATE_FORMAT(CONVERT_TZ(QUERY_SAMPLE_SEEN, @@time_zone, '+00:00'), '%Y-%m-%dT%H:%i:%sZ'), '') AS sample_seen
FROM events_statements_summary_by_digest
WHERE DIGEST IS NOT NULL
  AND AVG_TIMER_WAIT / 1e12 >= ?
  AND LAST_SEEN > CONVERT_TZ(?, '+00:00', @@time_zone)
ORDER BY SUM_TIMER_WAIT DESC
LIMIT 500`

	rows, err := db.Query(query, slowThresholdSec, since)
	if err != nil {
		return nil, lastSeen, fmt.Errorf("query ps digest: %w", err)
	}
	defer rows.Close()

	var queries []map[string]any
	newLastSeen := lastSeen

	for rows.Next() {
		var (
			dbName         string
			digest         string
			digestText     string
			countStar      int64
			queryTimeTotal float64
			queryTimeAvg   float64
			queryTimeMax   float64
			lockTimeTotal  float64
			rowsSentTotal  int64
			rowsExamTotal  int64
			rowsAffTotal   int64
			noIndexUsed    int64
			tmpDisk        int64
			tmpTables      int64
			firstSeen      string
			lastSeenStr    string
			sqlSample      string
			sampleSeen     string
		)
		if err := rows.Scan(
			&dbName, &digest, &digestText,
			&countStar, &queryTimeTotal, &queryTimeAvg, &queryTimeMax,
			&lockTimeTotal, &rowsSentTotal, &rowsExamTotal, &rowsAffTotal,
			&noIndexUsed, &tmpDisk, &tmpTables,
			&firstSeen, &lastSeenStr,
			&sqlSample, &sampleSeen,
		); err != nil {
			log.Printf("[WARN] PS digest scan error: %v", err)
			continue
		}

		// 平均值计算（兼容旧字段格式）
		var lockTimeAvg, rowsSentAvg, rowsExamAvg float64
		if countStar > 0 {
			lockTimeAvg = lockTimeTotal / float64(countStar)
			rowsSentAvg = float64(rowsSentTotal) / float64(countStar)
			rowsExamAvg = float64(rowsExamTotal) / float64(countStar)
		}

		q := map[string]any{
			"db":              dbName,
			"digest":          digest,
			"digest_text":     digestText,
			"sql":             sqlSample,
			"count_star":      countStar,
			"query_time":      queryTimeAvg,   // 平均耗时（兼容现有 query_time 字段）
			"query_time_total": queryTimeTotal,
			"query_time_max":  queryTimeMax,
			"lock_time":       lockTimeAvg,    // 平均锁等待（兼容旧字段）
			"lock_time_total": lockTimeTotal,
			"rows_sent":       rowsSentAvg,
			"rows_examined":   rowsExamAvg,
			"rows_affected":   float64(rowsAffTotal) / float64(max64(countStar, 1)),
			"no_index_used":   noIndexUsed,
			"tmp_disk_tables": tmpDisk,
			"tmp_tables":      tmpTables,
			"first_seen":      firstSeen,
			"last_seen":       lastSeenStr,
			"time":            lastSeenStr, // 兼容 _ts_from_query
		}
		queries = append(queries, q)

		// 跟踪最大 LAST_SEEN
		if lastSeenStr > newLastSeen {
			newLastSeen = lastSeenStr
		}
	}
	if err := rows.Err(); err != nil {
		return queries, newLastSeen, fmt.Errorf("rows iteration: %w", err)
	}

	return queries, newLastSeen, nil
}

// getSlowQueryThreshold 从 MySQL 读取 @@slow_query_time，失败时返回默认值 1.0
func getSlowQueryThreshold(dsn string) float64 {
	db, err := sql.Open("mysql", dsn)
	if err != nil {
		return 1.0
	}
	defer db.Close()
	var val float64
	if err := db.QueryRow("SELECT @@slow_query_time").Scan(&val); err != nil {
		return 1.0
	}
	return val
}

// max64 返回两个 int64 中的较大值
func max64(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}

// HandleSlowQueriesFull 全量拉取（lastSeen=""，返回所有超阈值 DIGEST）
func (a *Agent) HandleSlowQueriesFull(w http.ResponseWriter, r *http.Request) {
	threshold := getSlowQueryThreshold(a.cfg.MySQL.PSDSN())
	queries, newOffset, err := CollectPSDigestQueries(a.cfg.MySQL.PSDSN(), "", threshold)
	errMsg := ""
	if err != nil {
		log.Printf("[WARN] PS全量采集失败: %v", err)
		errMsg = err.Error()
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"queries":    queries,
		"new_offset": newOffset,
		"total":      len(queries),
		"error":      errMsg,
	})
}

// HandleSlowQueriesSince 增量拉取，参数 ?last_seen=<RFC3339>&min_query_time=<seconds>
func (a *Agent) HandleSlowQueriesSince(w http.ResponseWriter, r *http.Request) {
	lastSeen := r.URL.Query().Get("last_seen")
	// 若传来的是 RFC3339（含T和Z），尝试转为 MySQL DATETIME 格式
	if lastSeen != "" {
		if t, err := time.Parse(time.RFC3339, lastSeen); err == nil {
			lastSeen = t.UTC().Format("2006-01-02 15:04:05")
		}
		// 也接受 "2006-01-02T15:04:05Z" 无毫秒格式（上面已覆盖）
	}

	threshold := getSlowQueryThreshold(a.cfg.MySQL.PSDSN())
	// 允许前端覆盖阈值
	if s := r.URL.Query().Get("min_query_time"); s != "" {
		var v float64
		if _, err := fmt.Sscanf(s, "%f", &v); err == nil && v >= 0 {
			threshold = v
		}
	}

	queries, newOffset, err := CollectPSDigestQueries(a.cfg.MySQL.PSDSN(), lastSeen, threshold)
	errMsg := ""
	if err != nil {
		log.Printf("[WARN] PS增量采集失败: %v", err)
		errMsg = err.Error()
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"queries":    queries,
		"new_offset": newOffset,
		"total":      len(queries),
		"error":      errMsg,
	})
}
