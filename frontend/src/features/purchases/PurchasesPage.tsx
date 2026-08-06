import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { App, Button, Descriptions, Input, List, Table, Tooltip, Typography } from 'antd';
import { Copy, FileArchive, Search } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney, shortId } from '../../shared/format';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { StatusTag } from '../../shared/components/PageIntro';
import { copyText } from '../../shared/clipboard';
import { EmptyText as Empty } from '../../shared/components/EmptyText';

export function PurchasesPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const { purchaseId } = useParams();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('date_desc');
  const [group, setGroup] = useState('supplier');
  const list = useQuery({
    queryKey: ['purchases'],
    queryFn: async () => (await api.get('/purchase-receipts', { params: { page_size: 100 } })).data,
  });
  const items = useMemo(() => {
    const source = [...(list.data?.items || [])].filter((item: any) =>
      `${item.receipt_no} ${item.supplier_name} ${item.operator_name || ''}`
        .toLowerCase()
        .includes(search.toLowerCase()),
    );
    return source.sort((a: any, b: any) =>
      sort === 'date_asc'
        ? String(a.received_at || '').localeCompare(String(b.received_at || ''))
        : sort === 'supplier'
          ? String(a.supplier_name).localeCompare(String(b.supplier_name), 'zh-CN')
          : String(b.received_at || '').localeCompare(String(a.received_at || '')),
    );
  }, [list.data, search, sort]);
  const groups = useMemo(() => {
    if (group === 'none') return [{ key: 'all', label: '', items }];
    const map = new Map<string, any[]>();
    items.forEach((item: any) => map.set(item.supplier_name, [...(map.get(item.supplier_name) || []), item]));
    return Array.from(map.entries()).map(([key, grouped]) => ({ key, label: key, items: grouped }));
  }, [group, items]);
  const selected = list.data?.items?.find((item: any) => item.receipt_id === purchaseId);

  async function copy(value: string) {
    try {
      await copyText(value);
      message.success(t('common.copied'));
    } catch {
      message.error(t('common.copyFailed'));
    }
  }

  function copyableId(value: string) {
    return (
      <div className="copyable-id">
        <span>{value}</span>
        <Tooltip title={t('common.copy')}>
          <Button
            type="text"
            size="small"
            icon={<Copy size={15} />}
            aria-label={t('common.copy')}
            onClick={() => void copy(value)}
          />
        </Tooltip>
      </div>
    );
  }

  const columns = [
    {
      title: t('purchases.drug'),
      dataIndex: 'drug_id',
      width: 390,
      render: (value: string, row: any) => (
        <div className="purchase-reference">
          <strong>{row.drug_name || t('common.unknown')}</strong>
          {copyableId(value)}
        </div>
      ),
    },
    {
      title: t('purchases.batch'),
      dataIndex: 'batch_id',
      width: 390,
      render: (value: string, row: any) => (
        <div className="purchase-reference">
          <strong>{row.batch_number || t('common.unknown')}</strong>
          {copyableId(value)}
        </div>
      ),
    },
    { title: t('purchases.quantity'), dataIndex: 'quantity_min_unit', width: 110 },
    {
      title: t('purchases.unitPrice'),
      dataIndex: 'unit_price',
      width: 130,
      render: (value: number) => formatMoney(value),
    },
  ];

  return (
    <div className={`split-workspace ${purchaseId ? '' : 'selection-empty'}`}>
      <aside className="split-list">
        <div className="split-list-header">
          <div>
            <Typography.Title level={4}>{t('purchases.title')}</Typography.Title>
            <Typography.Text type="secondary">{t('purchases.description')}</Typography.Text>
          </div>
        </div>
        <div className="list-search-row">
          <Input
            allowClear
            prefix={<Search size={16} />}
            placeholder={t('purchases.search')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <ListToolbar
            sortValue={sort}
            sortOptions={[
              { value: 'date_desc', label: t('purchases.sortNewest') },
              { value: 'date_asc', label: t('purchases.sortOldest') },
              { value: 'supplier', label: t('purchases.sortSupplier') },
            ]}
            onSortChange={setSort}
            groupValue={group}
            groupOptions={[
              { value: 'supplier', label: t('purchases.groupSupplier') },
              { value: 'none', label: t('purchases.groupNone') },
            ]}
            onGroupChange={setGroup}
          />
        </div>
        <div className="split-list-scroll">
          {groups.map((section) => (
            <section className="list-group" key={section.key}>
              {section.label ? (
                <Typography.Text className="list-group-title" type="secondary">
                  {section.label} · {section.items.length}
                </Typography.Text>
              ) : null}
              <List
                dataSource={section.items}
                renderItem={(item: any) => (
                  <List.Item
                    className={purchaseId === item.receipt_id ? 'selected' : ''}
                    onClick={() => navigate(`/purchases/${item.receipt_id}`)}
                  >
                    <List.Item.Meta
                      avatar={<span className="list-avatar"><FileArchive size={17} /></span>}
                      title={item.receipt_no}
                      description={`${item.supplier_name} · ${item.operator_name || shortId(item.operator_id)} · ${formatDate(item.received_at)}`}
                    />
                  </List.Item>
                )}
              />
            </section>
          ))}
        </div>
      </aside>
      {purchaseId ? (
        <section className="split-detail">
          {!selected ? (
            <Empty description={t('common.noData')} />
          ) : (
            <>
              <div className="detail-header">
                <div>
                  <Typography.Title level={2}>{selected.receipt_no}</Typography.Title>
                  <Typography.Text type="secondary">{selected.supplier_name}</Typography.Text>
                </div>
                <StatusTag value={selected.status} />
              </div>
              <Descriptions className="detail-summary" column={{ xs: 1, md: 2 }}>
                <Descriptions.Item label={t('purchases.receivedAt')}>{formatDate(selected.received_at)}</Descriptions.Item>
                <Descriptions.Item label={t('common.operator')}>{selected.operator_name || shortId(selected.operator_id)}</Descriptions.Item>
                <Descriptions.Item label={t('purchases.attachment')}>{t('purchases.attachmentReserved')}</Descriptions.Item>
              </Descriptions>
              <div className="detail-section">
                <Typography.Title level={4}>{t('purchases.details')}</Typography.Title>
                <Table
                  rowKey="id"
                  columns={columns}
                  dataSource={selected.items || []}
                  pagination={false}
                  scroll={{ x: 1020 }}
                />
              </div>
            </>
          )}
        </section>
      ) : null}
    </div>
  );
}
