import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { Button, DatePicker, Dropdown, Popover, Table, Tag, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { ArrowDownUp, CalendarRange, Download, ListFilter, ListChecks, UserRound } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { EmptyText } from '../../shared/components/EmptyText';
import { formatDate } from '../../shared/format';
import { useAuth, useNotifications, usePreferences } from '../../stores';

type AuditDetail = {
  id: string;
  event_id: string | null;
  table_name: string;
  record_id: string;
  action: string;
  before_data: Record<string, unknown> | null;
  after_data: Record<string, unknown> | null;
  operator_id: string;
  operator_name: string | null;
  request_id: string | null;
  created_at: string;
};

type AuditOperation = {
  id: string;
  event_type: string;
  aggregate_type: string;
  aggregate_id: string;
  operator_id: string | null;
  operator_name: string | null;
  request_id: string | null;
  payload: Record<string, unknown>;
  occurred_at: string;
  detail_count: number;
};

type AuditOperationPage = {
  items: AuditOperation[];
  total: number;
  page: number;
  page_size: number;
};

const actionColors: Record<string, string> = {
  INSERT: 'green',
  UPDATE: 'blue',
  DELETE: 'red',
};

function AuditOperationDetails({ eventId }: { eventId: string }) {
  const { t } = useTranslation();
  const details = useQuery<AuditDetail[]>({
    queryKey: ['audit-operation-details', eventId],
    queryFn: async () => (await api.get(`/operations/audit-operations/${eventId}/details`)).data,
  });
  const columns: TableColumnsType<AuditDetail> = [
    { title: t('audit.table'), dataIndex: 'table_name', width: 170 },
    { title: t('audit.action'), dataIndex: 'action', width: 100, render: (value: string) => <Tag color={actionColors[value]}>{value}</Tag> },
    { title: t('audit.recordId'), dataIndex: 'record_id', width: 300, render: (value: string) => <span className="monospace-value">{value}</span> },
    { title: t('audit.createdAt'), dataIndex: 'created_at', width: 190, render: (value: string) => formatDate(value) },
  ];
  if (details.isError) return <Typography.Text type="danger">{t('common.loadFailed')}</Typography.Text>;
  if (!details.data?.length) return <EmptyText />;
  return (
    <Table<AuditDetail>
      className="audit-detail-table"
      rowKey="id"
      columns={columns}
      dataSource={details.data}
      pagination={false}
      scroll={{ x: 760 }}
      expandable={{
        expandedRowRender: (record) => (
          <div className="audit-change-grid">
            <section><Typography.Text strong>{t('audit.before')}</Typography.Text><pre>{record.before_data ? JSON.stringify(record.before_data, null, 2) : t('common.none')}</pre></section>
            <section><Typography.Text strong>{t('audit.after')}</Typography.Text><pre>{record.after_data ? JSON.stringify(record.after_data, null, 2) : t('common.none')}</pre></section>
          </div>
        ),
      }}
    />
  );
}

export function AuditPage() {
  const { t } = useTranslation();
  const user = useAuth((state) => state.user);
  const notify = useNotifications((state) => state.push);
  const pageSize = usePreferences((state) => state.pageSize);
  const allowed = user?.permissions.includes('audit:read') ?? false;
  const batchSize = Math.max(pageSize, 40);
  const [tableName, setTableName] = useState<string>();
  const [operatorId, setOperatorId] = useState<string>();
  const [action, setAction] = useState<string>();
  const [order, setOrder] = useState<'asc' | 'desc'>('desc');
  const [dateRangeText, setDateRangeText] = useState('');
  const [createdFrom, setCreatedFrom] = useState<string>();
  const [createdTo, setCreatedTo] = useState<string>();
  const [datePickerOpen, setDatePickerOpen] = useState(false);
  const [activeFilter, setActiveFilter] = useState<string>();
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  const filters = useQuery({
    queryKey: ['audit-log-filters'],
    queryFn: async () => (await api.get('/operations/audit-log-filters')).data,
    enabled: allowed,
  });
  const operations = useInfiniteQuery<AuditOperationPage>({
    queryKey: [
      'audit-operations',
      { tableName, operatorId, action, order, createdFrom, createdTo, batchSize },
    ],
    initialPageParam: 1,
    queryFn: async ({ pageParam }) => (
      await api.get('/operations/audit-operations', {
        params: {
          table_name: tableName,
          operator_id: operatorId,
          action,
          order,
          created_from: createdFrom,
          created_to: createdTo,
          page: pageParam,
          page_size: batchSize,
        },
      })
    ).data,
    getNextPageParam: (lastPage) => (
      lastPage.page * lastPage.page_size < lastPage.total
        ? lastPage.page + 1
        : undefined
    ),
    enabled: allowed,
  });
  const exportLogs = async () => {
    try {
      const response = await api.get('/operations/audit-logs/export', {
        params: { table_name: tableName, operator_id: operatorId, action, order, created_from: createdFrom, created_to: createdTo },
        responseType: 'blob',
      });
      const blob = response.data instanceof Blob ? response.data : new Blob([response.data], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'nekolinic-audit.csv';
      anchor.style.display = 'none';
      document.body.appendChild(anchor);
      anchor.click();
      window.setTimeout(() => {
        anchor.remove();
        URL.revokeObjectURL(url);
      }, 1000);
    } catch (error: unknown) {
      const response = (error as { response?: { data?: { error?: { message?: string }; detail?: string } } }).response?.data;
      notify({ title: t('audit.exportFailed'), message: response?.error?.message || response?.detail || t('common.loadFailed'), level: 'error' });
    }
  };

  const rows = useMemo(
    () => operations.data?.pages.flatMap((page) => page.items) || [],
    [operations.data],
  );
  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel || !operations.hasNextPage) {
      return undefined;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting && operations.hasNextPage && !operations.isFetchingNextPage) {
          void operations.fetchNextPage();
        }
      },
      { rootMargin: '240px 0px' },
    );
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [operations.fetchNextPage, operations.hasNextPage, operations.isFetchingNextPage]);

  if (!allowed) {
    return <div className="forbidden-page">{t('audit.forbidden')}</div>;
  }

  const tableOptions = (filters.data?.tables || []).map((value: string) => ({ label: value, value }));
  const actionOptions = (filters.data?.actions || []).map((value: string) => ({ label: value, value }));
  const operatorOptions = (filters.data?.operators || []).map((operator: { id: string; name: string }) => ({
    label: operator.name,
    value: operator.id,
  }));
  const columns: TableColumnsType<AuditOperation> = [
    {
      title: t('audit.createdAt'),
      dataIndex: 'occurred_at',
      width: 190,
      render: (value: string) => formatDate(value),
    },
    {
      title: t('audit.operationType'),
      dataIndex: 'event_type',
      width: 230,
      render: (value: string) => <Tag color="purple">{value}</Tag>,
    },
    {
      title: t('audit.summary'),
      key: 'summary',
      width: 240,
      render: (_, row) => <span>{typeof row.payload.summary === 'string' ? row.payload.summary : row.event_type}</span>,
    },
    {
      title: t('audit.operator'),
      dataIndex: 'operator_name',
      width: 220,
      render: (value: string | null, row) => (
        <div className="audit-operator">
          <strong>{value || t('common.unknown')}</strong>
          <span>{row.operator_id || t('common.none')}</span>
        </div>
      ),
    },
    {
      title: t('audit.aggregate'),
      key: 'aggregate',
      width: 290,
      render: (_, row) => <div className="audit-operator"><strong>{row.aggregate_type}</strong><span className="monospace-value">{row.aggregate_id}</span></div>,
    },
    {
      title: t('audit.details'),
      dataIndex: 'detail_count',
      width: 110,
      render: (value: number) => t('audit.detailCount', { count: value }),
    },
    {
      title: t('audit.requestId'),
      dataIndex: 'request_id',
      width: 290,
      render: (value: string | null) => <span className="monospace-value">{value || t('common.none')}</span>,
    },
  ];

  const operatorLabel = operatorId
    ? operatorOptions.find((option: { value: string; label: string }) => option.value === operatorId)?.label
    : undefined;
  const renderDropdownFilter = (
    key: string,
    icon: ReactNode,
    label: string,
    options: { label: string; value: string }[],
    value: string | undefined,
    onChange: (next: string | undefined) => void,
    allLabel: string,
  ) => (
    <Dropdown
      trigger={['click']}
      placement="bottomRight"
      menu={{
        items: [{ key: '__all__', label: allLabel }, ...options.map((option) => ({ key: option.value, label: option.label }))],
        selectedKeys: [value || '__all__'],
        onClick: ({ key: selectedKey }) => onChange(selectedKey === '__all__' ? undefined : selectedKey),
      }}
      overlayClassName="audit-filter-menu"
      open={activeFilter === key}
      onOpenChange={(open) => setActiveFilter(open ? key : undefined)}
    >
      <button type="button" className="audit-filter-trigger" aria-label={label}>
        {icon}
        <span>{label}</span>
      </button>
    </Dropdown>
  );

  return (
    <div className="page-content audit-page">
      <section className="audit-table-shell">
        <div className="audit-table-header">
          <Typography.Title level={4}>{t('audit.title')}</Typography.Title>
          <div className="audit-filters">
            {renderDropdownFilter(
              'table',
              <ListFilter size={15} />,
              tableName || t('audit.table'),
              tableOptions,
              tableName,
              setTableName,
              t('audit.allTables'),
            )}
            {renderDropdownFilter(
              'operator',
              <UserRound size={15} />,
              operatorLabel || t('audit.operator'),
              operatorOptions,
              operatorId,
              setOperatorId,
              t('audit.allOperators'),
            )}
            {renderDropdownFilter(
              'action',
              <ListChecks size={15} />,
              action || t('audit.action'),
              actionOptions,
              action,
              setAction,
              t('audit.allActions'),
            )}
            {renderDropdownFilter(
              'order',
              <ArrowDownUp size={15} />,
              order === 'desc' ? t('audit.newest') : t('audit.oldest'),
              [{ label: t('audit.newest'), value: 'desc' }, { label: t('audit.oldest'), value: 'asc' }],
              order,
              (next) => { if (next === 'asc' || next === 'desc') setOrder(next); },
              t('audit.newest'),
            )}
            <Popover
              open={datePickerOpen}
              onOpenChange={setDatePickerOpen}
              trigger="click"
              placement="bottomRight"
              content={(
                <DatePicker.RangePicker
                  allowClear
                  format="YYYYMMDD"
                  separator="-"
                  placeholder={[t('audit.dateStart'), t('audit.dateEnd')]}
                  onChange={(dates) => {
                    const start = dates?.[0];
                    const end = dates?.[1];
                    if (start && end) {
                      setDateRangeText(`${start.format('YYYYMMDD')}-${end.format('YYYYMMDD')}`);
                      setCreatedFrom(start.startOf('day').toISOString());
                      setCreatedTo(end.endOf('day').toISOString());
                      setDatePickerOpen(false);
                    } else {
                      setDateRangeText('');
                      setCreatedFrom(undefined);
                      setCreatedTo(undefined);
                    }
                  }}
                />
              )}
            >
              <button type="button" className="audit-filter-trigger audit-date-trigger" aria-label={t('audit.dateRange')}>
                <CalendarRange size={15} />
                <span>{dateRangeText || t('audit.dateRange')}</span>
              </button>
            </Popover>
            <Button type="text" icon={<Download size={15} />} onClick={() => void exportLogs()}>{t('audit.export')}</Button>
          </div>
        </div>
        <div className="audit-table-scroll">
          <Table<AuditOperation>
            rowKey="id"
            columns={columns}
            dataSource={rows}
            locale={{ emptyText: <EmptyText /> }}
            scroll={{ x: 1240 }}
            expandable={{
              expandedRowRender: (record) => <AuditOperationDetails eventId={record.id} />,
            }}
            pagination={false}
          />
        </div>
        <div ref={sentinelRef} className="audit-load-sentinel" aria-hidden="true" />
      </section>
    </div>
  );
}
