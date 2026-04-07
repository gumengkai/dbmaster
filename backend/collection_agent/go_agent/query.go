package main

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"strings"

	_ "github.com/go-sql-driver/mysql"
)

// QueryRequest POST /query — 通用只读查询（供诊断/感知工具调用）
type QueryRequest struct {
	SQL    string `json:"sql"`
	Params []any  `json:"params"`
}

// ExecRequest POST /exec — 通用写操作（DDL / SET GLOBAL / KILL 等）
type ExecRequest struct {
	SQL    string `json:"sql"`
	Params []any  `json:"params"`
}

// HandleQuery POST /query
func (a *Agent) HandleQuery(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"error": "method not allowed"})
		return
	}

	var req QueryRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "invalid request body: " + err.Error()})
		return
	}
	if strings.TrimSpace(req.SQL) == "" {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "sql is required"})
		return
	}

	db, err := sql.Open("mysql", a.cfg.MySQL.DSN())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer db.Close()
	db.SetMaxOpenConns(2)

	args := make([]any, len(req.Params))
	copy(args, req.Params)

	sqlRows, err := db.Query(req.SQL, args...)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer sqlRows.Close()

	cols, err := sqlRows.Columns()
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	var result []map[string]any
	for sqlRows.Next() {
		vals := make([]any, len(cols))
		ptrs := make([]any, len(cols))
		for i := range vals {
			ptrs[i] = &vals[i]
		}
		if err := sqlRows.Scan(ptrs...); err != nil {
			continue
		}
		row := make(map[string]any, len(cols))
		for i, col := range cols {
			v := vals[i]
			// []byte → string for readability
			if b, ok := v.([]byte); ok {
				row[col] = string(b)
			} else {
				row[col] = v
			}
		}
		result = append(result, row)
	}
	if err := sqlRows.Err(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	if result == nil {
		result = []map[string]any{}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"rows":  result,
		"count": len(result),
	})
}

// HandleExec POST /exec — 执行写操作，返回受影响行数
func (a *Agent) HandleExec(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"error": "method not allowed"})
		return
	}

	var req ExecRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "invalid request body: " + err.Error()})
		return
	}
	if strings.TrimSpace(req.SQL) == "" {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "sql is required"})
		return
	}

	db, err := sql.Open("mysql", a.cfg.MySQL.DSN())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer db.Close()
	db.SetMaxOpenConns(1)

	args := make([]any, len(req.Params))
	copy(args, req.Params)

	result, err := db.Exec(req.SQL, args...)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	rowsAffected, _ := result.RowsAffected()
	writeJSON(w, http.StatusOK, map[string]any{
		"ok":            true,
		"rows_affected": rowsAffected,
	})
}

// HandleInnodbStatus GET /innodb_status — SHOW ENGINE INNODB STATUS
func (a *Agent) HandleInnodbStatus(w http.ResponseWriter, r *http.Request) {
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

	rows, err := db.Query("SHOW ENGINE INNODB STATUS")
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer rows.Close()

	var typeStr, name, status string
	if rows.Next() {
		if err := rows.Scan(&typeStr, &name, &status); err != nil {
			writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
			return
		}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"status": status,
	})
}

// HandleReplicaStatus GET /replica_status — SHOW REPLICA STATUS
func (a *Agent) HandleReplicaStatus(w http.ResponseWriter, r *http.Request) {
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

	rows, err := db.Query("SHOW REPLICA STATUS")
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer rows.Close()

	cols, err := rows.Columns()
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	var replicaRows []map[string]any
	for rows.Next() {
		vals := make([]any, len(cols))
		ptrs := make([]any, len(cols))
		for i := range vals {
			ptrs[i] = &vals[i]
		}
		if err := rows.Scan(ptrs...); err != nil {
			continue
		}
		row := make(map[string]any, len(cols))
		for i, col := range cols {
			v := vals[i]
			if b, ok := v.([]byte); ok {
				row[col] = string(b)
			} else {
				row[col] = v
			}
		}
		replicaRows = append(replicaRows, row)
	}
	if replicaRows == nil {
		replicaRows = []map[string]any{}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"rows":       replicaRows,
		"is_replica": len(replicaRows) > 0,
	})
}
