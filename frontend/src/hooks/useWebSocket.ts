import { useState, useEffect, useCallback } from 'react';
import wsService from '@/services/websocket';
import type { MetricsData, Incident } from '@/types';

export function useWebSocketMetrics() {
  const [metrics, setMetrics] = useState<Record<string, MetricsData>>({});
  const [connected, setConnected] = useState(false);

  const handleMetrics = useCallback((data: MetricsData) => {
    const key = data.instanceId ?? data.instance ?? 'unknown';
    setMetrics(prev => ({
      ...prev,
      [key]: data,
    }));
    setConnected(true);
  }, []);

  useEffect(() => {
    wsService.connectMetrics(handleMetrics);
    setConnected(true);

    return () => {
      wsService.disconnectMetrics(handleMetrics);
    };
  }, [handleMetrics]);

  return { metrics, connected };
}

export function useWebSocketIncidents() {
  const [latestIncident, setLatestIncident] = useState<Incident | null>(null);
  const [connected, setConnected] = useState(false);

  const handleIncident = useCallback((data: Incident) => {
    setLatestIncident(data);
    setConnected(true);
  }, []);

  useEffect(() => {
    wsService.connectIncidents(handleIncident);
    setConnected(true);

    return () => {
      wsService.disconnectIncidents(handleIncident);
    };
  }, [handleIncident]);

  return { latestIncident, connected };
}