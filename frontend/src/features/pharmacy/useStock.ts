import { useQuery } from '@tanstack/react-query';
import { allPages } from '../../api/pages';

type Stock = {
  drug_id: string;
  sellable_quantity_min: number;
  reserved_quantity_min: number;
  batch_count: number;
  next_expiry: string | null;
  expired_batches: number;
};

export function useStock(enabled = true) {
  return useQuery({
    queryKey: ['inventory-overview', 'summary'], enabled, staleTime: 0,
    queryFn: ({ signal }) => allPages<Stock>('/inventory/drug-summary', {}, signal),
    select: ({ items }) => new Map(items.map(item => [item.drug_id, item])),
  });
}
