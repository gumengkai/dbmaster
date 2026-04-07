package main

import (
	"database/sql"
	"net/http"
	"strconv"

	_ "github.com/go-sql-driver/mysql"
)

// LockWaitRow 表示一条锁等待记录
type LockWaitRow struct {
	WaitingTrxID    string  `json:"waiting_trx_id"`
	WaitingThreadID int64   `json:"waiting_thread_id"`
	WaitingPID      int64   `json:"waiting_pid"`
	WaitingUser     string  `json:"waiting_user"`
	WaitingSQL      *string `json:"waiting_sql"`
	WaitSeconds     int64   `json:"wait_seconds"`
	BlockingTrxID   string  `json:"blocking_trx_id"`
	BlockingThreadID int64  `json:"blocking_thread_id"`
	BlockingPID     int64   `json:"blocking_pid"`
	BlockingUser    string  `json:"blocking_user"`
	BlockingSQL     *string `json:"blocking_sql"`
}

// LongTrxRow 表示一条长事务记录
type LongTrxRow struct {
	TrxID          string  `json:"trx_id"`
	ThreadID       int64   `json:"thread_id"`
	TrxStarted     string  `json:"trx_started"`
	RunningSeconds int64   `json:"running_seconds"`
	TrxState       string  `json:"trx_state"`
	LastSQL        *string `json:"last_sql"`
	RowsLocked     int64   `json:"trx_rows_locked"`
	RowsModified   int64   `json:"trx_rows_modified"`
	User           string  `json:"user"`
	Host           string  `json:"host"`
	DB             string  `json:"db"`
}

// HandleLocks GET /locks — 查询当前活跃锁等待链
func (a *Agent) HandleLocks(w http.ResponseWriter, r *http.Request) {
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

	rows, err := db.Query(`
		SELECT
			w.REQUESTING_ENGINE_TRANSACTION_ID,
			w.REQUESTING_THREAD_ID,
			COALESCE(wt.PROCESSLIST_ID, 0),
			COALESCE(wt.PROCESSLIST_USER, ''),
			wt.PROCESSLIST_INFO,
			GREATEST(0, TIMESTAMPDIFF(SECOND,
				FROM_UNIXTIME(wt.PROCESSLIST_TIME_MS / 1000),
				NOW())),
			w.BLOCKING_ENGINE_TRANSACTION_ID,
			w.BLOCKING_THREAD_ID,
			COALESCE(bt.PROCESSLIST_ID, 0),
			COALESCE(bt.PROCESSLIST_USER, ''),
			bt.PROCESSLIST_INFO
		FROM performance_schema.data_lock_waits w
		JOIN performance_schema.threads wt ON wt.THREAD_ID = w.REQUESTING_THREAD_ID
		JOIN performance_schema.threads bt ON bt.THREAD_ID = w.BLOCKING_THREAD_ID
		LIMIT 50`)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer rows.Close()

	locks := []LockWaitRow{}
	for rows.Next() {
		var lw LockWaitRow
		var waitingSQL, blockingSQL sql.NullString
		if err := rows.Scan(
			&lw.WaitingTrxID, &lw.WaitingThreadID, &lw.WaitingPID, &lw.WaitingUser, &waitingSQL, &lw.WaitSeconds,
			&lw.BlockingTrxID, &lw.BlockingThreadID, &lw.BlockingPID, &lw.BlockingUser, &blockingSQL,
		); err != nil {
			continue
		}
		if waitingSQL.Valid && waitingSQL.String != "" {
			lw.WaitingSQL = &waitingSQL.String
		}
		if blockingSQL.Valid && blockingSQL.String != "" {
			lw.BlockingSQL = &blockingSQL.String
		}
		locks = append(locks, lw)
	}
	if err := rows.Err(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"locks": locks,
		"total": len(locks),
	})
}

// HandleLongTrx GET /long_trx?min_seconds=10 — 查询运行超过阈值的长事务
func (a *Agent) HandleLongTrx(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeJSON(w, http.StatusMethodNotAllowed, map[string]any{"error": "method not allowed"})
		return
	}

	minSeconds := int64(10)
	if v := r.URL.Query().Get("min_seconds"); v != "" {
		if n, err := strconv.ParseInt(v, 10, 64); err == nil && n >= 0 {
			minSeconds = n
		}
	}

	db, err := sql.Open("mysql", a.cfg.MySQL.DSN())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer db.Close()
	db.SetMaxOpenConns(1)

	rows, err := db.Query(`
		SELECT
			t.trx_id,
			t.trx_mysql_thread_id,
			DATE_FORMAT(t.trx_started, '%Y-%m-%dT%H:%i:%s'),
			TIMESTAMPDIFF(SECOND, t.trx_started, NOW()),
			t.trx_state,
			t.trx_query,
			t.trx_rows_locked,
			t.trx_rows_modified,
			COALESCE(p.USER, ''),
			COALESCE(p.HOST, ''),
			COALESCE(p.DB, '')
		FROM information_schema.INNODB_TRX t
		LEFT JOIN information_schema.PROCESSLIST p ON p.ID = t.trx_mysql_thread_id
		WHERE TIMESTAMPDIFF(SECOND, t.trx_started, NOW()) >= ?
		ORDER BY 4 DESC
		LIMIT 50`, minSeconds)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	defer rows.Close()

	trxs := []LongTrxRow{}
	for rows.Next() {
		var lt LongTrxRow
		var lastSQL sql.NullString
		if err := rows.Scan(
			&lt.TrxID, &lt.ThreadID, &lt.TrxStarted, &lt.RunningSeconds,
			&lt.TrxState, &lastSQL,
			&lt.RowsLocked, &lt.RowsModified,
			&lt.User, &lt.Host, &lt.DB,
		); err != nil {
			continue
		}
		if lastSQL.Valid && lastSQL.String != "" {
			lt.LastSQL = &lastSQL.String
		}
		trxs = append(trxs, lt)
	}
	if err := rows.Err(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"transactions": trxs,
		"total":        len(trxs),
		"min_seconds":  minSeconds,
	})
}
