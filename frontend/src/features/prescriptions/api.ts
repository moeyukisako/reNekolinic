import { useQuery } from '@tanstack/react-query';
import { api } from '../../api';
export function usePrescriptions() { return useQuery({ queryKey: ['prescriptions'], queryFn: async () => (await api.get('/prescriptions', { params: { page_size: 50 } })).data }); }
