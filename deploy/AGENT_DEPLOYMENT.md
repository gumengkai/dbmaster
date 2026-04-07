# DBMaster Collection Agent 部署指南

## 📦 一键部署脚本

位置：`/Users/chenhuan/Desktop/DBMaster/deploy/deploy_agent.sh`

### 快速开始

#### 1. 复制部署脚本到目标主机

```bash
# 在目标 MySQL 主机上执行
mkdir -p /opt/dbmaster
cd /opt/dbmaster

# 方式 1: 使用 scp 从源主机复制
scp user@source-host:/Users/chenhuan/Desktop/DBMaster/deploy/deploy_agent.sh .

# 方式 2: 下载（如果已上传到服务器）
wget https://your-server/dbmaster/deploy_agent.sh
```

#### 2. 赋予执行权限

```bash
chmod +x deploy_agent.sh
```

#### 3. 运行部署脚本

**默认配置安装（交互式）：**
```bash
sudo ./deploy_agent.sh
```

**指定配置安装：**
```bash
sudo ./deploy_agent.sh \
  --backend-url http://192.168.1.100:5001 \
  --mysql-host 10.0.0.50 \
  --mysql-user monitoring_user \
  --mysql-pass 'YourPassword123!'
```

**使用环境变量：**
```bash
export DBMASTER_BACKEND_URL="http://192.168.1.100:5001"
export MYSQL_HOST="10.0.0.50"
export MYSQL_PASSWORD="YourPassword123!"
sudo ./deploy_agent.sh
```

---

## 🔧 脚本选项

| 选项 | 说明 | 默认值 |
|------|------|--------|
| `-h, --help` | 显示帮助信息 | - |
| `-u, --uninstall` | 卸载已安装的 Agent | - |
| `-t, --test-only` | 仅测试运行，不安装 | - |
| `--backend-url` | DBMaster 后端地址 | http://localhost:5001 |
| `--mysql-host` | MySQL 主机地址 | localhost |
| `--mysql-port` | MySQL 端口 | 3306 |
| `--mysql-user` | MySQL 用户名 | dbmaster_monitor |
| `--mysql-pass` | MySQL 密码 | (交互式输入) |
| `--install-dir` | 安装目录 | /opt/dbmaster/collection_agent |

---

## 📋 部署步骤说明

### 脚本自动完成的工作：

1. ✅ **环境检查**
   - 检查操作系统（Linux/macOS）
   - 检查 Python 版本（需要 3.10+）
   - 检查网络连接

2. ✅ **MySQL 用户创建**（可选）
   - 自动创建监控用户
   - 授予最小权限（PROCESS, REPLICATION CLIENT, SELECT）

3. ✅ **文件安装**
   - 复制 collection_agent 到指定目录
   - 创建日志和数据目录

4. ✅ **虚拟环境**
   - 创建 Python 虚拟环境
   - 安装依赖包（pymysql, psutil 等）

5. ✅ **配置生成**
   - 生成 config.yml 配置文件
   - 生成 .env 环境变量文件

6. ✅ **服务配置**
   - Linux: 创建 systemd 服务
   - macOS: 创建 launchd 服务

7. ✅ **测试运行**
   - 测试运行 10 秒
   - 验证连接和上报

8. ✅ **服务启动**
   - 自动启动服务
   - 设置开机自启

---

## 🔍 验证部署

### 1. 检查服务状态

**Linux:**
```bash
sudo systemctl status dbmaster-collector
```

**macOS:**
```bash
launchctl list | grep dbmaster-collector
```

### 2. 查看日志

```bash
# Linux
sudo journalctl -u dbmaster-collector -f

# macOS 或 通用
tail -f /opt/dbmaster/collection_agent/logs/collector.log
```

### 3. 检查指标上报

在 DBMaster 后端查看：
```bash
curl http://your-server:5001/api/metrics?instance_id=your-instance&limit=10
```

### 4. 前端验证

访问 DBMaster 前端控制台：
```
http://your-server:3000/instances
```

应该能看到新实例的监控数据。

---

## 🔧 手动部署（不使用脚本）

如果不想使用一键脚本，可以手动部署：

### 1. 准备环境

```bash
# 创建目录
sudo mkdir -p /opt/dbmaster/collection_agent
cd /opt/dbmaster/collection_agent

# 创建虚拟环境
python3 -m venv .venv
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 创建配置

```bash
cat > config.yml <<EOF
dbmaster_backend:
  url: "http://your-server:5001"
  timeout: 30

mysql:
  host: "${MYSQL_HOST:-localhost}"
  port: 3306
  username: "monitoring_user"
  password: "your_password"

collect:
  interval: 30
EOF
```

### 3. 创建 MySQL 用户

```sql
CREATE USER 'monitoring_user'@'localhost' IDENTIFIED BY 'StrongPassword!';
GRANT PROCESS, REPLICATION CLIENT ON *.* TO 'monitoring_user'@'localhost';
GRANT SELECT ON performance_schema.* TO 'monitoring_user'@'localhost';
GRANT SHOW VIEW, PROCESS ON *.* TO 'monitoring_user'@'localhost';
FLUSH PRIVILEGES;
```

### 4. 测试运行

```bash
python agent.py
```

### 5. 创建 systemd 服务（Linux）

```bash
sudo tee /etc/systemd/system/dbmaster-collector.service > /dev/null <<EOF
[Unit]
Description=DBMaster Collection Agent
After=network.target mysql.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/dbmaster/collection_agent
Environment="PATH=/opt/dbmaster/collection_agent/.venv/bin"
ExecStart=/opt/dbmaster/collection_agent/.venv/bin/python agent.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable dbmaster-collector
sudo systemctl start dbmaster-collector
```

---

## 🐛 故障排查

### 问题 1: 无法连接 MySQL

```bash
# 检查 MySQL 状态
sudo systemctl status mysql

# 检查网络连接
telnet localhost 3306

# 检查用户权限
mysql -u monitoring_user -p -e "SHOW GRANTS;"
```

### 问题 2: 无法连接 DBMaster 后端

```bash
# 测试网络连通性
curl http://your-server:5001/api/health

# 检查防火墙
sudo firewall-cmd --list-all  # CentOS/RHEL
sudo ufw status               # Ubuntu/Debian
```

### 问题 3: 服务启动失败

```bash
# 查看日志
sudo journalctl -u dbmaster-collector -n 50

# 手动运行调试
cd /opt/dbmaster/collection_agent
source .venv/bin/activate
python agent.py
```

### 问题 4: 没有监控数据

检查 MySQL performance_schema 是否开启：
```sql
SHOW VARIABLES LIKE 'performance_schema';
-- 应该是 ON

-- 如果没有开启，在 my.cnf 中添加：
-- [mysqld]
-- performance_schema=ON
```

---

## 📚 相关文件

- `deploy_agent.sh` - 一键部署脚本
- `collection_agent/agent.py` - Agent 主程序
- `collection_agent/collectors/` - 采集器目录
  - `host_metrics.py` - 主机指标（CPU/内存/IO）
  - `mysql_metrics.py` - MySQL 指标
  - `slow_log_tailer.py` - 慢日志采集

---

## 🔒 安全建议

1. **使用专用监控用户**：不要使用 root 或应用账号
2. **最小权限原则**：只授予必要的监控权限
3. **使用强密码**：MySQL 密码至少 12 位，包含大小写、数字、符号
4. **限制网络访问**：只允许 DBA 相关 IP 访问监控端点
5. **定期轮换密码**：建议每 90 天更换一次
6. **日志审计**：定期检查 collector.log 有异常行为

---

## 📞 获取帮助

- **文档**: `/Users/chenhuan/Desktop/DBMaster/docs/`
- **API 文档**: `/Users/chenhuan/Desktop/DBMaster/API.md`
- **GitHub Issues**: https://github.com/dbmaster/dbmaster/issues
- **邮件支持**: support@dbmaster.io

---

**部署愉快！** 🚀