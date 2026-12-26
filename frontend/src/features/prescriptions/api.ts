import { allPages } from '../../api/pages';
import { useQuery } from '@tanstack/react-query';
import type { Prescription } from './types';
export function usePrescriptions(search = '') { return useQuery({ queryKey: ['prescriptions', search], queryFn: ({ signal }) => allPages<Prescription>('/prescriptions', { search: search || undefined }, signal) }); }
