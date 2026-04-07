---
name: index_optimization
version: "1.0"
category: inspection
tags: [index, full_scan, redundant_index, performance]
applicable_conditions:
  - 巡检触发
  - 全表扫描频繁
  - 索引未使用
  - unused index
  - full table scan
  - index optimization
related_tools:
  - index_usage_checker
  - disk_io_analyzer
  - create_index
---

## 症状描述
定期巡检或全表扫描告警时触发，检查实例中未使用索引、冗余索引、缺失索引等问题。

## 诊断步骤
1. 调用 `index_usage_checker` 获取未使用索引和冗余索引列表
2. 调用 `disk_io_analyzer` 查看磁盘 IO 情况，判断是否因全表扫描导致 IO 高
3. 综合分析：删除冗余索引可减少写放大，添加缺失索引可加速查询

## 工具调用指引
- `index_usage_checker`：params={instance_id}，返回 unused_indexes（table, index_name）、redundant_indexes
- `disk_io_analyzer`：params={instance_id}，返回 io_stats（read/write bytes, top tables）
- `create_index`：params={instance_id, table_name, index_name, columns}，风险 high，需审批，支持回滚

## 判断标准
- 未使用索引存在 > 30 天 → 建议删除（减少写放大）
- 冗余索引（A,B 和 A 同时存在）→ 删除前缀冗余的那个
- 频繁全表扫描的表缺乏查询字段索引 → 创建覆盖索引

## 修复思路
- 创建缺失索引（需审批）：`create_index`，支持 ALGORITHM=INPLACE 在线操作
- 删除冗余/未使用索引：通过 DDL 操作（需人工确认后执行）
- 监控索引使用率变化
