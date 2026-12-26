import type { QueryClient } from '@tanstack/react-query';

const stockKeys = new Set(['inventory-overview', 'dashboard-inventory-alerts']);
const orderKeys = new Set([
  ...stockKeys, 'pharmacy-queue', 'workflow-tasks', 'patient-prescriptions',
  'prescription', 'prescriptions', 'prescription-payment', 'prescription-refunds', 'prescription-returns',
  'retail-order', 'retail-orders', 'retail-payment', 'retail-refunds', 'payments', 'payment-refunds',
]);

// Inactive screens are marked stale; only mounted views fetch immediately.
export function invalidateStock(client: QueryClient) {
  return client.invalidateQueries({ predicate: query => stockKeys.has(String(query.queryKey[0])) });
}

export function invalidateOrders(client: QueryClient) {
  return client.invalidateQueries({ predicate: query => orderKeys.has(String(query.queryKey[0])) });
}
