import { Button, Popover, Select, Space, Tooltip, Typography } from 'antd';
import { ArrowDownUp, ListFilter } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export type ListOption = { value: string; label: string };

type ListToolbarProps = {
  sortValue: string;
  sortOptions: ListOption[];
  onSortChange: (value: string) => void;
  groupValue?: string;
  groupOptions?: ListOption[];
  onGroupChange?: (value: string) => void;
  groupLabel?: string;
  groupTitle?: string;
};

export function ListToolbar({ sortValue, sortOptions, onSortChange, groupValue, groupOptions, onGroupChange, groupLabel, groupTitle }: ListToolbarProps) {
  const { t } = useTranslation();
  const filterMode = groupOptions?.some((option) => option.value === 'low' || option.value === 'expiring') ?? false;
  const resolvedGroupLabel = groupLabel || (filterMode ? t('toolbar.filter') : t('toolbar.group'));
  const resolvedGroupTitle = groupTitle || (filterMode ? t('toolbar.filter') : t('toolbar.grouping'));
  const groupContent = groupOptions && onGroupChange ? <div className="list-popover-content"><Typography.Text strong>{resolvedGroupTitle}</Typography.Text><Select aria-label={resolvedGroupTitle} value={groupValue} options={groupOptions} onChange={onGroupChange} /></div> : null;
  const sortContent = <div className="list-popover-content"><Typography.Text strong>{t('toolbar.sorting')}</Typography.Text><Select aria-label={t('toolbar.sorting')} value={sortValue} options={sortOptions} onChange={onSortChange} /></div>;
  return <Space className="list-toolbar" size={4}><Popover trigger="click" placement="bottomRight" content={groupContent}>{groupContent ? <Tooltip title={resolvedGroupLabel}><Button aria-label={resolvedGroupLabel} shape="circle" icon={<ListFilter size={16} />} /></Tooltip> : null}</Popover><Popover trigger="click" placement="bottomRight" content={sortContent}><Tooltip title={t('toolbar.sort')}><Button aria-label={t('toolbar.sort')} shape="circle" icon={<ArrowDownUp size={16} />} /></Tooltip></Popover></Space>;
}
