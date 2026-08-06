import { useTranslation } from 'react-i18next';

export function EmptyText(_props: { description?: unknown } = {}) {
  const { t } = useTranslation();

  return <div className="empty-text">{t('common.empty')}</div>;
}
