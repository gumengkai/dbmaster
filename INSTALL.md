# DBMaster 安装部署指南

本指南详细描述 DBMaster 系统的完整安装、配置和部署流程。

## 📋 目录

1. [环境准备](#环境准备)
2. [后端安装](#后端安装)
3. [前端安装](#前端安装)
4. [采集 Agent 部署](#采集-agent-部署)
5. [配置说明](#配置说明)
6. [启动与验证](#启动与验证)
7. [生产部署](#生产部署)
8. [故障排查](#故障排查)

---

## 🔧 环境准备

### 硬件要求

| 组件 | 最低配置 | 推荐配置 |
|------|----------|----------|
| 后端服务器 | 2 核 4GB | 4 核 8GB |
| 数据库实例 | - | 独立 SSD 存储 |
| 网络 | 100Mbps | 1Gbps |

### 软件要求

```bash
# Python 版本检查
python3 --version  # 需要 3.10+

# Node.js 版本检查
node --version     # 需要 18+
npm --version      # 需要 9+

# Git 检查
git --version
```

### 系统依赖

```bash
# macOS
brew install python@3.10 node git

# Ubuntu/Debian
sudo apt update
sudo apt install -y python3.10 python3.10-venv python3-pip nodejs npm git

# CentOS/RHEL
sudo yum install -y python3.10 python3-devel gcc nodejs git
```

---

## 🖥️ 后端安装

### 1. 克隆项目

```bash
git clone <repository-url> DBMaster
cd DBMaster
```

### 2. 创建虚拟环境

```bash
cd backend
python3 -m venv .venv

# 激活虚拟环境
# macOS/Linux
source .venv/bin/activate

# Windows
.venv\Scripts\activate
```

### 3. 安装依赖

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. 初始化数据库

```bash
# 首次启动会自动连接 MySQL 并创建表结构


# 手动初始化 (可选)
python -c "from models.db import init_db; init_db()"
```

### 5. 初始化 ChromaDB

```bash
# ChromaDB 会在首次运行时自动创建
# 数据目录：data/chroma/

# 手动初始化 (可选)
python -c "from models.chroma import init_chroma; init_chroma()"
```

---

## 🎨 前端安装

### 1. 进入前端目录

```bash
cd ../frontend
```

### 2. 安装依赖

```bash
npm install
# 或使用 yarn
yarn install
```

### 3. 配置环境变量

```bash
# 创建 .env 文件
cat > .env << EOF
REACT_APP_API_URL=http://localhost:5000/api
REACT_APP_WS_URL=ws://localhost:5000/ws
EOF
```

### 4. 开发模式启动

```bash
npm start
# 访问 http://localhost:3000
```

### 5. 生产构建

```bash
npm run build
# 构建产物在 build/ 目录
```

---

## 📡 采集 Agent 部署

采集 Agent 需要部署在每台需要监控的 MySQL 主机上。

### 1. 复制 Agent 到目标主机

```bash
# 方式 1: SCP 复制
scp -r backend/collection_agent user@mysql-host:/opt/dbmaster-agent

# 方式 2: 打包分发
cd backend
tar -czf collection_agent.tar.gz collection_agent/
scp collection_agent.tar.gz user@mysql-host:/opt/
```

### 2. 在目标主机安装

```bash
# 登录目标 MySQL 主机
ssh user@mysql-host

# 安装依赖
cd /opt/dbmaster-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置 Agent

```bash
# 编辑 agent_config.yml
cat > agent_config.yml << EOF
dbmaster_server:
  url: "http://dbmaster-server:5000"
  api_key: "your-api-key"  # 可选，用于认证

mysql:
  host: "localhost"
  port: 3306
  user: "monitor"
  password: "secure-password"

collection:
  metrics_interval_seconds: 30
  slow_log_check_interval_seconds: 60
EOF
```

### 4. 创建监控用户 (MySQL)

```sql
-- 在 MySQL 中创建专用监控用户
CREATE USER 'monitor'@'localhost' IDENTIFIED BY 'secure-password';

-- 授予必要权限
GRANT PROCESS, REPLICATION CLIENT ON *.* TO 'monitor'@'localhost';
GRANT SELECT ON performance_schema.* TO 'monitor'@'localhost';
GRANT SELECT ON sys.* TO 'monitor'@'localhost';

-- 刷新权限
FLUSH PRIVILEGES;
```

### 5. 启动 Agent

```bash
# 前台运行 (测试)
python agent.py

# 后台运行 (生产)
nohup python agent.py > agent.log 2>&1 &

# 或使用 systemd
sudo systemctl enable dbmaster-agent
sudo systemctl start dbmaster-agent
```

---

## ⚙️ 配置说明

### 主配置文件：config.yml

```yaml
# DBMaster 配置文件
app:
  debug: false              # 调试模式 (生产环境设为 false)
  host: "0.0.0.0"          # 监听地址
  port: 5000               # 监听端口
  secret_key: "change-me"  # Flask 密钥 (生产环境必须修改)

database:
  mysql:
    host: "127.0.0.1"         # MySQL 主机
    port: 3306               # MySQL 端口
    user: "dbmaster"         # MySQL 用户名
    password: "dbmaster-123" # MySQL 密码
    db: "dbmaster"           # 数据库名
  chroma_path: "../data/chroma"     # ChromaDB 持久化目录

llm:
  default_provider: "openai"  # 默认 LLM 提供商
  providers:
    openai:
      api_key: "sk-..."       # OpenAI API Key
      base_url: "https://api.openai.com/v1"
      rca_model: "gpt-4o"     # RCA 分析模型
      report_model: "gpt-3.5-turbo"  # 报告生成模型
      embedding_model: "text-embedding-3-small"
    
    qwen:  # 通义千问 (阿里云)
      api_key: "sk-..."
      base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1"
      rca_model: "qwen-max"
      report_model: "qwen-plus"
      embedding_model: "text-embedding-v3"
    
    ollama:  # 本地模型
      base_url: "http://localhost:11434"
      model: "qwen2.5-coder"

perception:
  thresholds:
    slow_query_count: 10       # 慢查询数量阈值
    cpu_usage_pct: 80          # CPU 使用率阈值 (%)
    memory_usage_pct: 85       # 内存使用率阈值 (%)
    connection_usage_pct: 80   # 连接数使用率阈值 (%)
    lock_wait_count: 5         # 锁等待数量阈值
    replication_lag_seconds: 30 # 复制延迟阈值 (秒)
  check_interval_seconds: 60   # 异常检测间隔
  metrics_retention_days: 30   # 指标保留天数

execution:
  approval_timeout_minutes: 10  # 审批超时时间 (分钟)
  max_rollback_attempts: 3      # 最大回滚尝试次数

evolution:
  min_success_rate: 0.6         # Skill 最低成功率
```

### 环境变量配置

```bash
# 通过环境变量覆盖配置 (优先级高于 config.yml)
export DBGU_APP_DEBUG=false
export DBGU_LLM_OPENAI_API_KEY=sk-xxx
export DB_HOST=127.0.0.1
export DB_PASSWORD=your-mysql-password
```

---

## 🚀 启动与验证

### 1. 启动后端服务

```bash
cd backend
source .venv/bin/activate
python app.py
```

### 2. 验证服务状态

```bash
# 检查 API 健康
curl http://localhost:5000/api/health

# 检查实例列表 (应为空)
curl http://localhost:5000/api/instances

# 检查 WebSocket
# 浏览器访问 ws://localhost:5000/ws/metrics
```

### 3. 启动前端 (开发模式)

```bash
cd frontend
npm start
```

### 4. 验证采集 Agent

```bash
# 在目标主机测试采集
cd /opt/dbmaster-agent
python -c "from collectors.mysql_metrics import collect; print(collect())"
```

### 5. 注册 MySQL 实例

通过前端或 API 注册要监控的 MySQL 实例：

```bash
curl -X POST http://localhost:5000/api/instances \
  -H "Content-Type: application/json" \
  -d '{
    "name": "prod-mysql-01",
    "host": "192.168.1.100",
    "port": 3306,
    "username": "monitor",
    "password": "secure-password",
    "tags": ["production", "core"]
  }'
```

---

## 🏭 生产部署

### 1. 使用 Gunicorn 运行后端

```bash
# 安装 Gunicorn
pip install gunicorn

# 启动
gunicorn -w 4 -b 0.0.0.0:5000 \
  --access-logfile logs/access.log \
  --error-logfile logs/error.log \
  "app:app"
```

### 2. Systemd 服务配置

```bash
# /etc/systemd/system/dbmaster.service
[Unit]
Description=DBMaster Database Intelligence Platform
After=network.target

[Service]
Type=notify
User=dbmaster
Group=dbmaster
WorkingDirectory=/opt/DBMaster/backend
Environment="PATH=/opt/DBMaster/backend/.venv/bin"
ExecStart=/opt/DBMaster/backend/.venv/bin/gunicorn -w 4 -b 127.0.0.1:5000 "app:app"
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
# 启用服务
sudo systemctl daemon-reload
sudo systemctl enable dbmaster
sudo systemctl start dbmaster
sudo systemctl status dbmaster
```

### 3. Nginx 反向代理

```nginx
# /etc/nginx/sites-available/dbmaster
server {
    listen 80;
    server_name dbmaster.example.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # WebSocket 支持
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 86400;
    }
}
```

### 4. HTTPS 配置 (Let's Encrypt)

```bash
sudo certbot --nginx -d dbmaster.example.com
```

### 5. 采集 Agent 生产配置

```bash
# /etc/systemd/system/dbmaster-agent.service
[Unit]
Description=DBMaster Collection Agent
After=network.target mysql.service

[Service]
Type=simple
User=dbmaster-agent
WorkingDirectory=/opt/dbmaster-agent
Environment="PATH=/opt/dbmaster-agent/.venv/bin"
ExecStart=/opt/dbmaster-agent/.venv/bin/python agent.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

---

## 🔍 故障排查

### 常见问题

#### 1. 后端启动失败

```bash
# 检查端口占用
lsof -i :5000

# 检查 Python 依赖
pip check

# 查看详细日志
tail -f logs/error.log
```

#### 2. 数据库初始化失败

```bash
# 删除并重建数据库
rm data/dbmaster.db
python -c "from models.db import init_db; init_db()"
```

#### 3. ChromaDB 连接错误

```bash
# 检查 ChromaDB 目录权限
ls -la data/chroma/
chmod -R 755 data/chroma/
```

#### 4. 采集 Agent 无法连接

```bash
# 检查网络连通性
ping dbmaster-server
telnet dbmaster-server 5000

# 检查 Agent 日志
tail -f agent.log

# 测试 MySQL 连接
mysql -u monitor -p -e "SHOW STATUS;"
```

#### 5. LLM API 调用失败

```bash
# 测试 API Key
curl -H "Authorization: Bearer $OPENAI_API_KEY" \
  https://api.openai.com/v1/models

# 检查配置文件
cat config.yml | grep -A5 "llm:"
```

### 日志位置

| 组件 | 日志路径 |
|------|----------|
| 后端 | `backend/logs/error.log` |
| 采集 Agent | `collection_agent/agent.log` |
| Systemd | `journalctl -u dbmaster` |
| Nginx | `/var/log/nginx/dbmaster.error.log` |

### 获取帮助

- 📖 查看 [API 文档](./API.md)
- 🐛 提交 issue 到项目仓库
- 💬 联系开发团队

---

**安装完成后，请阅读 [README.md](./README.md) 了解使用指南。**