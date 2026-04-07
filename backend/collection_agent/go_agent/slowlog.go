package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

// SlowQueryEntry 代表一条慢查询记录
type SlowQueryEntry struct {
	Time         string  // 查询时间（ISO8601）
	QueryTime    float64 // 执行耗时（秒）
	LockTime     float64 // 锁等待时间（秒）
	RowsSent     int     // 返回行数
	RowsExamined int     // 扫描行数
	RowsAffected int     // 影响行数（log_slow_extra=ON）
	ThreadID     int     // 线程 ID（log_slow_extra=ON）
	Db           string  // 数据库名（log_slow_extra=ON，# Db: 行）
	SQL          string  // SQL 语句
	UserHost     string  // 用户@主机
}

// CollectSlowLog 读取 MySQL 慢日志文件，返回上次读取位置之后的新条目
// offset 是上次读到的字节偏移量，返回新的偏移量和解析出的条目列表
func CollectSlowLog(path string, lastOffset int64) ([]Metric, int64, error) {
	if path == "" {
		return nil, lastOffset, nil
	}

	f, err := os.Open(path)
	if err != nil {
		if os.IsNotExist(err) {
			return nil, 0, nil
		}
		return nil, lastOffset, fmt.Errorf("open slow log: %w", err)
	}
	defer f.Close()

	// 获取当前文件大小，检测日志轮转
	stat, err := f.Stat()
	if err != nil {
		return nil, lastOffset, err
	}
	if stat.Size() < lastOffset {
		// 文件被轮转，从头开始
		lastOffset = 0
	}

	if _, err := f.Seek(lastOffset, 0); err != nil {
		return nil, lastOffset, err
	}

	var entries []SlowQueryEntry
	var current SlowQueryEntry
	var sqlLines []string
	inEntry := false  // 已遇到 # Time: 或 # User@Host:，正在解析一条记录
	inSQL := false    // 已遇到 SET timestamp=，后续非注释行为 SQL 正文
	currentDb := ""   // 跨条目持久跟踪当前库名（use db; 只在切换时出现）

	scanner := bufio.NewScanner(f)
	scanner.Buffer(make([]byte, 1024*1024), 1024*1024) // 1MB 行缓冲
	for scanner.Scan() {
		line := scanner.Text()

		if strings.HasPrefix(line, "# Time:") {
			// 保存上一条
			if inEntry && current.QueryTime > 0 && len(sqlLines) > 0 {
				current.SQL = strings.TrimSpace(strings.Join(sqlLines, " "))
				entries = append(entries, current)
			}
			current = SlowQueryEntry{Db: currentDb} // 继承当前库名
			sqlLines = nil
			inEntry = true
			inSQL = false
			// # Time: 2025-03-25T10:00:00.000000Z
			ts := strings.TrimSpace(strings.TrimPrefix(line, "# Time:"))
			current.Time = ts
		} else if strings.HasPrefix(line, "# User@Host:") {
			// 有些版本没有 # Time: 行，直接以 User@Host 开始
			if inEntry && current.QueryTime > 0 && len(sqlLines) > 0 {
				current.SQL = strings.TrimSpace(strings.Join(sqlLines, " "))
				entries = append(entries, current)
				current = SlowQueryEntry{Db: currentDb}
				sqlLines = nil
				inSQL = false
			}
			if !inEntry {
				inEntry = true
				inSQL = false
			}
			current.UserHost = strings.TrimSpace(strings.TrimPrefix(line, "# User@Host:"))
		} else if strings.HasPrefix(line, "# Query_time:") {
			parseQueryStats(line, &current)
		} else if strings.HasPrefix(line, "# Db:") {
			// log_slow_extra=ON 时记录数据库名
			current.Db = strings.TrimSpace(strings.TrimPrefix(line, "# Db:"))
		} else if strings.HasPrefix(line, "SET timestamp=") {
			// SET timestamp=<unix_seconds>; 用日志记录的精确执行时间（优先于 # Time:）
			val := strings.TrimSuffix(strings.TrimPrefix(line, "SET timestamp="), ";")
			if ts, err := strconv.ParseInt(strings.TrimSpace(val), 10, 64); err == nil {
				current.Time = time.Unix(ts, 0).UTC().Format(time.RFC3339)
			}
			inSQL = true // SET timestamp= 之后才是 SQL 正文
		} else if strings.HasPrefix(line, "# ") {
			// 其他 # 注释行（log_slow_extra 额外字段等），跳过
			continue
		} else if strings.HasPrefix(line, "use ") {
			// use slow_test; 解析当前数据库名，同步更新持久变量和当前条目
			db := strings.TrimSpace(strings.TrimSuffix(strings.TrimPrefix(line, "use "), ";"))
			if db != "" {
				currentDb = db
				current.Db = db
			}
		} else if inEntry && inSQL && line != "" {
			// 只收集 SET timestamp= 之后的非注释非空行作为 SQL 正文
			sqlLines = append(sqlLines, line)
		}
	}
	// 保存最后一条
	if inEntry && current.QueryTime > 0 && len(sqlLines) > 0 {
		current.SQL = strings.TrimSpace(strings.Join(sqlLines, " "))
		entries = append(entries, current)
	}

	newOffset, _ := f.Seek(0, 1) // 当前读取位置

	// 转换为 Metric 列表
	var metrics []Metric
	for _, e := range entries {
		ts := e.Time
		if ts == "" {
			ts = time.Now().UTC().Format(time.RFC3339)
		}
		metrics = append(metrics, Metric{
			MetricType: "slow_query",
			Value:      e.QueryTime,
			Extra: map[string]any{
				"sql":           e.SQL,
				"lock_time":     e.LockTime,
				"rows_sent":     e.RowsSent,
				"rows_examined": e.RowsExamined,
				"rows_affected": e.RowsAffected,
				"thread_id":     e.ThreadID,
				"db":            e.Db,
				"user_host":     e.UserHost,
				"query_time":    e.QueryTime,
				"time":          ts,
			},
		})
	}

	return metrics, newOffset, nil
}

func parseQueryStats(line string, e *SlowQueryEntry) {
	// # Query_time: 1.234567  Lock_time: 0.000123 Rows_sent: 10  Rows_examined: 1000
	parts := strings.Fields(line)
	for i, p := range parts {
		switch p {
		case "Query_time:":
			if i+1 < len(parts) {
				e.QueryTime, _ = strconv.ParseFloat(parts[i+1], 64)
			}
		case "Lock_time:":
			if i+1 < len(parts) {
				e.LockTime, _ = strconv.ParseFloat(parts[i+1], 64)
			}
		case "Rows_sent:":
			if i+1 < len(parts) {
				v, _ := strconv.Atoi(parts[i+1])
				e.RowsSent = v
			}
		case "Rows_examined:":
			if i+1 < len(parts) {
				v, _ := strconv.Atoi(parts[i+1])
				e.RowsExamined = v
			}
		case "Rows_affected:":
			if i+1 < len(parts) {
				v, _ := strconv.Atoi(parts[i+1])
				e.RowsAffected = v
			}
		case "Thread_id:":
			if i+1 < len(parts) {
				v, _ := strconv.Atoi(parts[i+1])
				e.ThreadID = v
			}
		}
	}
}
