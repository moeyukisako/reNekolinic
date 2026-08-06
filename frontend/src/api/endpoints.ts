export const endpoints = {
  auth: {
    me: '/auth/me',
    login: '/auth/login',
    refresh: '/auth/refresh',
    logout: '/auth/logout',
  },
  audit: {
    filters: '/operations/audit-log-filters',
    logs: '/operations/audit-logs',
    export: '/operations/audit-logs/export',
  },
  inventory: {
    drugs: '/inventory/drugs',
    overview: '/inventory/overview',
    adjustments: '/inventory/adjustments',
  },
  payments: '/payments',
  purchases: '/purchase-receipts',
  prescriptions: '/prescriptions',
  workflow: {
    tasks: '/workflow/tasks',
    stream: '/workflow/stream',
    claim: (taskId: string) => `/workflow/tasks/${taskId}/claim`,
    resolve: (taskId: string) => `/workflow/tasks/${taskId}/resolve`,
    cancel: (taskId: string) => `/workflow/tasks/${taskId}/cancel`,
  },
};
