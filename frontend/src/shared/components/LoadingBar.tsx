import { usePreferences } from '../../stores';
import { useTranslation } from 'react-i18next';

export function LoadingBar() {
  const theme = usePreferences((state) => state.theme);
  const { t } = useTranslation();
  return <div className={`loading-bar ${theme}`} role="status" aria-label={t('common.loading')} />;
}
