import { Alert } from 'antd';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { EmptyText } from './EmptyText';

type QueryStateProps = { loading?: boolean; error?: unknown; empty?: boolean; children: ReactNode };

export function QueryState({ loading = false, error, empty = false, children }: QueryStateProps) {
  const { t } = useTranslation();
  if (loading) return <div className="query-state query-state-loading" aria-busy="true" />;
  if (error) {
    const response = (error as { response?: { data?: { error?: { message?: string }; detail?: string } } }).response?.data;
    return <Alert type="error" showIcon message={response?.error?.message || response?.detail || t('common.loadFailed')} />;
  }
  if (empty) return <EmptyText />;
  return <>{children}</>;
}
