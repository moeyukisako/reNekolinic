import { useQuery } from '@tanstack/react-query';
import { api } from '../../api';
export function usePrescriptions(search = '') { return useQuery({ queryKey: ['prescriptions', search], queryFn: async () => (await api.get('/prescriptions', { params: { search: search || undefined, page_size: 50 } })).data }); }
