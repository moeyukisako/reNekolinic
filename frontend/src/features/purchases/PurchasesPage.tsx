import { invalidateStock } from '../../api/invalidate';
import { allPages } from '../../api/pages';
import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { App, Button, Descriptions, Form, Input, InputNumber, List, Modal, Space, Table, Tooltip, Typography, Upload } from 'antd';
import type { UploadFile } from 'antd';
import { Copy, FileArchive, Search } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney, shortId } from '../../shared/format';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { StatusTag } from '../../shared/components/PageIntro';
import { copyText } from '../../shared/clipboard';
import { EmptyText as Empty } from '../../shared/components/EmptyText';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';

type PurchaseItem = { id: string; drug_id: string; drug_name?: string | null; batch_id: string; batch_number?: string | null; quantity_min_unit: number; unit_price: number };
type Attachment = { name: string; url: string; size?: number; content_type?: string | null };
type PurchaseReceipt = { receipt_id: string; receipt_no: string; supplier_name: string; operator_id: string; operator_name?: string | null; received_at: string; status: string; total_amount: number; attachments?: Attachment[]; items?: PurchaseItem[] };
type SupplierReturnValues = { reason: string; items: Array<{ receipt_item_id: string; quantity_to_return?: number }> };
type SupplierReturn = { id: string; return_no: string; amount: number; reason: string; status: string; created_at: string; items?: Array<{ receipt_item_id: string; batch_id: string; quantity_min_unit: number; unit_price: number }> };

export function PurchasesPage() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const { purchaseId } = useParams();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('date_desc');
  const [group, setGroup] = useState('supplier');
  const [attachmentFiles, setAttachmentFiles] = useState<UploadFile[]>([]);
  const [supplierReturnOpen, setSupplierReturnOpen] = useState(false);
  const [supplierReturnForm] = Form.useForm<SupplierReturnValues>();
  const client = useQueryClient();
  const list = useQuery<{ items: PurchaseReceipt[]; total: number }>({
    queryKey: ['purchases', search],
    queryFn: ({ signal }) => allPages<PurchaseReceipt>('/purchase-receipts', { search: search || undefined }, signal),
  });
  const items = useMemo(() => {
    const source = [...(list.data?.items || [])].filter((item) =>
      `${item.receipt_id} ${item.receipt_no} ${item.supplier_name} ${item.operator_name || ''} ${item.operator_id}`
        .toLowerCase()
        .includes(search.toLowerCase()),
    );
    return source.sort((a, b) =>
      sort === 'date_asc'
        ? String(a.received_at || '').localeCompare(String(b.received_at || ''))
        : sort === 'supplier'
          ? String(a.supplier_name).localeCompare(String(b.supplier_name), 'zh-CN')
          : String(b.received_at || '').localeCompare(String(a.received_at || '')),
    );
  }, [list.data, search, sort]);
  const groups = useMemo(() => {
    if (group === 'none') return [{ key: 'all', label: '', items }];
    const map = new Map<string, PurchaseReceipt[]>();
    items.forEach((item) => map.set(item.supplier_name, [...(map.get(item.supplier_name) || []), item]));
    return Array.from(map.entries()).map(([key, grouped]) => ({ key, label: key, items: grouped }));
  }, [group, items]);
  const selected = list.data?.items?.find((item) => item.receipt_id === purchaseId);
  const supplierReturns = useQuery<{ items: SupplierReturn[] }>({ queryKey: ['purchase-returns', purchaseId], queryFn: async () => ({ items: await api.get(`/purchase-receipts/${purchaseId}/returns`).then((response) => response.data) }), enabled: Boolean(purchaseId) });
  const returnedByReceiptItem = useMemo(() => {
    const totals = new Map<string, number>();
    for (const returnOrder of supplierReturns.data?.items || []) {
      if (returnOrder.status !== 'COMPLETED') continue;
      for (const item of returnOrder.items || []) {
        totals.set(item.receipt_item_id, (totals.get(item.receipt_item_id) || 0) + Number(item.quantity_min_unit));
      }
    }
    return totals;
  }, [supplierReturns.data]);
  const watchedReturnItems = Form.useWatch('items', supplierReturnForm) || [];
  const supplierReturnAmount = useMemo(() => watchedReturnItems.reduce((total, row, index) => total + Number(row?.quantity_to_return || 0) * Number(selected?.items?.[index]?.unit_price || 0), 0), [selected?.items, watchedReturnItems]);
  useEffect(() => {
    if (!supplierReturnOpen || !selected) return;
    supplierReturnForm.setFieldsValue({ reason: '', items: (selected.items || []).map((item) => ({ receipt_item_id: item.id, quantity_to_return: undefined })) });
  }, [selected, supplierReturnForm, supplierReturnOpen]);
  const supplierReturn = useMutation({
    mutationFn: async (values: SupplierReturnValues) => {
      const items = values.items.filter((item) => Number(item.quantity_to_return || 0) > 0).map((item) => ({ receipt_item_id: item.receipt_item_id, quantity_to_return: Number(item.quantity_to_return) }));
      if (!items.length) throw new Error(t('purchases.returnNoItems'));
      return (await api.post(`/purchase-receipts/${purchaseId}/returns`, { reason: values.reason, items })).data;
    },
    onSuccess: (data) => {
      message.success(t('purchases.returnedDetail', { returnNo: data.return_no }));
      setSupplierReturnOpen(false);
      supplierReturnForm.resetFields();
      void client.invalidateQueries({ queryKey: ['purchases'] });
      void client.invalidateQueries({ queryKey: ['purchase-returns', purchaseId] });
      void invalidateStock(client);
    },
    onError: (error: unknown) => {
      const response = (error as { response?: { data?: { error?: { message?: string }; detail?: string } } }).response?.data;
      message.error(response?.error?.message || response?.detail || (error instanceof Error ? error.message : t('purchases.returnFailed')));
    },
  });
  const uploadAttachment = useMutation({
    mutationFn: async (file: UploadFile) => {
      if (!file.originFileObj || !purchaseId) throw new Error('Attachment file is missing.');
      const body = new FormData();
      body.append('file', file.originFileObj);
      return (await api.post(`/purchase-receipts/${purchaseId}/attachments`, body)).data;
    },
    onSuccess: () => {
      setAttachmentFiles([]);
      void client.invalidateQueries({ queryKey: ['purchases'] });
    },
  });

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
      render: (value: string, row: PurchaseItem) => (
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
      render: (value: string, row: PurchaseItem) => (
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
                renderItem={(item: PurchaseReceipt) => (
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
                <Space><StatusTag value={selected.status} />{selected.status === 'RECEIVED' ? <Button danger onClick={() => setSupplierReturnOpen(true)}>{t('purchases.returnStock')}</Button> : null}</Space>
              </div>
              <Descriptions className="detail-summary" column={{ xs: 1, md: 2 }}>
                <Descriptions.Item label={t('purchases.receivedAt')}>{formatDate(selected.received_at)}</Descriptions.Item>
                <Descriptions.Item label={t('common.operator')}>{selected.operator_name || shortId(selected.operator_id)}</Descriptions.Item>
                <Descriptions.Item label={t('purchases.totalAmount')}>{formatMoney(selected.total_amount)}</Descriptions.Item>
                <Descriptions.Item label={t('purchases.attachment')}>
                  <Space direction="vertical" size={6}>
                    {(selected.attachments || []).map((attachment) => <a href={attachment.url} target="_blank" rel="noreferrer" key={attachment.url}>{attachment.name}</a>)}
                    <Upload
                      beforeUpload={() => false}
                      fileList={attachmentFiles}
                      onChange={({ fileList }) => setAttachmentFiles(fileList)}
                      onRemove={(file) => setAttachmentFiles((current) => current.filter((item) => item.uid !== file.uid))}
                      accept=".pdf,image/*"
                    >
                      <Button size="small" icon={<FileArchive size={14} />}>{t('purchases.uploadAttachment')}</Button>
                    </Upload>
                    {attachmentFiles.length ? <Button size="small" type="primary" disabled={uploadAttachment.isPending} onClick={() => attachmentFiles.forEach((file) => uploadAttachment.mutate(file))}>{t('common.save')}</Button> : null}
                  </Space>
                </Descriptions.Item>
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
              {supplierReturns.data?.items?.length ? <div className="detail-section"><Typography.Title level={4}>{t('purchases.returnDocuments')}</Typography.Title><List size="small" dataSource={supplierReturns.data.items} renderItem={(returnOrder) => <List.Item><List.Item.Meta title={returnOrder.return_no} description={`${returnOrder.reason} · ${formatDate(returnOrder.created_at)}`} /><Space><span>{formatMoney(returnOrder.amount)}</span><StatusTag value={returnOrder.status} /></Space></List.Item>} /></div> : null}
            </>
          )}
        </section>
      ) : null}
      <Modal title={t('purchases.returnTitle')} open={supplierReturnOpen} width={760} onCancel={() => setSupplierReturnOpen(false)} onOk={() => supplierReturnForm.submit()} okText={t('purchases.returnSubmit')} okButtonProps={{ disabled: supplierReturn.isPending }}>
        <Form form={supplierReturnForm} layout="vertical" onFinish={(values) => supplierReturn.mutate(values)}>
          <Typography.Paragraph type="warning">{t('purchases.returnWarning')}</Typography.Paragraph>
          {(selected?.items || []).map((item, index) => {
            const remainingReturnable = Math.max(Number(item.quantity_min_unit) - Number(returnedByReceiptItem.get(item.id) || 0), 0);
            return <div className="purchase-return-row" key={item.id}>
              <Form.Item name={['items', index, 'receipt_item_id']} hidden><Input /></Form.Item>
              <div><Typography.Text strong>{item.drug_name || t('common.unknown')}</Typography.Text><Typography.Text type="secondary"> · {item.batch_number || shortId(item.batch_id)} · {t('purchases.quantity')} {item.quantity_min_unit} · {t('purchases.remainingReturnable', { count: remainingReturnable })} · {formatMoney(item.unit_price)}</Typography.Text></div>
              <Form.Item name={['items', index, 'quantity_to_return']} label={t('purchases.returnQuantity')} help={t('purchases.returnQuantityHint', { count: remainingReturnable })} rules={[{ type: 'number', min: 0, max: remainingReturnable, message: t('purchases.returnQuantityExceeded', { count: remainingReturnable }) }]}>
                <InputNumber min={0} max={remainingReturnable} disabled={remainingReturnable === 0} style={{ width: 180 }} />
              </Form.Item>
            </div>;
          })}
          <Typography.Paragraph strong>{t('purchases.returnAmountPreview', { amount: formatMoney(supplierReturnAmount) })}</Typography.Paragraph>
          <Form.Item name="reason" label={t('purchases.returnReason')} rules={[{ required: true, min: 2 }]}><Input.TextArea rows={3} /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
