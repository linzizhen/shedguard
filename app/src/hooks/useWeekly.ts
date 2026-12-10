/**
 * 本周小结 hook：一次请求拿到本周（或上周）的四个数字。
 *
 * 为什么放在服务端算：图片、状态、提醒、蜕皮记录分属四张表，
 * App 自己查四次再合并，口径迟早会和别处不一致。
 */
import { useQuery } from '@tanstack/react-query';

import { apiFetch } from '@/lib/api';
import { useServerUrl } from '@/lib/serverUrl';
import type { WeeklySummary } from '@/lib/types';

export function useWeeklySummary(weekOffset = 0) {
  const serverUrl = useServerUrl();
  return useQuery({
    queryKey: ['weekly-summary', serverUrl, weekOffset],
    queryFn: () =>
      apiFetch<WeeklySummary>(`/api/v1/weekly-summary?week_offset=${weekOffset}`),
    enabled: serverUrl !== '',
  });
}
