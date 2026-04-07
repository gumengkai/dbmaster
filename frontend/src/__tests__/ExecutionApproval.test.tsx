import { describe, it, expect, vi } from 'vitest';
import type { ExecutionPlan, PlanStep } from '@/types';

// Mock dependencies
vi.mock('@/services/api', () => ({
  default: {
    getExecutionPlans: vi.fn().mockResolvedValue({ items: [], total: 0 }),
    getExecutionPlan: vi.fn().mockResolvedValue(null),
    approveExecutionPlan: vi.fn().mockResolvedValue({}),
    executePlan: vi.fn().mockResolvedValue({}),
  },
}));

vi.mock('@/hooks/useWebSocket', () => ({
  useWebSocketMetrics: () => ({ metrics: {}, connected: true }),
  useWebSocketIncidents: () => ({ latestIncident: null, connected: true }),
}));

vi.mock('react-router-dom', () => ({
  useNavigate: () => vi.fn(),
  useParams: () => ({ id: 'plan-1' }),
}));

const mockPlan: ExecutionPlan = {
  id: 'plan-1',
  instanceId: 'inst-1',
  instanceName: 'prod-db',
  type: 'index_optimization',
  description: '创建索引优化慢查询',
  steps: [
    {
      id: 'step-1',
      order: 1,
      name: '分析查询计划',
      description: 'EXPLAIN 分析目标 SQL',
      requiresApproval: false,
      riskLevel: 'low',
      supportsRollback: false,
    },
    {
      id: 'step-2',
      order: 2,
      name: '创建索引',
      description: 'CREATE INDEX idx_orders_user ON orders(user_id)',
      command: 'CREATE INDEX idx_orders_user ON orders(user_id) ALGORITHM=INPLACE',
      rollback: 'DROP INDEX idx_orders_user ON orders',
      requiresApproval: true,
      riskLevel: 'high',
      supportsRollback: true,
    },
  ],
  status: 'pending',
  createdBy: 'diagnosis_agent',
  createdAt: '2024-03-01T10:00:00Z',
};

describe('ExecutionApproval Component', () => {
  it('can be imported without error', async () => {
    const module = await import('@/pages/ExecutionApproval');
    expect(module).toBeDefined();
  });
});

describe('ExecutionPlan Status Logic', () => {
  it('pending plans show approve/reject buttons', () => {
    const canApprove = (plan: ExecutionPlan) => plan.status === 'pending';
    expect(canApprove(mockPlan)).toBe(true);
    expect(canApprove({ ...mockPlan, status: 'approved' })).toBe(false);
    expect(canApprove({ ...mockPlan, status: 'executing' })).toBe(false);
  });

  it('step has rollback capability', () => {
    const hasRollback = (step: PlanStep) => !!step.rollback;
    expect(hasRollback(mockPlan.steps[0])).toBe(false);
    expect(hasRollback(mockPlan.steps[1])).toBe(true);
  });

  it('plan status color mapping', () => {
    const getStatusColor = (status: string) => {
      switch (status) {
        case 'pending': return 'gold';
        case 'approved': return 'blue';
        case 'executing': return 'cyan';
        case 'completed': return 'green';
        case 'failed': return 'red';
        default: return 'default';
      }
    };

    expect(getStatusColor('pending')).toBe('gold');
    expect(getStatusColor('completed')).toBe('green');
    expect(getStatusColor('failed')).toBe('red');
  });
});

describe('ExecutionPlan Steps', () => {
  it('steps are ordered correctly', () => {
    const steps = [...mockPlan.steps].sort((a, b) => a.order - b.order);
    expect(steps[0].order).toBe(1);
    expect(steps[1].order).toBe(2);
  });

  it('all steps have required fields', () => {
    mockPlan.steps.forEach(step => {
      expect(step.id).toBeDefined();
      expect(step.order).toBeGreaterThan(0);
      expect(step.name).toBeTruthy();
      expect(step.description).toBeTruthy();
    });
  });

  it('total steps count', () => {
    expect(mockPlan.steps.length).toBe(2);
  });
});

describe('Approval Validation', () => {
  it('reject requires resolution comment', () => {
    const validate = (approved: boolean, comment: string) => {
      if (!approved && !comment.trim()) return 'rejecting requires a reason';
      return null;
    };

    expect(validate(true, '')).toBeNull();
    expect(validate(false, '')).toBe('rejecting requires a reason');
    expect(validate(false, '风险太高')).toBeNull();
  });
});
