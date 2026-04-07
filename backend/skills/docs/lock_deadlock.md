---
name: lock_deadlock_diagnosis
version: "1.0"
category: diagnosis
tags: [lock, deadlock, innodb, blocking]
applicable_conditions:
  - 死锁事件
  - 锁等待超时
  - lock wait timeout
  - deadlock detected
  - 锁
  - lock
related_tools:
  - lock_wait_detector
  - rca_lock_deadlock
  - kill_blocking_query
---

## 症状描述
MySQL InnoDB 出现死锁或长时间锁等待，导致事务回滚、业务报错 "Lock wait timeout exceeded"。

## 诊断步骤
1. 调用 `lock_wait_detector` 获取当前锁等待链（阻塞者与等待者信息）
2. 调用 `rca_lock_deadlock` 解析 `SHOW ENGINE INNODB STATUS` 中的死锁信息，输出冲突事务链
3. 根据分析结果，对长时间持锁的 blocking_query 调用 `kill_blocking_query`

## 工具调用指引
- `lock_wait_detector`：params={instance_id}，返回 blocking_chains（blocking_trx_id, waiting_trx_id, blocking_sql）
- `rca_lock_deadlock`：params={instance_id}，返回 deadlock_info（latest_deadlock_sql, involved_tables）
- `kill_blocking_query`：params={instance_id, process_id}，终止阻塞线程，风险 medium

## 判断标准
- lock_wait_time > 30s → 高优先级介入
- 同一表频繁出现 → 应用逻辑需优化（批量操作、长事务）
- 死锁模式固定 → 需要调整事务中的操作顺序

## 修复思路
- 立即：kill 持锁最久的 blocking query
- 长期：建议应用按固定顺序访问资源，减少事务持锁范围
- 监控：设置 innodb_lock_wait_timeout 为合适值
