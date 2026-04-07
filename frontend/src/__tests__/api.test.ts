import { describe, it, expect, vi, beforeEach } from 'vitest';
import axios from 'axios';

// Mock axios before importing apiService
vi.mock('axios', () => {
  const mockAxios: any = {
    create: vi.fn(() => mockAxios),
    interceptors: {
      request: { use: vi.fn() },
      response: { use: vi.fn() },
    },
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  };
  return { default: mockAxios };
});

describe('ApiService', () => {
  let apiService: any;

  beforeEach(async () => {
    vi.clearAllMocks();
    const module = await import('@/services/api');
    apiService = module.apiService;
  });

  describe('Instance Management', () => {
    it('getInstances calls correct endpoint', async () => {
      const mockData = { items: [], total: 0 };
      (axios as any).get.mockResolvedValue(mockData);

      await apiService.getInstances({ page: 1, pageSize: 10 });
      expect((axios as any).get).toHaveBeenCalledWith('/instances', {
        params: { page: 1, pageSize: 10 },
      });
    });

    it('getInstance calls with id', async () => {
      const mockData = { id: 'inst-1', name: 'test' };
      (axios as any).get.mockResolvedValue(mockData);

      await apiService.getInstance('inst-1');
      expect((axios as any).get).toHaveBeenCalledWith('/instances/inst-1');
    });

    it('createInstance posts data', async () => {
      const data = { name: 'new-instance', host: '127.0.0.1', port: 3306 };
      (axios as any).post.mockResolvedValue({ id: 'inst-2', ...data });

      await apiService.createInstance(data);
      expect((axios as any).post).toHaveBeenCalledWith('/instances', data);
    });

    it('deleteInstance calls correct endpoint', async () => {
      (axios as any).delete.mockResolvedValue(undefined);

      await apiService.deleteInstance('inst-1');
      expect((axios as any).delete).toHaveBeenCalledWith('/instances/inst-1');
    });
  });

  describe('Incident Management', () => {
    it('getIncidents with filters', async () => {
      (axios as any).get.mockResolvedValue({ items: [] });

      await apiService.getIncidents({ status: 'active', level: 'critical' });
      expect((axios as any).get).toHaveBeenCalledWith('/incidents', {
        params: { status: 'active', level: 'critical' },
      });
    });

    it('acknowledgeIncident posts to correct endpoint', async () => {
      (axios as any).post.mockResolvedValue({ id: 'inc-1', status: 'acknowledged' });

      await apiService.acknowledgeIncident('inc-1');
      expect((axios as any).post).toHaveBeenCalledWith('/incidents/inc-1/acknowledge');
    });

    it('resolveIncident sends resolution', async () => {
      (axios as any).post.mockResolvedValue({ id: 'inc-1', status: 'resolved' });

      await apiService.resolveIncident('inc-1', '已修复索引');
      expect((axios as any).post).toHaveBeenCalledWith('/incidents/inc-1/resolve', {
        resolution: '已修复索引',
      });
    });
  });

  describe('Execution Plans', () => {
    it('approveExecutionPlan sends approval', async () => {
      (axios as any).post.mockResolvedValue({ id: 'plan-1', status: 'approved' });

      await apiService.approveExecutionPlan('plan-1', true, '同意执行');
      expect((axios as any).post).toHaveBeenCalledWith('/execution_plans/plan-1/approve', {
        approved: true,
        comment: '同意执行',
      });
    });

    it('executePlan triggers execution', async () => {
      (axios as any).post.mockResolvedValue({ id: 'plan-1', status: 'executing' });

      await apiService.executePlan('plan-1');
      expect((axios as any).post).toHaveBeenCalledWith('/execution_plans/plan-1/execute');
    });
  });

  describe('Knowledge Base', () => {
    it('searchKnowledge passes query', async () => {
      (axios as any).get.mockResolvedValue([]);

      await apiService.searchKnowledge('慢查询优化');
      expect((axios as any).get).toHaveBeenCalledWith('/knowledge/search', {
        params: { q: '慢查询优化' },
      });
    });

    it('createKnowledgeArticle posts data', async () => {
      const data = { title: '索引优化指南', content: '...' };
      (axios as any).post.mockResolvedValue({ id: 'kb-1', ...data });

      await apiService.createKnowledgeArticle(data);
      expect((axios as any).post).toHaveBeenCalledWith('/knowledge', data);
    });

    it('deleteKnowledgeArticle calls delete', async () => {
      (axios as any).delete.mockResolvedValue(undefined);

      await apiService.deleteKnowledgeArticle('kb-1');
      expect((axios as any).delete).toHaveBeenCalledWith('/knowledge/kb-1');
    });
  });
});
