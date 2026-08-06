import { useQuery } from '@tanstack/react-query';
import { api } from '../../api';

export type Patient = { id: string; name: string; gender: string; phone?: string; id_card?: string; created_at?: string };
export function usePatients(search: string) {
  return useQuery({ queryKey: ['patients', search], queryFn: async () => (await api.get('/patients', { params: { search: search || undefined, page_size: 50 } })).data });
}
