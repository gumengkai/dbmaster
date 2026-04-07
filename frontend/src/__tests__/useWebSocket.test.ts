import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';

// Mock WebSocket service
vi.mock('@/services/websocket', () => {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let metricsHandlers: Array<(data: any) => void> = [];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let incidentHandlers: Array<(data: any) => void> = [];

  return {
    default: {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      connectMetrics: vi.fn((handler: (data: any) => void) => {
        metricsHandlers.push(handler);
      }),
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      disconnectMetrics: vi.fn((handler: (data: any) => void) => {
        metricsHandlers = metricsHandlers.filter(h => h !== handler);
      }),
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      connectIncidents: vi.fn((handler: (data: any) => void) => {
        incidentHandlers.push(handler);
      }),
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      disconnectIncidents: vi.fn((handler: (data: any) => void) => {
        incidentHandlers = incidentHandlers.filter(h => h !== handler);
      }),
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      _simulateMetrics: (data: any) => {
        metricsHandlers.forEach(h => h(data));
      },
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      _simulateIncident: (data: any) => {
        incidentHandlers.forEach(h => h(data));
      },
    },
  };
});

import { useWebSocketMetrics, useWebSocketIncidents } from '@/hooks/useWebSocket';

describe('useWebSocketMetrics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('initializes with empty metrics and connected state', () => {
    const { result } = renderHook(() => useWebSocketMetrics());
    expect(result.current.metrics).toEqual({});
    expect(result.current.connected).toBe(true);
  });

  it('updates metrics when data received', async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const wsService = (await import('@/services/websocket')).default as any;
    const { result } = renderHook(() => useWebSocketMetrics());

    act(() => {
      wsService._simulateMetrics({
        instanceId: 'inst-1',
        cpu: 45,
        memory: 60,
      });
    });

    expect(result.current.metrics['inst-1']).toBeDefined();
    expect(result.current.metrics['inst-1'].cpu).toBe(45);
    expect(result.current.connected).toBe(true);
  });

  it('stores metrics for multiple instances', async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const wsService = (await import('@/services/websocket')).default as any;
    const { result } = renderHook(() => useWebSocketMetrics());

    act(() => {
      wsService._simulateMetrics({ instanceId: 'inst-1', cpu: 30 });
      wsService._simulateMetrics({ instanceId: 'inst-2', cpu: 70 });
    });

    expect(Object.keys(result.current.metrics)).toHaveLength(2);
  });

  it('disconnects on unmount', async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const wsService = (await import('@/services/websocket')).default as any;
    const { unmount } = renderHook(() => useWebSocketMetrics());
    unmount();
    expect(wsService.disconnectMetrics).toHaveBeenCalled();
  });
});

describe('useWebSocketIncidents', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('initializes with null latestIncident', () => {
    const { result } = renderHook(() => useWebSocketIncidents());
    expect(result.current.latestIncident).toBeNull();
    expect(result.current.connected).toBe(true);
  });

  it('updates latestIncident when data received', async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const wsService = (await import('@/services/websocket')).default as any;
    const { result } = renderHook(() => useWebSocketIncidents());

    const mockIncident = {
      id: 'inc-1',
      title: '慢查询超阈值',
      level: 'warning',
      status: 'active',
    };

    act(() => {
      wsService._simulateIncident(mockIncident);
    });

    expect(result.current.latestIncident).toBeDefined();
    expect(result.current.latestIncident?.id).toBe('inc-1');
  });

  it('disconnects on unmount', async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const wsService = (await import('@/services/websocket')).default as any;
    const { unmount } = renderHook(() => useWebSocketIncidents());
    unmount();
    expect(wsService.disconnectIncidents).toHaveBeenCalled();
  });
});
