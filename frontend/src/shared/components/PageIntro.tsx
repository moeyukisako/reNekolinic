import { Space, Tag, Typography } from 'antd';
import { useTranslation } from 'react-i18next';

export function PageIntro({ title, description, extra }: { title: string; description?: string; extra?: React.ReactNode }) {
  return (
    <div className="page-intro">
      <div>
        <Typography.Title level={2}>{title}</Typography.Title>
        {description && <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>}
      </div>
      {extra && <Space>{extra}</Space>}
    </div>
  );
}

export function StatusTag({ value }: { value?: string | null }) {
  const { t } = useTranslation();
  const color = value === 'PAID' || value === 'RECEIVED' || value === 'ACTIVE' ? 'green' : value === 'CANCELLED' ? 'red' : 'blue';
  return <Tag color={color}>{value ? t(`status.${value}`, { defaultValue: value }) : t('common.none')}</Tag>;
}
