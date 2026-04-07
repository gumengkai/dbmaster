/**
 * WebSocket 服务 - 支持实时指标、告警和 Agent 进度推送
 * 
 * 功能:
 * - 自动重连机制
 * - 心跳检测
 * - 事件订阅/取消订阅
 * - Agent 审批支持
 */

import type { WebSocketMessage, MetricsData, Incident, AgentProgress } from '@/types';

type MessageHandler<T> = (data: T) => void;

interface WebSocketConfig {
  reconnectInterval: number;      // 重连间隔 (ms)
  maxReconnectAttempts: number;   // 最大重连次数
  heartbeatInterval: number;      // 心跳间隔 (ms)
}

class WebSocketService {
  private config: WebSocketConfig = {
    reconnectInterval: 5000,
    maxReconnectAttempts: 10,
    heartbeatInterval: 30000,
  };

  // Metrics WebSocket
  private metricsSocket: WebSocket | null = null;
  private metricsHandlers: Set<MessageHandler<MetricsData>> = new Set();
  private metricsHeartbeatTimer: number | null = null;

  // Incidents WebSocket
  private incidentsSocket: WebSocket | null = null;
  private incidentsHandlers: Set<MessageHandler<Incident>> = new Set();
  private incidentsHeartbeatTimer: number | null = null;

  // Agent Stream WebSocket
  private agentSocket: WebSocket | null = null;
  private agentHandlers: Set<MessageHandler<AgentProgress>> = new Set();
  private agentHeartbeatTimer: number | null = null;

  // 通用连接管理
  private reconnectAttempts: Map<string, number> = new Map();

  /**
   * 连接 Metrics WebSocket
   */
  connectMetrics(handler: MessageHandler<MetricsData>) {
    this.metricsHandlers.add(handler);
    
    if (this.metricsSocket?.readyState === WebSocket.OPEN) {
      return;
    }

    this.metricsSocket = this.createSocket(
      '/ws/metrics',
      'metrics',
      this.handleMetricsMessage.bind(this)
    );
  }

  /**
   * 断开 Metrics WebSocket
   */
  disconnectMetrics(handler?: MessageHandler<MetricsData>) {
    if (handler) {
      this.metricsHandlers.delete(handler);
    }

    if (this.metricsHandlers.size === 0 && this.metricsSocket) {
      this.stopHeartbeat('metrics');
      this.metricsSocket.close(1000, 'Client disconnect');
      this.metricsSocket = null;
    }
  }

  /**
   * 连接 Incidents WebSocket
   */
  connectIncidents(handler: MessageHandler<Incident>) {
    this.incidentsHandlers.add(handler);
    
    if (this.incidentsSocket?.readyState === WebSocket.OPEN) {
      return;
    }

    this.incidentsSocket = this.createSocket(
      '/ws/incidents',
      'incidents',
      this.handleIncidentsMessage.bind(this)
    );
  }

  /**
   * 断开 Incidents WebSocket
   */
  disconnectIncidents(handler?: MessageHandler<Incident>) {
    if (handler) {
      this.incidentsHandlers.delete(handler);
    }

    if (this.incidentsHandlers.size === 0 && this.incidentsSocket) {
      this.stopHeartbeat('incidents');
      this.incidentsSocket.close(1000, 'Client disconnect');
      this.incidentsSocket = null;
    }
  }

  /**
   * 连接 Agent Stream WebSocket
   */
  connectAgent(handler: MessageHandler<AgentProgress>) {
    this.agentHandlers.add(handler);
    
    if (this.agentSocket?.readyState === WebSocket.OPEN) {
      return;
    }

    this.agentSocket = this.createSocket(
      '/ws/agent-stream',
      'agent',
      this.handleAgentMessage.bind(this)
    );
  }

  /**
   * 断开 Agent Stream WebSocket
   */
  disconnectAgent(handler?: MessageHandler<AgentProgress>) {
    if (handler) {
      this.agentHandlers.delete(handler);
    }

    if (this.agentHandlers.size === 0 && this.agentSocket) {
      this.stopHeartbeat('agent');
      this.agentSocket.close(1000, 'Client disconnect');
      this.agentSocket = null;
    }
  }

  /**
   * 发送审批响应（仅 Agent Stream）
   */
  sendApproval(correlationId: string, approved: boolean, response?: string) {
    if (!this.agentSocket || this.agentSocket.readyState !== WebSocket.OPEN) {
      console.error('Agent WebSocket not connected');
      return false;
    }

    const message = {
      type: 'approval',
      data: {
        correlation_id: correlationId,
        approved,
        response,
      },
    };

    try {
      this.agentSocket.send(JSON.stringify(message));
      console.log('Approval sent:', correlationId, approved);
      return true;
    } catch (error) {
      console.error('Failed to send approval:', error);
      return false;
    }
  }

  /**
   * 创建 WebSocket 连接
   */
  private createSocket(
    path: string,
    type: string,
    onMessage: (data: any) => void
  ): WebSocket {
    const wsUrl = `ws://${window.location.host}${path}`;
    const ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      console.log(`✅ WebSocket connected: ${path}`);
      this.reconnectAttempts.set(type, 0);
      this.startHeartbeat(type);
    };

    ws.onmessage = (event) => {
      try {
        const message: WebSocketMessage<any> = JSON.parse(event.data);
        console.log(`📨 WebSocket message (${type}):`, message.type);

        // 过滤掉控制类消息，只处理业务数据
        const skipTypes = ['heartbeat', 'connected', 'disconnected', 'error', 'info'];
        if (skipTypes.includes(message.type)) {
          return;
        }

        onMessage(message.data);
      } catch (error) {
        console.error(`❌ WebSocket message parse error (${type}):`, error);
      }
    };

    ws.onclose = (event) => {
      console.log(`⚠️ WebSocket closed: ${path}, code: ${event.code}, reason: ${event.reason}`);
      this.stopHeartbeat(type);
      
      // 正常关闭（1000）不重连
      if (event.code === 1000) {
        return;
      }

      // 自动重连
      const attempts = this.reconnectAttempts.get(type) || 0;
      if (attempts < this.config.maxReconnectAttempts) {
        const nextAttempt = attempts + 1;
        this.reconnectAttempts.set(type, nextAttempt);
        
        const delay = Math.min(
          this.config.reconnectInterval + (attempts * 1000),
          30000
        );
        
        console.log(`🔄 Reconnecting to ${path} (attempt ${nextAttempt}/${this.config.maxReconnectAttempts}) in ${delay}ms...`);
        setTimeout(() => {
          this.recreateSocket(path, type, onMessage);
        }, delay);
      } else {
        console.error(`❌ Max reconnect attempts reached for ${path}`);
      }
    };

    ws.onerror = (error) => {
      console.error(`❌ WebSocket error (${type}):`, error);
    };

    return ws;
  }

  /**
   * 重新创建 Socket（用于重连）
   */
  private recreateSocket(path: string, type: string, onMessage: (data: any) => void) {
    let newSocket: WebSocket;
    
    switch (type) {
      case 'metrics':
        newSocket = this.createSocket(path, type, onMessage);
        this.metricsSocket = newSocket;
        break;
      case 'incidents':
        newSocket = this.createSocket(path, type, onMessage);
        this.incidentsSocket = newSocket;
        break;
      case 'agent':
        newSocket = this.createSocket(path, type, onMessage);
        this.agentSocket = newSocket;
        break;
      default:
        return;
    }
  }

  /**
   * 开始心跳
   */
  private startHeartbeat(type: string) {
    this.stopHeartbeat(type);
    
    const timer = window.setInterval(() => {
      let socket: WebSocket | null = null;
      
      switch (type) {
        case 'metrics':
          socket = this.metricsSocket;
          break;
        case 'incidents':
          socket = this.incidentsSocket;
          break;
        case 'agent':
          socket = this.agentSocket;
          break;
      }

      if (socket && socket.readyState === WebSocket.OPEN) {
        const message = { type: 'heartbeat' };
        socket.send(JSON.stringify(message));
      }
    }, this.config.heartbeatInterval);

    switch (type) {
      case 'metrics':
        this.metricsHeartbeatTimer = timer;
        break;
      case 'incidents':
        this.incidentsHeartbeatTimer = timer;
        break;
      case 'agent':
        this.agentHeartbeatTimer = timer;
        break;
    }
  }

  /**
   * 停止心跳
   */
  private stopHeartbeat(type: string) {
    let timer: number | null = null;
    
    switch (type) {
      case 'metrics':
        timer = this.metricsHeartbeatTimer;
        this.metricsHeartbeatTimer = null;
        break;
      case 'incidents':
        timer = this.incidentsHeartbeatTimer;
        this.incidentsHeartbeatTimer = null;
        break;
      case 'agent':
        timer = this.agentHeartbeatTimer;
        this.agentHeartbeatTimer = null;
        break;
    }

    if (timer) {
      window.clearInterval(timer);
    }
  }

  /**
   * 处理 Metrics 消息
   */
  private handleMetricsMessage(data: MetricsData) {
    this.metricsHandlers.forEach(handler => handler(data));
  }

  /**
   * 处理 Incidents 消息
   */
  private handleIncidentsMessage(data: Incident) {
    this.incidentsHandlers.forEach(handler => handler(data));
  }

  /**
   * 处理 Agent 消息
   */
  private handleAgentMessage(data: AgentProgress) {
    this.agentHandlers.forEach(handler => handler(data));
  }

  /**
   * 获取连接状态
   */
  getStatus() {
    return {
      metrics: this.metricsSocket?.readyState ?? WebSocket.CLOSED,
      incidents: this.incidentsSocket?.readyState ?? WebSocket.CLOSED,
      agent: this.agentSocket?.readyState ?? WebSocket.CLOSED,
    };
  }

  /**
   * 断开所有连接
   */
  disconnect() {
    this.stopHeartbeat('metrics');
    this.stopHeartbeat('incidents');
    this.stopHeartbeat('agent');

    if (this.metricsSocket) {
      this.metricsSocket.close(1000, 'Client disconnect');
      this.metricsSocket = null;
    }
    if (this.incidentsSocket) {
      this.incidentsSocket.close(1000, 'Client disconnect');
      this.incidentsSocket = null;
    }
    if (this.agentSocket) {
      this.agentSocket.close(1000, 'Client disconnect');
      this.agentSocket = null;
    }

    this.metricsHandlers.clear();
    this.incidentsHandlers.clear();
    this.agentHandlers.clear();
    this.reconnectAttempts.clear();
  }
}

// 导出单例
export const wsService = new WebSocketService();
export default wsService;