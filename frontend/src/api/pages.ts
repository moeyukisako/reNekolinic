import { client } from './client';

type Page<T> = { items: T[]; total: number; page: number; page_size: number };

// Exhaust bounded reference lists used for selection, grouping or cross-row totals.
export async function allPages<T>(url: string, params: Record<string, unknown> = {}, signal?: AbortSignal) {
  const items: T[] = [];
  for (let page = 1; ; page++) {
    const { data } = await client.get<Page<T>>(url, { params: { ...params, page, page_size: 100 }, signal });
    if (data.page !== page || (!data.items.length && items.length < data.total)) {
      throw new Error('Incomplete paginated response');
    }
    items.push(...data.items);
    if (items.length >= data.total) return { items, total: data.total };
  }
}
