package main

import (
	"database/sql"
	"net/http"

	"github.com/shirou/gopsutil/v3/disk"
	_ "github.com/go-sql-driver/mysql"
)

// TableSpaceRow 单张表的空间信息
type TableSpaceRow struct {
	TableSchema string  `json:"table_schema"`
	TableName   string  `json:"table_name"`
	TableRows   int64   `json:"table_rows"`
	TotalMB     float64 `json:"total_mb"`
	DataMB      float64 `json:"data_mb"`
	IndexMB     float64 `json:"index_mb"`
}

// NoPKTable 无主键表
type NoPKTable struct {
	TableSchema string `json:"table_schema"`
	TableName   string `json:"table_name"`
}

// HandleSpace GET /space — 库表空间分析
func (a *Agent) HandleSpace(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"error": "method not allowed"})
		return
	}

	db, err := sql.Open("mysql", a.cfg.MySQL.DSN())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer db.Close()
	db.SetMaxOpenConns(1)

	// 1. Top 50 库表（按总大小倒序，排除系统库）
	tables, err := queryTopTables(db)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	// 2. 无主键表
	noPKTables, err := queryNoPKTables(db)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	// 3. 磁盘状态（复用 host.go 的 disk.Usage）
	var diskUsagePct float64
	var diskFreeGB float64
	if diskStat, err := disk.Usage("/"); err == nil {
		diskUsagePct = round2(diskStat.UsedPercent)
		diskFreeGB = round2(float64(diskStat.Free) / 1024 / 1024 / 1024)
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"disk_usage_pct": diskUsagePct,
		"disk_free_gb":   diskFreeGB,
		"tables":         tables,
		"no_pk_tables":   noPKTables,
	})
}

func queryTopTables(db *sql.DB) ([]TableSpaceRow, error) {
	query := `SELECT table_schema, table_name, COALESCE(table_rows,0),
		ROUND((data_length+index_length)/1024/1024,2) AS total_mb,
		ROUND(data_length/1024/1024,2) AS data_mb,
		ROUND(index_length/1024/1024,2) AS index_mb
	FROM information_schema.TABLES
	WHERE table_schema NOT IN ('mysql','information_schema','performance_schema','sys')
	  AND table_type = 'BASE TABLE'
	ORDER BY (data_length+index_length) DESC
	LIMIT 50`

	rows, err := db.Query(query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var result []TableSpaceRow
	for rows.Next() {
		var t TableSpaceRow
		if err := rows.Scan(&t.TableSchema, &t.TableName, &t.TableRows, &t.TotalMB, &t.DataMB, &t.IndexMB); err != nil {
			continue
		}
		result = append(result, t)
	}
	if result == nil {
		result = []TableSpaceRow{}
	}
	return result, rows.Err()
}

func queryNoPKTables(db *sql.DB) ([]NoPKTable, error) {
	query := `SELECT t.table_schema, t.table_name
	FROM information_schema.TABLES t
	WHERE t.table_schema NOT IN ('mysql','information_schema','performance_schema','sys')
	  AND t.table_type = 'BASE TABLE'
	  AND NOT EXISTS (
	    SELECT 1 FROM information_schema.TABLE_CONSTRAINTS c
	    WHERE c.table_schema = t.table_schema
	      AND c.table_name = t.table_name
	      AND c.constraint_type = 'PRIMARY KEY'
	  )
	ORDER BY t.table_schema, t.table_name`

	rows, err := db.Query(query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var result []NoPKTable
	for rows.Next() {
		var t NoPKTable
		if err := rows.Scan(&t.TableSchema, &t.TableName); err != nil {
			continue
		}
		result = append(result, t)
	}
	if result == nil {
		result = []NoPKTable{}
	}
	return result, rows.Err()
}
