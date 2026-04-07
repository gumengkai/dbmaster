-- DBMaster MySQL 数据库建表 DDL
-- 数据库需提前创建：CREATE DATABASE IF NOT EXISTS dbmaster CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 1. MySQL 实例注册表
CREATE TABLE IF NOT EXISTS instances (
    id              VARCHAR(36) PRIMARY KEY,
    name            VARCHAR(255) NOT NULL,
    host            VARCHAR(255) NOT NULL,
    port            INT NOT NULL DEFAULT 3306,
    username        VARCHAR(255) NOT NULL,
    password        TEXT NOT NULL,
    agent_port      INT DEFAULT 9877,
    db_version      VARCHAR(100),
    status          VARCHAR(20) NOT NULL DEFAULT 'active',
    health_score    INT DEFAULT 100,
    slow_log_offset BIGINT DEFAULT 0,
    ps_last_seen    VARCHAR(50) DEFAULT '',  -- performance_schema 增量游标
    created_at      VARCHAR(50) NOT NULL,
    updated_at      VARCHAR(50) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 2. 时序监控数据表（保留30天）
CREATE TABLE IF NOT EXISTS metrics (
    id          BIGINT PRIMARY KEY AUTO_INCREMENT,
    instance_id VARCHAR(36) NOT NULL,
    metric_type VARCHAR(100) NOT NULL,
    metric_value DOUBLE NOT NULL,
    extra_data  TEXT,
    collected_at VARCHAR(50) NOT NULL,
    INDEX idx_metrics_instance_time (instance_id, collected_at),
    INDEX idx_metrics_type (metric_type, collected_at),
    FOREIGN KEY (instance_id) REFERENCES instances(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3. 异常事件全生命周期表
CREATE TABLE IF NOT EXISTS incidents (
    id          VARCHAR(36) PRIMARY KEY,
    instance_id VARCHAR(36) NOT NULL,
    title       VARCHAR(500) NOT NULL,
    description TEXT,
    severity    VARCHAR(20) NOT NULL DEFAULT 'medium',
    status      VARCHAR(20) NOT NULL DEFAULT 'open',
    trigger_metrics TEXT,
    created_at  VARCHAR(50) NOT NULL,
    updated_at  VARCHAR(50) NOT NULL,
    resolved_at VARCHAR(50),
    INDEX idx_incidents_instance (instance_id, status),
    FOREIGN KEY (instance_id) REFERENCES instances(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 4. LLM 诊断报告表
CREATE TABLE IF NOT EXISTS diagnosis_reports (
    id          VARCHAR(36) PRIMARY KEY,
    incident_id VARCHAR(36) NOT NULL,
    instance_id VARCHAR(36) NOT NULL,
    root_cause  TEXT NOT NULL,
    evidence    LONGTEXT,
    suggestions TEXT,
    confidence  DOUBLE DEFAULT 0.0,
    llm_prompt  LONGTEXT,
    llm_response LONGTEXT,
    created_at  VARCHAR(50) NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 5. 执行计划 + 审批状态表
CREATE TABLE IF NOT EXISTS execution_plans (
    id          VARCHAR(36) PRIMARY KEY,
    incident_id VARCHAR(36),
    diagnosis_id VARCHAR(36),
    instance_id VARCHAR(36) NOT NULL,
    steps       LONGTEXT NOT NULL,
    risk_level  VARCHAR(20) NOT NULL DEFAULT 'low',
    status      VARCHAR(20) NOT NULL DEFAULT 'pending',
    approved_by VARCHAR(255),
    approved_at VARCHAR(50),
    canary_config TEXT,
    created_at  VARCHAR(50) NOT NULL,
    updated_at  VARCHAR(50) NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id),
    FOREIGN KEY (diagnosis_id) REFERENCES diagnosis_reports(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 6. 不可变操作审计表
CREATE TABLE IF NOT EXISTS audit_logs (
    id          BIGINT PRIMARY KEY AUTO_INCREMENT,
    plan_id     VARCHAR(36),
    instance_id VARCHAR(36) NOT NULL,
    tool_name   VARCHAR(255) NOT NULL,  -- 执行的 Tool 名称
    action      TEXT NOT NULL,
    params      TEXT,
    result      TEXT,
    status      VARCHAR(20) NOT NULL,
    rollback_payload TEXT,
    executed_at VARCHAR(50) NOT NULL,
    executed_by VARCHAR(255) DEFAULT 'system',
    FOREIGN KEY (plan_id) REFERENCES execution_plans(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 7. Tool 注册镜像 + 成功率统计表（原 skills 表）
CREATE TABLE IF NOT EXISTS tools (
    name        VARCHAR(255) PRIMARY KEY,
    version     VARCHAR(20) NOT NULL DEFAULT '1.0.0',
    category    VARCHAR(50) NOT NULL,
    description TEXT,
    risk_level  VARCHAR(20) NOT NULL DEFAULT 'low',
    requires_approval TINYINT(1) DEFAULT 0,
    supports_rollback TINYINT(1) DEFAULT 0,
    total_executions INT DEFAULT 0,
    successful_executions INT DEFAULT 0,
    success_rate DOUBLE DEFAULT 1.0,
    review_needed TINYINT(1) DEFAULT 0,
    registered_at VARCHAR(50) NOT NULL,
    updated_at  VARCHAR(50) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- 12. Skill MD 文档表（诊断技能，DBA 可编辑）
CREATE TABLE IF NOT EXISTS skill_docs (
    name                  VARCHAR(255) PRIMARY KEY,
    version               VARCHAR(20)  NOT NULL DEFAULT '1.0',
    category              VARCHAR(50)  NOT NULL DEFAULT 'diagnosis',
    tags                  TEXT,                 -- JSON array
    applicable_conditions TEXT,                 -- JSON array
    related_tools         TEXT,                 -- JSON array
    content               LONGTEXT NOT NULL,    -- 完整 MD 原文
    created_at            VARCHAR(50) NOT NULL,
    updated_at            VARCHAR(50) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 8. ChromaDB 文档的关系型索引表
CREATE TABLE IF NOT EXISTS knowledge_cases (
    id          VARCHAR(36) PRIMARY KEY,
    chroma_doc_id VARCHAR(255) NOT NULL,
    collection  VARCHAR(100) NOT NULL,
    title       VARCHAR(500) NOT NULL,
    category    VARCHAR(100),
    tags        TEXT,
    source_incident_id VARCHAR(36),
    feedback_score DOUBLE DEFAULT 0.0,
    feedback_count INT DEFAULT 0,
    created_at  VARCHAR(50) NOT NULL,
    FOREIGN KEY (source_incident_id) REFERENCES incidents(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 9. Agent 消息审计表
CREATE TABLE IF NOT EXISTS agent_messages (
    id          VARCHAR(36) PRIMARY KEY,
    sender_id   VARCHAR(255) NOT NULL,
    recipient_id VARCHAR(255),
    message_type VARCHAR(100) NOT NULL,
    correlation_id VARCHAR(36),
    payload     LONGTEXT,
    priority    INT DEFAULT 0,
    created_at  VARCHAR(50) NOT NULL,
    INDEX idx_agent_messages_type (message_type, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 10. 慢查询专用表（从慢日志解析，executed_at 为 SQL 真实执行时间）
CREATE TABLE IF NOT EXISTS slow_queries (
    id              BIGINT PRIMARY KEY AUTO_INCREMENT,
    instance_id     VARCHAR(36) NOT NULL,
    sql_text        MEDIUMTEXT NOT NULL,
    query_time      DOUBLE NOT NULL,
    lock_time       DOUBLE NOT NULL DEFAULT 0,
    rows_sent       INT NOT NULL DEFAULT 0,
    rows_examined   INT NOT NULL DEFAULT 0,
    rows_affected   INT NOT NULL DEFAULT 0,   -- log_slow_extra=ON
    thread_id       INT,                       -- log_slow_extra=ON
    db_name         VARCHAR(255),              -- log_slow_extra=ON（# Db: 行）
    user_host       VARCHAR(255),
    executed_at     VARCHAR(50) NOT NULL,
    collected_at    VARCHAR(50) NOT NULL,
    -- performance_schema 新增聚合字段
    digest          VARCHAR(64) NULL,          -- 64位 SQL 指纹 hash
    digest_text     TEXT NULL,                 -- 规范化 SQL 模板
    count_star      INT DEFAULT 1,             -- 总执行次数
    query_time_total DOUBLE DEFAULT 0,         -- 总耗时(s)，SUM_TIMER_WAIT/1e12
    query_time_max  DOUBLE DEFAULT 0,          -- 最大单次耗时(s)
    no_index_used   INT DEFAULT 0,             -- 未使用索引的执行次数
    tmp_disk_tables INT DEFAULT 0,             -- 磁盘临时表次数
    tmp_tables      INT DEFAULT 0,             -- 内存临时表次数
    first_seen      VARCHAR(50) NULL,          -- 首次出现时间
    last_seen       VARCHAR(50) NULL,          -- 最近出现时间
    INDEX idx_slow_queries_instance (instance_id, executed_at),
    INDEX idx_slow_queries_time (executed_at),
    INDEX idx_slow_queries_query_time (instance_id, query_time),
    INDEX idx_slow_queries_db (instance_id, db_name),
    INDEX idx_slow_queries_digest (instance_id, digest),
    FOREIGN KEY (instance_id) REFERENCES instances(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 11. 健康报告表
CREATE TABLE IF NOT EXISTS health_reports (
    id          BIGINT PRIMARY KEY AUTO_INCREMENT,
    instance_id VARCHAR(36) NOT NULL,
    report_path TEXT NOT NULL,
    start_date  VARCHAR(50) NOT NULL,
    end_date    VARCHAR(50) NOT NULL,
    health_score INT DEFAULT 100,
    generated_at VARCHAR(50) NOT NULL,
    INDEX idx_health_reports_instance (instance_id, generated_at),
    FOREIGN KEY (instance_id) REFERENCES instances(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
