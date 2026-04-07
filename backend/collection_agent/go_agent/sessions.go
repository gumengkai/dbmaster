package main

import (
	"database/sql"
	"encoding/json"
	"net/http"

	_ "github.com/go-sql-driver/mysql"
)

// SessionRow 表示一条会话记录
type SessionRow struct {
	ID      int64   `json:"id"`
	User    string  `json:"user"`
	Host    string  `json:"host"`
	DB      string  `json:"db"`
	Command string  `json:"command"`
	Time    int64   `json:"time"`
	State   string  `json:"state"`
	SQLText *string `json:"sql_text"`
}

// SessionSummary 会话汇总
type SessionSummary struct {
	Total   int   `json:"total"`
	Sleep   int   `json:"sleep"`
	Active  int   `json:"active"`
	MaxTime int64 `json:"max_time"`
}

// HandleSessions GET /sessions — 实时查询 PROCESSLIST
func (a *Agent) HandleSessions(w http.ResponseWriter, r *http.Request) {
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

	// 过滤系统内置账号，只保留真实用户会话
	rows, err := db.Query(
		`SELECT id, user, host, COALESCE(db,''), command, time, COALESCE(state,''), info
		 FROM information_schema.PROCESSLIST
		 WHERE user NOT IN ('event_scheduler','system user','rdsadmin')
		   AND user NOT LIKE 'mysql.%'
		 ORDER BY time DESC`)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer rows.Close()

	sessions := []SessionRow{}
	summary := SessionSummary{}

	for rows.Next() {
		var s SessionRow
		var info sql.NullString
		if err := rows.Scan(&s.ID, &s.User, &s.Host, &s.DB, &s.Command, &s.Time, &s.State, &info); err != nil {
			continue
		}
		if info.Valid && info.String != "" {
			s.SQLText = &info.String
		}
		sessions = append(sessions, s)

		summary.Total++
		if s.Command == "Sleep" {
			summary.Sleep++
		} else {
			summary.Active++
		}
		if s.Time > summary.MaxTime {
			summary.MaxTime = s.Time
		}
	}
	if err := rows.Err(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"sessions": sessions,
		"summary":  summary,
	})
}

// KillRequest 请求体
type KillRequest struct {
	SessionID int64  `json:"session_id"`
	KillType  string `json:"kill_type"` // "query" | "connection"，默认 "query"
}

// HandleKill POST /kill — Kill 指定 session
func (a *Agent) HandleKill(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"error": "method not allowed"})
		return
	}

	var req KillRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "invalid request body"})
		return
	}
	if req.SessionID <= 0 {
		writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": "invalid session_id"})
		return
	}

	db, err := sql.Open("mysql", a.cfg.MySQL.DSN())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"ok": false, "error": err.Error()})
		return
	}
	defer db.Close()
	db.SetMaxOpenConns(1)

	var killSQL string
	if req.KillType == "connection" {
		killSQL = "KILL ?"
	} else {
		killSQL = "KILL QUERY ?"
	}

	if _, err := db.Exec(killSQL, req.SessionID); err != nil {
		writeJSON(w, http.StatusOK, map[string]any{"ok": false, "error": err.Error()})
		return
	}

	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}
