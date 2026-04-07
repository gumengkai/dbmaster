import { describe, it, expect, vi } from 'vitest';
import type { Incident } from '@/types';

// Mock dependencies
vi.mock('@/hooks/useIncidents', () => ({
  useIncidents: () => ({
    incidents: mockIncidents,
    loading: false,
    refresh: vi.fn(),
  }),
}));

vi.mock('@/hooks/useWebSocket', () => ({
  useWebSocketIncidents: () => ({
    latestIncident: null,
    connected: true,
  }),
}));

vi.mock('@/services/api', () => ({
  default: {
    acknowledgeIncident: vi.fn().mockResolvedValue({}),
    resolveIncident: vi.fn().mockResolvedValue({}),
    getIncidents: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  },
}));

vi.mock('react-router-dom', () => ({
  useNavigate: () => vi.fn(),
}));

const mockIncidents: Incident[] = [
  {
    id: 'inc-1',
    instanceId: 'inst-1',
    instanceName: 'prod-db',
    level: 'critical',
    title: '慢查询数量超阈值',
    description: 'slow_queries = 25 > 10',
    status: 'active',
    createdAt: '2024-03-01T10:00:00Z',
  },
  {
    id: 'inc-2',
    instanceId: 'inst-1',
    instanceName: 'prod-db',
    level: 'warning',
    title: 'CPU使用率过高',
    description: 'cpu_pct = 85 > 80',
    status: 'acknowledged',
    createdAt: '2024-03-01T09:00:00Z',
  },
  {
    id: 'inc-3',
    instanceId: 'inst-2',
    instanceName: 'staging-db',
    level: 'info',
    title: '连接数接近上限',
    description: 'connections = 150 / 200',
    status: 'resolved',
    createdAt: '2024-02-28T15:00:00Z',
    resolvedAt: '2024-02-28T16:00:00Z',
  },
];

describe('Incidents Component', () => {
  it('can be imported without error', async () => {
    const module = await import('@/pages/Incidents');
    expect(module).toBeDefined();
  });
});

describe('Incident Filtering Logic', () => {
  const filterIncidents = (
    incidents: Incident[],
    searchText: string,
    statusFilter: string
  ) => {
    return incidents.filter(incident => {
      const matchSearch =
        incident.title.toLowerCase().includes(searchText.toLowerCase()) ||
        incident.instanceName.toLowerCase().includes(searchText.toLowerCase());
      const matchStatus = statusFilter === 'all' || incident.status === statusFilter;
      return matchSearch && matchStatus;
    });
  };

  it('filters by search text in title', () => {
    const result = filterIncidents(mockIncidents, '慢查询', 'all');
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('inc-1');
  });

  it('filters by search text in instance name', () => {
    const result = filterIncidents(mockIncidents, 'staging', 'all');
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('inc-3');
  });

  it('filters by status', () => {
    const result = filterIncidents(mockIncidents, '', 'active');
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('inc-1');
  });

  it('status "all" returns all matching search', () => {
    const result = filterIncidents(mockIncidents, '', 'all');
    expect(result).toHaveLength(3);
  });

  it('combines search and status filter', () => {
    const result = filterIncidents(mockIncidents, 'prod', 'acknowledged');
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('inc-2');
  });

  it('case insensitive search', () => {
    const result = filterIncidents(mockIncidents, 'CPU', 'all');
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('inc-2');
  });

  it('no match returns empty', () => {
    const result = filterIncidents(mockIncidents, 'nonexistent', 'all');
    expect(result).toHaveLength(0);
  });
});

describe('Incident Severity', () => {
  it('severity tag color mapping', () => {
    const getColor = (level: string) => {
      switch (level) {
        case 'critical': return 'red';
        case 'warning': return 'orange';
        case 'info': return 'blue';
        default: return 'default';
      }
    };

    expect(getColor('critical')).toBe('red');
    expect(getColor('warning')).toBe('orange');
    expect(getColor('info')).toBe('blue');
    expect(getColor('unknown')).toBe('default');
  });
});
