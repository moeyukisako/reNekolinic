import { useQuery } from '@tanstack/react-query';
import { api } from '../../api';

/** `age` is maintained by the API — derived from `birth_date` on every write when
 *  one is on file — so it is always present and never stale. */
export type Patient = {
  id: string;
  name: string;
  gender: string;
  phone?: string;
  id_card?: string;
  birth_date?: string | null;
  age?: number;
  metadata?: Record<string, unknown>;
  created_at?: string;
};
export function usePatients(search: string) {
  return useQuery({ queryKey: ['patients', search], queryFn: async () => (await api.get('/patients', { params: { search: search || undefined, page_size: 50 } })).data });
}
