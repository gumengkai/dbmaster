---
name: slow_query_diagnosis
version: "1.0"
category: diagnosis
tags: [slow_query, index, explain, performance]
applicable_conditions:
  - 慢查询数量超过阈值
  - SQL 响应时间 > 1s
  - CPU 使用率与慢查询相关
  - slow query count exceeded threshold
  - slow sql
related_tools:
  - slow_query_analyzer
  - rca_slow_query
  - index_usage_checker
  - optimize_query
  - create_index
---

## 症状描述
MySQL 慢查询日志中出现大量执行时间超过阈值的 SQL，可能导致 CPU 升高、连接数堆积、业务响应变慢。

## 诊断步骤
1. 调用 `slow_query_analyzer` 获取 TOP 慢 SQL 列表（limit=10）
2. 对 TOP 1~3 条 SQL 调用 `rca_slow_query` 执行 EXPLAIN 分析
3. 调用 `index_usage_checker` 检查未使用索引和冗余索引
4. 综合结果判断根因：全表扫描？缺失索引？SQL 写法低效？

## 工具调用指引
- `slow_query_analyzer`：params={instance_id, limit:10}，返回 top_queries 列表（含 sql_text, avg_time, count）
- `rca_slow_query`：params={instance_id, sql_text}，返回 explain_result 和 index_suggestions
- `index_usage_checker`：params={instance_id}，返回 unused_indexes, redundant_indexes

## 判断标准
- EXPLAIN type=ALL 且 rows > 10000 → 高优先级创建索引
- Using filesort + rows > 1000 → 考虑复合索引
- 同一 SQL 24h 出现 > 100 次 → 需要 SQL 重写

## 修复思路
- 首选 `optimize_query`（只读，无风险，生成重写建议）
- 次选 `create_index`（需审批，支持回滚）
- 通过 rca_slow_query 的 index_suggestions 决定索引字段
