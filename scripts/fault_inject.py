#!/usr/bin/env python3
"""
MySQL 故障注入脚本 — slow_test 数据库
用途：模拟常见 MySQL 问题，供 DBMaster 监控与告警验证使用

用法:
  python3 scripts/fault_inject.py [场景名] [--host HOST] [--password PWD]

场景列表（不指定则列出菜单）:
  init          初始化测试表（首次运行必须先执行）
  full_scan     无索引全表扫描（大表）
  lock_wait     行锁等待（session A 持锁 + session B 阻塞）
  slow_query    多条慢 SQL（文件排序 + 临时表）
  conn_burst    短时间建立大量连接
  deadlock      制造死锁
  all           依次执行所有场景（init 除外）
"""

import argparse
import sys
import time
import threading
import random
import string

try:
    import pymysql
except ImportError:
    print("请先安装依赖: pip install pymysql")
    sys.exit(1)

# ─── 默认连接参数 ──────────────────────────────────────────────
DEFAULT_HOST = "101.43.96.94"
DEFAULT_PORT = 3306
DEFAULT_USER = "root"
DEFAULT_PWD  = "C#t+>gNg9poD"
DEFAULT_DB   = "slow_test"

# ─── 颜色输出 ─────────────────────────────────────────────────
GREEN  = "\033[0;32m"
YELLOW = "\033[1;33m"
RED    = "\033[0;31m"
CYAN   = "\033[0;36m"
NC     = "\033[0m"

def ok(msg):   print(f"{GREEN}✓{NC} {msg}")
def info(msg): print(f"{YELLOW}→{NC} {msg}")
def err(msg):  print(f"{RED}✗{NC} {msg}")
def head(msg): print(f"\n{CYAN}══ {msg} ══{NC}")


def connect(host, port, user, pwd, db=DEFAULT_DB, autocommit=True, **kwargs):
    return pymysql.connect(
        host=host, port=port, user=user, password=pwd, database=db,
        autocommit=autocommit, connect_timeout=10, **kwargs,
    )


# ════════════════════════════════════════════════════════════════
# 场景 0: 初始化测试表
# ════════════════════════════════════════════════════════════════
def scene_init(args):
    head("初始化测试表")
    conn = connect(args.host, args.port, args.user, args.password)
    cur = conn.cursor()

    # ── orders：大表，无索引列用于触发全表扫描
    info("创建 orders 表（10 万行）...")
    cur.execute("DROP TABLE IF EXISTS orders")
    cur.execute("""
        CREATE TABLE orders (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            user_id     INT NOT NULL,
            amount      DECIMAL(10,2) NOT NULL,
            status      VARCHAR(20) NOT NULL DEFAULT 'pending',
            remark      VARCHAR(200),
            created_at  DATETIME NOT NULL DEFAULT NOW()
        ) ENGINE=InnoDB
    """)
    # 批量插入 2000 万行
    batch = 5000
    total = 20_000_000
    t_start = time.time()
    for offset in range(0, total, batch):
        rows = [
            (random.randint(1, 999999),
             round(random.uniform(10, 9999), 2),
             random.choice(["pending", "paid", "cancelled", "refunded"]),
             "".join(random.choices(string.ascii_lowercase, k=20)))
            for _ in range(batch)
        ]
        cur.executemany(
            "INSERT INTO orders(user_id,amount,status,remark) VALUES(%s,%s,%s,%s)",
            rows,
        )
        inserted = offset + batch
        if inserted % 500_000 == 0:
            elapsed = time.time() - t_start
            speed = inserted / elapsed
            eta = (total - inserted) / speed
            info(f"  已插入 {inserted:,} / {total:,} 行  速度 {speed:,.0f} 行/s  预计剩余 {eta:.0f}s")
    ok(f"orders 表初始化完成（{total:,} 行，无 status/amount 索引）")

    # ── accounts：用于锁等待 / 死锁场景
    info("创建 accounts 表...")
    cur.execute("DROP TABLE IF EXISTS accounts")
    cur.execute("""
        CREATE TABLE accounts (
            id      INT AUTO_INCREMENT PRIMARY KEY,
            name    VARCHAR(50) NOT NULL,
            balance DECIMAL(12,2) NOT NULL DEFAULT 0.00
        ) ENGINE=InnoDB
    """)
    cur.executemany(
        "INSERT INTO accounts(name,balance) VALUES(%s,%s)",
        [(f"user_{i}", round(random.uniform(100, 10000), 2)) for i in range(1, 101)],
    )
    ok("accounts 表初始化完成（100 行）")

    cur.close()
    conn.close()
    ok("初始化完成，可开始注入故障")


# ════════════════════════════════════════════════════════════════
# 场景 1: 无索引全表扫描
# ════════════════════════════════════════════════════════════════
def scene_full_scan(args):
    head("无索引全表扫描")
    conn = connect(args.host, args.port, args.user, args.password)
    cur = conn.cursor()

    queries = [
        ("按 status 全表扫描（无索引）",
         "SELECT COUNT(*) FROM orders WHERE status = 'paid'"),
        ("按 amount 范围扫描（无索引）",
         "SELECT * FROM orders WHERE amount BETWEEN 500 AND 600 ORDER BY amount DESC LIMIT 100"),
        ("按 remark LIKE 前缀通配（无索引）",
         "SELECT id, remark FROM orders WHERE remark LIKE '%abc%' LIMIT 50"),
        ("多列无索引组合过滤",
         "SELECT user_id, SUM(amount) FROM orders WHERE status='pending' AND amount > 1000 GROUP BY user_id"),
    ]

    for label, sql in queries:
        info(f"执行: {label}")
        t0 = time.time()
        cur.execute(sql)
        cur.fetchall()
        elapsed = time.time() - t0
        ok(f"  完成，耗时 {elapsed:.3f}s")
        time.sleep(0.5)

    cur.close()
    conn.close()


# ════════════════════════════════════════════════════════════════
# 场景 2: 行锁等待
# ════════════════════════════════════════════════════════════════
def scene_lock_wait(args):
    head("行锁等待")
    hold_secs = args.lock_seconds

    blocker_ready = threading.Event()
    blocker_done  = threading.Event()

    def session_a():
        """持有行锁不释放"""
        conn_a = connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur_a = conn_a.cursor()
        cur_a.execute("BEGIN")
        cur_a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        info(f"[Session A] 已锁定 accounts.id=1，持锁 {hold_secs}s ...")
        blocker_ready.set()
        time.sleep(hold_secs)
        conn_a.rollback()
        ok("[Session A] 已回滚，释放锁")
        blocker_done.set()
        cur_a.close()
        conn_a.close()

    def session_b():
        """等待同一行的锁"""
        blocker_ready.wait()
        conn_b = connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur_b = conn_b.cursor()
        info("[Session B] 尝试更新 accounts.id=1（将被阻塞）...")
        t0 = time.time()
        try:
            cur_b.execute("BEGIN")
            cur_b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 1")
            conn_b.commit()
            ok(f"[Session B] 获得锁并提交，等待了 {time.time()-t0:.1f}s")
        except pymysql.err.OperationalError as e:
            err(f"[Session B] 锁等待超时: {e}")
        finally:
            cur_b.close()
            conn_b.close()

    ta = threading.Thread(target=session_a, daemon=True)
    tb = threading.Thread(target=session_b, daemon=True)
    ta.start()
    tb.start()
    ta.join()
    tb.join()


# ════════════════════════════════════════════════════════════════
# 场景 3: 慢查询（文件排序 + 临时表）
# ════════════════════════════════════════════════════════════════
def scene_slow_query(args):
    head("慢查询（filesort / tmp table）")
    conn = connect(args.host, args.port, args.user, args.password)
    cur = conn.cursor()

    queries = [
        ("大结果集内存排序（filesort）",
         "SELECT id, user_id, amount, status FROM orders ORDER BY amount DESC LIMIT 5000"),
        ("GROUP BY + ORDER BY 不同列（tmp table + filesort）",
         "SELECT status, COUNT(*) cnt, AVG(amount) avg_amt "
         "FROM orders GROUP BY status ORDER BY avg_amt DESC"),
        ("子查询全表扫描",
         "SELECT * FROM orders WHERE amount > ("
         "  SELECT AVG(amount) FROM orders WHERE status='paid'"
         ") LIMIT 200"),
        ("DISTINCT 无索引列（tmp table）",
         "SELECT DISTINCT remark FROM orders LIMIT 1000"),
        ("多表笛卡尔积（小数据量模拟）",
         "SELECT a.id, b.id FROM accounts a, accounts b WHERE a.balance > b.balance LIMIT 5000"),
    ]

    for label, sql in queries:
        info(f"执行: {label}")
        t0 = time.time()
        cur.execute(sql)
        cur.fetchall()
        elapsed = time.time() - t0
        color = GREEN if elapsed < 1 else YELLOW if elapsed < 3 else RED
        print(f"  {color}耗时 {elapsed:.3f}s{NC}")
        time.sleep(0.3)

    cur.close()
    conn.close()


# ════════════════════════════════════════════════════════════════
# 场景 4: 连接数突增
# ════════════════════════════════════════════════════════════════
def scene_conn_burst(args):
    head(f"连接数突增（{args.conn_count} 个连接，持续 {args.conn_hold}s）")
    conns = []
    errors = 0

    for i in range(args.conn_count):
        try:
            c = connect(args.host, args.port, args.user, args.password)
            conns.append(c)
        except Exception as e:
            errors += 1
            if errors <= 3:
                err(f"  连接 {i+1} 失败: {e}")

    ok(f"成功建立 {len(conns)} 个连接（失败 {errors} 个），持续 {args.conn_hold}s ...")
    time.sleep(args.conn_hold)

    for c in conns:
        try:
            c.close()
        except Exception:
            pass
    ok(f"已关闭所有连接")


# ════════════════════════════════════════════════════════════════
# 场景 5: 死锁
# ════════════════════════════════════════════════════════════════
def scene_deadlock(args):
    head("死锁注入")
    result = {"deadlock_detected": False}

    def tx_ab():
        """先锁 id=10，再锁 id=20"""
        conn = connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur = conn.cursor()
        try:
            cur.execute("BEGIN")
            cur.execute("UPDATE accounts SET balance = balance + 1 WHERE id = 10")
            info("[TX-AB] 已锁 id=10，等待 id=20 ...")
            time.sleep(1)
            cur.execute("UPDATE accounts SET balance = balance + 1 WHERE id = 20")
            conn.commit()
            ok("[TX-AB] 提交成功")
        except pymysql.err.OperationalError as e:
            if "Deadlock" in str(e):
                result["deadlock_detected"] = True
                info("[TX-AB] 检测到死锁，已回滚")
            conn.rollback()
        finally:
            cur.close()
            conn.close()

    def tx_ba():
        """先锁 id=20，再锁 id=10"""
        conn = connect(args.host, args.port, args.user, args.password, autocommit=False)
        cur = conn.cursor()
        try:
            cur.execute("BEGIN")
            cur.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 20")
            info("[TX-BA] 已锁 id=20，等待 id=10 ...")
            time.sleep(1)
            cur.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 10")
            conn.commit()
            ok("[TX-BA] 提交成功")
        except pymysql.err.OperationalError as e:
            if "Deadlock" in str(e):
                result["deadlock_detected"] = True
                info("[TX-BA] 检测到死锁，已回滚")
            conn.rollback()
        finally:
            cur.close()
            conn.close()

    t1 = threading.Thread(target=tx_ab, daemon=True)
    t2 = threading.Thread(target=tx_ba, daemon=True)
    t1.start()
    time.sleep(0.2)  # 让 tx_ab 先锁住 id=10
    t2.start()
    t1.join()
    t2.join()

    if result["deadlock_detected"]:
        ok("死锁已触发并被 InnoDB 自动检测回滚")
    else:
        info("未观察到死锁（两个事务均已完成）")


# ════════════════════════════════════════════════════════════════
# 入口
# ════════════════════════════════════════════════════════════════
SCENES = {
    "init":       (scene_init,       "初始化测试表（首次必须执行）"),
    "full_scan":  (scene_full_scan,  "无索引全表扫描"),
    "lock_wait":  (scene_lock_wait,  "行锁等待"),
    "slow_query": (scene_slow_query, "慢查询（filesort / tmp table）"),
    "conn_burst": (scene_conn_burst, "连接数突增"),
    "deadlock":   (scene_deadlock,   "死锁注入"),
}


def print_menu():
    print(f"\n{CYAN}MySQL 故障注入场景{NC}")
    print("─" * 40)
    for name, (_, desc) in SCENES.items():
        print(f"  {YELLOW}{name:<12}{NC} {desc}")
    print(f"  {YELLOW}{'all':<12}{NC} 依次执行所有场景（init 除外）")
    print()


def main():
    parser = argparse.ArgumentParser(description="MySQL 故障注入工具")
    parser.add_argument("scene", nargs="?", help="场景名（留空显示菜单）")
    parser.add_argument("--host",         default=DEFAULT_HOST)
    parser.add_argument("--port",         default=DEFAULT_PORT, type=int)
    parser.add_argument("--user",         default=DEFAULT_USER)
    parser.add_argument("--password",     default=DEFAULT_PWD)
    parser.add_argument("--lock-seconds", default=15,  type=int,   help="行锁持有时长(s)，默认 15")
    parser.add_argument("--conn-count",   default=80,  type=int,   help="连接突增数量，默认 80")
    parser.add_argument("--conn-hold",    default=10,  type=int,   help="连接持续时长(s)，默认 10")
    args = parser.parse_args()

    if not args.scene:
        print_menu()
        args.scene = input("请输入场景名: ").strip()

    if args.scene == "all":
        for name in ["full_scan", "lock_wait", "slow_query", "conn_burst", "deadlock"]:
            fn, _ = SCENES[name]
            fn(args)
            time.sleep(2)
    elif args.scene in SCENES:
        fn, _ = SCENES[args.scene]
        fn(args)
    else:
        err(f"未知场景: {args.scene}")
        print_menu()
        sys.exit(1)


if __name__ == "__main__":
    main()
