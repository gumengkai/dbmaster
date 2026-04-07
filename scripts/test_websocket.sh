#!/bin/bash

# DBMaster WebSocket 测试脚本

set -e

echo "=========================================="
echo "🔌 DBMaster WebSocket 测试脚本"
echo "=========================================="

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# 检查 Python 环境
echo -e "\n${YELLOW}[1/4] 检查 Python 环境...${NC}"
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}错误：未找到 python3${NC}"
    exit 1
fi
echo -e "${GREEN}✓ Python 环境正常${NC}"

# 检查依赖
echo -e "\n${YELLOW}[2/4] 检查依赖包...${NC}"
cd "$(dirname "$0")/../backend"

if ! python3 -c "import flask_sock" 2>/dev/null; then
    echo -e "${YELLOW}安装依赖...${NC}"
    pip3 install -r requirements.txt
else
    echo -e "${GREEN}✓ 依赖包已安装${NC}"
fi

# 启动后端服务（后台）
echo -e "\n${YELLOW}[3/4] 启动后端服务...${NC}"

# 检查是否已有服务运行
if lsof -ti:5000 > /dev/null 2>&1; then
    echo -e "${YELLOW}端口 5000 已被占用，先停止现有服务...${NC}"
    kill $(lsof -ti:5000) 2>/dev/null || true
    sleep 2
fi

echo -e "${YELLOW}启动 Flask 服务（后台运行）...${NC}"
cd ..
nohup python3 backend/app.py > /tmp/dbmaster_ws_test.log 2>&1 &
PID=$!
echo $PID > /tmp/dbmaster_ws_test.pid

# 等待服务启动
echo -e "${YELLOW}等待服务启动...${NC}"
sleep 3

# 检查服务是否正常启动
if lsof -ti:5000 > /dev/null 2>&1; then
    echo -e "${GREEN}✓ 服务已启动 (PID: $PID)${NC}"
else
    echo -e "${RED}✗ 服务启动失败，查看日志：/tmp/dbmaster_ws_test.log${NC}"
    exit 1
fi

# 测试 WebSocket 端点
echo -e "\n${YELLOW}[4/4] 测试 WebSocket 端点...${NC}"

# 测试健康检查
echo -e "\n${YELLOW}测试健康检查端点...${NC}"
if curl -s http://localhost:5000/api/health | grep -q "ok"; then
    echo -e "${GREEN}✓ 健康检查通过${NC}"
else
    echo -e "${RED}✗ 健康检查失败${NC}"
fi

# 测试 WebSocket 统计端点
echo -e "\n${YELLOW}测试 WebSocket 统计端点...${NC}"
if curl -s http://localhost:5000/ws/stats | grep -q "total_clients"; then
    echo -e "${GREEN}✓ WebSocket 统计端点正常${NC}"
else
    echo -e "${RED}✗ WebSocket 统计端点异常${NC}"
fi

# 提供测试建议
echo -e "\n${GREEN}=========================================="
echo "✅ WebSocket 服务测试完成！"
echo "==========================================${NC}"

echo -e "\n${YELLOW}📝 接下来可以：${NC}"
echo ""
echo "1. 打开浏览器访问演示页面:"
echo -e "   ${GREEN}open frontend/examples/ws-demo.html${NC}"
echo ""
echo "2. 使用 websocat 测试 WebSocket 连接:"
echo -e "   ${GREEN}websocat ws://localhost:5000/ws/metrics${NC}"
echo ""
echo "3. 运行集成测试:"
echo -e "   ${GREEN}python backend/examples/websocket_agent_usage.py${NC}"
echo ""
echo "4. 运行单元测试:"
echo -e "   ${GREEN}pytest backend/tests/test_websocket.py -v${NC}"
echo ""
echo "5. 查看服务日志:"
echo -e "   ${GREEN}tail -f /tmp/dbmaster_ws_test.log${NC}"
echo ""

echo -e "${YELLOW}停止服务:${NC}"
echo -e "   ${GREEN}kill \$(cat /tmp/dbmaster_ws_test.pid)${NC}"
echo ""
echo -e "${YELLOW}或手动停止:${NC}"
echo -e "   ${GREEN}kill \$(lsof -ti:5000)${NC}"
echo ""

echo -e "${GREEN}==========================================${NC}"