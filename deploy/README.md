# DBMaster 部署文档

本目录包含 DBMaster 的完整部署和运维工具集。

## 📁 目录结构

```
deploy/
├── README.md                 # 本文件
├── .env.example              # 环境变量模板
├── docker-compose.yml        # Docker Compose 完整栈
├── Dockerfile.backend        # 后端 Docker 镜像
├── Dockerfile.frontend       # 前端 Docker 镜像
├── nginx.conf                # Nginx 配置
├── deploy.sh                 # 一键部署脚本
├── backup.sh                 # 数据备份脚本
├── migrate.sh                # 数据库迁移脚本
├── systemd/                  # Linux systemd 配置
│   ├── dbmaster-backend.service
│   ├── dbmaster-frontend.service
│   └── dbmaster.env.example
├── launchd/                  # macOS launchd 配置
│   ├── com.dbmaster.backend.plist
│   └── com.dbmaster.frontend.plist
├── supervisor/               # Supervisord 配置 (可选)
│   └── dbmaster.conf
├── monitoring/               # 监控告警配置
│   ├── prometheus.yml        # Prometheus 配置
│   ├── alerts.yml            # 告警规则
│   ├── alertmanager.yml      # Alertmanager 配置
│   └── grafana/
│       ├── provisioning/
│       │   ├── dashboards.yml
│       │   └── datasources.yml
│       └── dashboards/
│           └── overview.json  # Grafana 仪表盘
├── migrations/               # 数据库迁移脚本
│   └── 001_init_schema.sql
├── seeds/                    # 种子数据
│   └── 01_default_alerts.sql
└── ci-cd/                    # CI/CD 配置
    └── .github/workflows/
        ├── ci.yml            # 持续集成
        └── cd.yml            # 持续部署
```

## 🚀 快速开始

### 方式一：Docker Compose 部署（推荐）

```bash
# 1. 进入部署目录
cd /Users/chenhuan/Desktop/DBMaster/deploy

# 2. 复制环境变量文件并修改
cp .env.example .env
vim .env  # 修改配置

# 3. 一键部署
chmod +x deploy.sh
./deploy.sh

# 4. 查看服务状态
docker-compose ps

# 5. 查看日志
docker-compose logs -f
```

**访问地址：**
- 前端：http://localhost/
- 后端 API: http://localhost/api/
- Grafana: http://localhost:3000 (admin/admin123)
- Prometheus: http://localhost:9090
- Alertmanager: http://localhost:9093

### 方式二：Linux systemd 部署

```bash
# 1. 使用一键部署脚本
./deploy.sh -m systemd

# 2. 或手动部署
sudo useradd -r -s /bin/false dbmaster
sudo mkdir -p /opt/dbmaster /var/log/dbmaster /etc/dbmaster
sudo cp -r ../* /opt/dbmaster/
sudo cp systemd/*.service /etc/systemd/system/
sudo cp systemd/dbmaster.env.example /etc/dbmaster/dbmaster.env
sudo systemctl daemon-reload
sudo systemctl enable dbmaster-backend dbmaster-frontend
sudo systemctl start dbmaster-backend dbmaster-frontend

# 3. 查看状态
sudo systemctl status dbmaster-backend
```

### 方式三：macOS launchd 部署

```bash
# 1. 使用一键部署脚本
./deploy.sh -m launchd

# 2. 或手动部署
sudo mkdir -p /opt/dbmaster /var/log/dbmaster
sudo cp -r ../* /opt/dbmaster/
sudo cp launchd/*.plist /Library/LaunchDaemons/
sudo launchctl load /Library/LaunchDaemons/com.dbmaster.backend.plist
sudo launchctl load /Library/LaunchDaemons/com.dbmaster.frontend.plist

# 3. 查看状态
sudo launchctl list | grep dbmaster
```

## 📋 部署脚本说明

### deploy.sh - 一键部署

```bash
# 显示帮助
./deploy.sh -h

# Docker 部署 (默认)
./deploy.sh

# systemd 部署 (Linux)
./deploy.sh -m systemd

# launchd 部署 (macOS)
./deploy.sh -m launchd

# 备份后重新部署
./deploy.sh -b -r

# 使用自定义环境变量
./deploy.sh -e /path/to/your.env
```

### backup.sh - 数据备份

```bash
# 完整备份
./backup.sh

# 仅备份数据库
./backup.sh -t database

# 仅备份文件
./backup.sh -t files

# 备份并清理 30 天前的旧数据
./backup.sh -c

# 自定义备份目录
./backup.sh -d /path/to/backups
```

### migrate.sh - 数据库迁移

```bash
# 查看迁移状态
./migrate.sh status

# 执行所有待处理迁移
./migrate.sh migrate

# 回滚到上一个版本
./migrate.sh rollback

# 回滚到指定版本
./migrate.sh rollback 003

# 创建新迁移
./migrate.sh create add_user_table

# 执行数据填充
./migrate.sh seed
```

## 🔧 配置说明

### 环境变量 (.env)

关键配置项：

```bash
# Flask 应用
FLASK_ENV=production
FLASK_DEBUG=0
SECRET_KEY=your-secret-key

# 数据库
# DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME configured above
MYSQL_ROOT_PASSWORD=change-me

# LLM
OPENAI_API_KEY=sk-your-key
LLM_PROVIDER=openai

# 监控
GRAFANA_ADMIN_PASSWORD=admin123

# 告警
ALERT_EMAIL=team@example.com
```

### Docker Compose 服务

| 服务名 | 端口 | 说明 |
|--------|------|------|
| frontend | 80 | Nginx 前端服务 |
| backend | 5000 | Flask 后端服务 |
| mysql | 3306 | MySQL 数据库 |
| prometheus | 9090 | Prometheus 监控 |
| grafana | 3000 | Grafana 可视化 |
| alertmanager | 9093 | Alertmanager 告警 |
| node-exporter | 9100 | 主机指标导出 |

## 🔍 监控告警

### Prometheus 指标

DBMaster 后端暴露以下指标：

- `http_requests_total` - HTTP 请求总数
- `http_request_duration_seconds` - 请求延迟分布
- `dbmaster_alerts_firing` - 活跃告警数
- `dbmaster_db_connections` - 数据库连接数

### Grafana 仪表盘

预置仪表盘：

- **DBMaster 系统概览** - CPU、内存、磁盘、API 请求、延迟、告警

访问 Grafana: http://localhost:3000

### 告警规则

预置告警：

- 服务宕机 (critical)
- CPU 使用率 > 80% (warning)
- 内存使用率 > 85% (warning)
- 磁盘空间 < 15% (warning)
- MySQL 连接数 > 80% (warning)

### 告警通知

支持多种通知渠道：

- 邮件通知
- Slack
- 钉钉
- Webhook 自定义

配置 `monitoring/alertmanager.yml` 修改通知渠道。

## 🔄 CI/CD

### GitHub Actions

项目包含两个工作流：

1. **CI (ci.yml)** - 持续集成
   - 后端测试 (pytest)
   - 前端测试 (ESLint, TypeScript)
   - Docker 镜像构建
   - 安全扫描 (Bandit, npm audit, Trivy)

2. **CD (cd.yml)** - 持续部署
   - 推送 Docker 镜像到 GHCR
   - 部署到生产环境
   - 触发数据备份

### 配置步骤

1. 创建 GitHub Secrets:
   - `GITHUB_TOKEN` (自动提供)
   - `SSH_PRIVATE_KEY` - 部署服务器 SSH 密钥
   - `DEPLOY_HOST` - 部署服务器地址
   - `DEPLOY_USER` - 部署用户名

2. 创建 Production Environment:
   - Settings → Environments → production
   - 添加部署分支保护

## 🛠️ 运维手册

### 日常运维

```bash
# 查看服务状态
docker-compose ps

# 重启服务
docker-compose restart backend

# 查看日志
docker-compose logs -f backend

# 进入容器
docker-compose exec backend bash

# 数据库备份
./backup.sh -c

# 数据库迁移
./migrate.sh migrate
```

### 故障排查

**后端服务无法启动：**

```bash
# 查看日志
docker-compose logs backend

# 检查端口占用
docker-compose exec backend netstat -tlnp

# 验证配置
docker-compose exec backend python -c "from config import get_config; print(get_config().port)"
```

**数据库连接失败：**

```bash
# 检查 MySQL 状态
docker-compose ps mysql

# 测试连接
docker-compose exec backend python -c "import pymysql; pymysql.connect(host='mysql', user='dbmaster', password='dbmaster-123')"
```

**监控数据缺失：**

```bash
# 检查 Prometheus 目标
curl http://localhost:9090/api/v1/targets

# 检查后端 metrics 端点
curl http://localhost/api/metrics
```

### 扩容升级

**增加后端实例：**

编辑 `docker-compose.yml`，修改 `backend` 服务的 `deploy` 配置：

```yaml
deploy:
  replicas: 3
  resources:
    limits:
      cpus: '2'
      memory: 2G
```

**数据库主从复制：**

参考 MySQL 官方文档配置主从复制，修改 `docker-compose.yml` 添加从节点。

### 安全加固

1. 修改默认密码 (MySQL, Grafana)
2. 配置 HTTPS (Nginx)
3. 启用防火墙
4. 定期更新依赖
5. 启用安全扫描 (CI/CD)

## 📞 支持

如有问题，请：

1. 查看日志：`docker-compose logs -f`
2. 检查配置：`.env` 文件
3. 查阅文档：[docs/](../docs/)
4. 提交 Issue: GitHub Issues