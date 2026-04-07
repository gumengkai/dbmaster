import { useState, useEffect } from 'react';
import apiService from '@/services/api';
import type { Instance } from '@/types';

export function useInstances() {
  const [instances, setInstances] = useState<Instance[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchInstances = async () => {
    try {
      setLoading(true);
      const response = await apiService.getInstances({ pageSize: 100 });
      setInstances(response.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch instances');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchInstances();
  }, []);

  return { instances, loading, error, refresh: fetchInstances };
}