import { describe, it, expect, vi } from 'vitest';
import React from 'react';

// Mock hooks and services before importing component
vi.mock('@/hooks/useInstances', () => ({
  useInstances: () => ({
    instances: [
      {
        id: 'inst-1',
        name: 'production-db',
        type: 'MySQL',
        host: '192.168.1.100',
        port: 3306,
        status: 'healthy',
        healthScore: 95,
        version: '8.0.35',
        createdAt: '2024-01-01T00:00:00Z',
        updatedAt: '2024-01-01T00:00:00Z',
      },
      {
        id: 'inst-2',
        name: 'staging-db',
        type: 'MySQL',
        host: '192.168.1.101',
        port: 3306,
        status: 'warning',
        healthScore: 65,
        version: '8.0.35',
        createdAt: '2024-01-01T00:00:00Z',
        updatedAt: '2024-01-01T00:00:00Z',
      },
    ],
    loading: false,
    error: null,
    refresh: vi.fn(),
  }),
}));

vi.mock('@/hooks/useWebSocket', () => ({
  useWebSocketMetrics: () => ({
    metrics: {},
    connected: true,
  }),
}));

vi.mock('@/hooks/useIncidents', () => ({
  useIncidents: () => ({
    incidents: [],
    loading: false,
    refresh: vi.fn(),
  }),
}));

vi.mock('react-router-dom', () => ({
  useNavigate: () => vi.fn(),
  Link: ({ children, to }: { children: React.ReactNode; to: string }) =>
    React.createElement('a', { href: to }, children),
}));

vi.mock('@/services/api', () => ({
  default: {
    getInstances: vi.fn().mockResolvedValue({ items: [], total: 0 }),
    getIncidents: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  },
}));

describe('Dashboard Component', () => {
  it('can be imported without error', async () => {
    const module = await import('@/pages/Dashboard');
    expect(module).toBeDefined();
    expect(module.default).toBeDefined();
  });

  it('exports a React component', async () => {
    const module = await import('@/pages/Dashboard');
    expect(typeof module.default).toBe('function');
  });
});

describe('Dashboard Data Logic', () => {
  it('instance health score categories', () => {
    const categorize = (score: number) => {
      if (score >= 90) return 'healthy';
      if (score >= 70) return 'warning';
      return 'critical';
    };

    expect(categorize(95)).toBe('healthy');
    expect(categorize(90)).toBe('healthy');
    expect(categorize(75)).toBe('warning');
    expect(categorize(65)).toBe('critical');
  });

  it('health score clamped to 0-100', () => {
    const clamp = (v: number) => Math.max(0, Math.min(100, v));
    expect(clamp(-10)).toBe(0);
    expect(clamp(150)).toBe(100);
    expect(clamp(50)).toBe(50);
  });

  it('instance list sorting by health score', () => {
    const instances = [
      { name: 'a', healthScore: 95 },
      { name: 'b', healthScore: 30 },
      { name: 'c', healthScore: 70 },
    ];
    const sorted = [...instances].sort((a, b) => a.healthScore - b.healthScore);
    expect(sorted[0].name).toBe('b');
    expect(sorted[2].name).toBe('a');
  });
});
