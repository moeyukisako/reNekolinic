import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { PackageCheck, PackagePlus, Pencil, Plus, SlidersHorizontal } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney } from '../../shared/format';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { StatusTag } from '../../shared/components/PageIntro';
import { useNotifications } from '../../stores';
import { CreateDrugModal } from './CreateDrugModal';
import { EmptyText as Empty } from '../../shared/components/EmptyText';

type ReceiveValues = {
  receipt_no?: string;
  supplier_name: string;
  drug_id: string;
  batch_number: string;
  expire_date: string;
  quantity_min_unit: number;
  unit_price: number;
};
type PriceValues = { retail_price: number };
type AdjustmentValues = { batch_id: string; quantity_delta_min_unit: number; reason: string };

function daysUntilExpiry(value?: string | null): number | null {
  if (!value) return null;
  const [year, month, day] = String(value).slice(0, 10).split('-').map(Number);
  if (![year, month, day].every(Number.isFinite)) return null;
  const today = new Date();
  const todayUtc = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((Date.UTC(year, month - 1, day) - todayUtc) / 86400000);
}

export function PharmacyPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState(searchParams.get('tab') === 'inventory' ? 'inventory' : 'dispense');
  const [receiveOpen, setReceiveOpen] = useState(false);
  const [drugOpen, setDrugOpen] = useState(false);
  const [priceOpen, setPriceOpen] = useState(false);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [selectedDrug, setSelectedDrug] = useState<any>();
  const [inventorySearch, setInventorySearch] = useState('');
  const [inventorySort, setInventorySort] = useState('quantity_asc');
  const [inventoryFilter, setInventoryFilter] = useState(searchParams.get('filter') === 'low-stock' ? 'low' : 'none');
  const [receiveForm] = Form.useForm<ReceiveValues>();
  const [priceForm] = Form.useForm<PriceValues>();
  const [adjustForm] = Form.useForm<AdjustmentValues>();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const queue = useQuery({
    queryKey: ['pharmacy-queue'],
    queryFn: async () => (await api.get('/prescriptions', { params: { status: 'PAID', page_size: 100 } })).data,
  });
  const drugs = useQuery({
    queryKey: ['drugs'],
    queryFn: async () => (await api.get('/inventory/drugs', { params: { page_size: 100 } })).data,
  });
  const overview = useQuery({
    queryKey: ['inventory-overview'],
    queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data,
  });

  useEffect(() => {
    const tab = searchParams.get('tab');
    if (tab === 'inventory' || tab === 'dispense') setActiveTab(tab);
    const filter = searchParams.get('filter');
    if (filter === 'low-stock') setInventoryFilter('low');
    if (filter === 'expiring') setInventoryFilter('expiring');
  }, [searchParams]);

  const dispense = useMutation({
    mutationFn: async (id: string) => (await api.post(`/prescriptions/${id}/dispense`, {}, { headers: { 'Idempotency-Key': crypto.randomUUID() } })).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.dispenseDone'), message: t('pharmacy.dispenseDoneDetail'), level: 'success' });
      void client.invalidateQueries({ queryKey: ['pharmacy-queue'] });
      void client.invalidateQueries({ queryKey: ['inventory-overview'] });
    },
    onError: () => notify({ title: t('pharmacy.dispenseFailed'), message: t('pharmacy.dispenseFailedDetail'), level: 'error' }),
  });
  const receive = useMutation({
    mutationFn: async (values: ReceiveValues) => (await api.post('/purchase-receipts', {
      receipt_no: values.receipt_no || `PO-${new Date().toISOString().replace(/[-:TZ.]/g, '').slice(0, 14)}`,
      supplier_name: values.supplier_name,
      items: [{ drug_id: values.drug_id, new_batch: { batch_number: values.batch_number, expire_date: values.expire_date }, quantity_min_unit: values.quantity_min_unit, unit_price: values.unit_price }],
    })).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.received'), message: t('pharmacy.receivedDetail'), level: 'success' });
      receiveForm.resetFields();
      setReceiveOpen(false);
      void client.invalidateQueries({ queryKey: ['inventory-overview'] });
      void client.invalidateQueries({ queryKey: ['purchases'] });
    },
    onError: () => notify({ title: t('pharmacy.receiveFailed'), message: t('pharmacy.receiveFailedDetail'), level: 'error' }),
  });
  const updatePrice = useMutation({
    mutationFn: async (values: PriceValues) => (await api.patch(`/inventory/drugs/${selectedDrug.id}/retail-price`, values)).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.priceUpdated'), message: t('pharmacy.priceUpdatedDetail'), level: 'success' });
      setPriceOpen(false);
      void client.invalidateQueries({ queryKey: ['drugs'] });
      void client.invalidateQueries({ queryKey: ['inventory-overview'] });
    },
    onError: () => notify({ title: t('pharmacy.priceFailed'), message: t('pharmacy.priceFailedDetail'), level: 'error' }),
  });
  const adjustInventory = useMutation({
    mutationFn: async (values: AdjustmentValues) => (await api.post('/inventory/adjustments', { reason: values.reason, items: [{ batch_id: values.batch_id, quantity_delta_min_unit: values.quantity_delta_min_unit }] })).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.adjusted'), message: t('pharmacy.adjustedDetail'), level: 'success' });
      setAdjustOpen(false);
      adjustForm.resetFields();
      void client.invalidateQueries({ queryKey: ['inventory-overview'] });
    },
    onError: () => notify({ title: t('pharmacy.adjustFailed'), message: t('pharmacy.adjustFailedDetail'), level: 'error' }),
  });

  const rows = queue.data?.items || [];
  const overviewRows = overview.data?.items || [];
  const catalog = useMemo(() => {
    const map = new Map<string, any>();
    for (const drug of drugs.data?.items || []) map.set(drug.id, { id: drug.id, name: drug.product_name || drug.generic_name, genericName: drug.generic_name, quantity: 0, reserved: 0, batches: 0, retailPrice: drug.retail_price, earliestExpiry: null, daysUntilExpiry: null });
    for (const row of overviewRows) {
      const entry = map.get(row.drug_id) || { id: row.drug_id, name: row.product_name || row.generic_name, genericName: row.generic_name, quantity: 0, reserved: 0, batches: 0, retailPrice: row.retail_price, earliestExpiry: null, daysUntilExpiry: null };
      entry.quantity += Number(row.sellable_quantity_min ?? row.available_quantity_min ?? 0);
      entry.reserved += Number(row.reserved_quantity_min || 0);
      entry.batches += 1;
      entry.retailPrice = row.retail_price;
      entry.earliestExpiry = !entry.earliestExpiry || String(row.expire_date) < String(entry.earliestExpiry) ? row.expire_date : entry.earliestExpiry;
      entry.daysUntilExpiry = daysUntilExpiry(entry.earliestExpiry);
      map.set(row.drug_id, entry);
    }
    return Array.from(map.values());
  }, [drugs.data, overviewRows]);
  const inventoryCatalog = useMemo(() => {
    const searched = catalog.filter((item) => `${item.name} ${item.genericName}`.toLowerCase().includes(inventorySearch.toLowerCase()));
    const filtered = searched.filter((item) => inventoryFilter === 'none' || (inventoryFilter === 'low' && item.quantity <= 10) || (inventoryFilter === 'expiring' && item.daysUntilExpiry !== null && item.daysUntilExpiry <= 90));
    return filtered.sort((a, b) => inventorySort === 'name_asc' ? a.name.localeCompare(b.name, 'zh-CN') : inventorySort === 'quantity_desc' ? b.quantity - a.quantity : a.quantity - b.quantity);
  }, [catalog, inventoryFilter, inventorySearch, inventorySort]);
  const inventorySummary = useMemo(() => ({ drugCount: catalog.length, totalQuantity: catalog.reduce((sum, item) => sum + item.quantity, 0), lowCount: catalog.filter((item) => item.quantity <= 10).length, expiringCount: catalog.filter((item) => item.daysUntilExpiry !== null && item.daysUntilExpiry <= 90).length }), [catalog]);
  const selectedBatches = overviewRows.filter((item: any) => item.drug_id === selectedDrug?.id);
  const selectedBatchId = Form.useWatch('batch_id', adjustForm);
  const selectedBatch = selectedBatches.find((item: any) => item.batch_id === selectedBatchId);
  const receiveDrugOptions = (drugs.data?.items || []).map((item: any) => ({ value: item.id, label: `${item.product_name || item.generic_name} · ${item.specification}`, searchText: `${item.generic_name} ${item.product_name || ''} ${item.specification || ''}` }));
  const openPriceEditor = (row: any) => { setSelectedDrug(row); priceForm.setFieldsValue({ retail_price: row.retailPrice ?? 0 }); setPriceOpen(true); };
  const dispenseColumns = [{ title: t('pharmacy.prescriptionNo'), dataIndex: 'prescription_no' }, { title: t('common.patient'), dataIndex: 'patient_name', render: (value: string, row: any) => value || row.patient_id }, { title: t('pharmacy.drugsAndQuantity'), render: (_: unknown, row: any) => <span>{(row.items || []).map((item: any) => `${item.snapshot_name} × ${item.quantity_min_unit}`).join('、') || t('pharmacy.viewDetails')}</span> }, { title: t('common.amount'), dataIndex: 'total_amount', render: (value: number) => formatMoney(value) }, { title: t('common.createdAt'), dataIndex: 'created_at', render: (value: string) => formatDate(value) }, { title: t('common.status'), dataIndex: 'status', render: (value: string) => <StatusTag value={value} /> }, { title: t('common.actions'), render: (_: unknown, row: any) => <Button type="primary" size="small" disabled={dispense.isPending} onClick={() => Modal.confirm({ title: t('pharmacy.confirmDispenseTitle'), content: t('pharmacy.confirmDispenseDetail'), okText: t('pharmacy.confirmDispense'), cancelText: t('common.cancel'), onOk: () => dispense.mutate(row.id) })}>{t('pharmacy.dispense')}</Button> }];
  const dispenseExpanded = (row: any) => <div className="dispense-expanded"><Typography.Text type="secondary">{t('pharmacy.prescriptionItems')}</Typography.Text><List size="small" dataSource={row.items || []} locale={{ emptyText: t('pharmacy.noDrugItems') }} renderItem={(item: any) => <List.Item><List.Item.Meta title={`${item.snapshot_name} · ${item.snapshot_specification}`} description={item.usage || t('prescriptions.noUsage')} /><strong>{t('prescriptions.minUnitCount', { count: item.quantity_min_unit })}</strong></List.Item>} /></div>;
  const inventoryColumns = [{ title: t('pharmacy.drug'), dataIndex: 'name', render: (value: string, row: any) => <div><strong>{value}</strong><div className="table-secondary">{row.genericName}</div></div> }, { title: t('pharmacy.stockQuantity'), dataIndex: 'quantity', render: (value: number) => <strong>{value}</strong> }, { title: t('pharmacy.batchCount'), dataIndex: 'batches' }, { title: t('pharmacy.retailPrice'), dataIndex: 'retailPrice', render: (value: number | null, row: any) => <button type="button" className="inline-price-edit" aria-label={t('pharmacy.editRetailPrice', { name: row.name })} onClick={() => openPriceEditor(row)}><span>{value == null ? t('pharmacy.unsetPrice') : formatMoney(value)}</span><Pencil size={13} /></button> }, { title: t('pharmacy.nearestExpiry'), dataIndex: 'earliestExpiry', render: (value: string | null, row: any) => { const days = row.daysUntilExpiry as number | null; return value ? <div><div>{formatDate(value)}</div><div className={`table-secondary ${days !== null && days < 0 ? 'expiry-overdue' : ''}`}>{days === null ? null : days < 0 ? t('pharmacy.expiredBy', { count: Math.abs(days) }) : days === 0 ? t('pharmacy.expiresToday') : t('pharmacy.expiresIn', { count: days })}</div></div> : t('common.none'); } }, { title: t('common.status'), render: (_: unknown, row: any) => row.daysUntilExpiry !== null && row.daysUntilExpiry < 0 ? <Tag color="red">{t('pharmacy.expired')}</Tag> : <Tag color={row.quantity <= 10 ? 'orange' : 'green'}>{row.quantity <= 10 ? t('pharmacy.lowStock') : t('pharmacy.normal')}</Tag> }, { title: t('common.actions'), render: (_: unknown, row: any) => <Button type="text" icon={<SlidersHorizontal size={15} />} aria-label={t('pharmacy.adjustDrugStock', { name: row.name })} onClick={() => { setSelectedDrug(row); adjustForm.resetFields(); setAdjustOpen(true); }}>{t('pharmacy.adjustStock')}</Button> }];
  const inventoryContent = <div className="pharmacy-inventory"><div className="pharmacy-stats"><Card><Statistic title={t('pharmacy.drugTypes')} value={inventorySummary.drugCount} suffix={t('pharmacy.kinds')} /></Card><Card><Statistic title={t('pharmacy.stockTotal')} value={inventorySummary.totalQuantity} suffix={t('pharmacy.units')} /></Card><Card><Statistic title={t('pharmacy.lowStock')} value={inventorySummary.lowCount} suffix={t('pharmacy.kinds')} /></Card><Card><Statistic title={t('pharmacy.expiring90')} value={inventorySummary.expiringCount} suffix={t('pharmacy.kinds')} /></Card></div><div className="list-search-row pharmacy-list-toolbar"><Input allowClear placeholder={t('pharmacy.search')} value={inventorySearch} onChange={(event) => setInventorySearch(event.target.value)} /><Space className="inventory-primary-actions"><Button icon={<Plus size={16} />} onClick={() => setDrugOpen(true)}>{t('pharmacy.createDrug')}</Button><Button type="primary" icon={<PackagePlus size={16} />} onClick={() => setReceiveOpen(true)}>{t('pharmacy.receiveDrug')}</Button></Space><ListToolbar sortValue={inventorySort} sortOptions={[{ value: 'quantity_asc', label: t('pharmacy.sortStockAsc') }, { value: 'quantity_desc', label: t('pharmacy.sortStockDesc') }, { value: 'name_asc', label: t('pharmacy.sortName') }]} onSortChange={setInventorySort} groupValue={inventoryFilter} groupOptions={[{ value: 'none', label: t('pharmacy.allDrugs') }, { value: 'low', label: t('pharmacy.lowStock') }, { value: 'expiring', label: t('pharmacy.expiring') }]} onGroupChange={setInventoryFilter} /></div><Table rowKey="id" rowClassName={(row: any) => row.daysUntilExpiry !== null && row.daysUntilExpiry < 0 ? 'inventory-row-expired' : ''} columns={inventoryColumns} dataSource={inventoryCatalog} pagination={{ pageSize: 20 }} locale={{ emptyText: <Empty description={t('pharmacy.emptyInventory')} /> }} /></div>;
  return <div className="pharmacy-workspace"><Tabs activeKey={activeTab} onChange={(key) => { setActiveTab(key); setSearchParams((current) => { current.set('tab', key); return current; }); }} items={[{ key: 'dispense', label: <span><PackageCheck size={15} /> {t('pharmacy.dispenseTab')} <Tag>{rows.length}</Tag></span>, children: <Table rowKey="id" columns={dispenseColumns} dataSource={rows} expandable={{ expandedRowRender: dispenseExpanded, rowExpandable: (row: any) => Boolean(row.items?.length) }} pagination={{ pageSize: 20 }} /> }, { key: 'inventory', label: <span><SlidersHorizontal size={15} /> {t('pharmacy.inventoryTab')}</span>, children: inventoryContent }]} /><Modal title={t('pharmacy.receiveTitle')} open={receiveOpen} width={720} onCancel={() => setReceiveOpen(false)} onOk={() => receiveForm.submit()} okButtonProps={{ disabled: receive.isPending }}><Form form={receiveForm} layout="vertical" onFinish={(values) => receive.mutate(values)}><Space wrap align="start" style={{ width: '100%' }}><Form.Item name="receipt_no" label={t('pharmacy.receiptNoOptional')} style={{ flex: 1 }}><Input placeholder={t('pharmacy.receiptNoPlaceholder')} /></Form.Item><Form.Item name="supplier_name" label={t('pharmacy.supplier')} rules={[{ required: true }]} style={{ flex: 1 }}><Input /></Form.Item></Space><Form.Item name="drug_id" label={t('pharmacy.drugType')} rules={[{ required: true }]}><Select showSearch optionFilterProp="searchText" options={receiveDrugOptions} /></Form.Item><Space wrap align="start" style={{ width: '100%' }}><Form.Item name="batch_number" label={t('pharmacy.newBatchNumber')} rules={[{ required: true }]} style={{ flex: 1 }}><Input placeholder={t('pharmacy.batchNumberPlaceholder')} /></Form.Item><Form.Item name="expire_date" label={t('pharmacy.expiry')} rules={[{ required: true }]} style={{ flex: 1 }}><Input type="date" /></Form.Item></Space><Space wrap align="start" style={{ width: '100%' }}><Form.Item name="quantity_min_unit" label={t('pharmacy.receiveQuantity')} rules={[{ required: true }]}><InputNumber min={1} /></Form.Item><Form.Item name="unit_price" label={t('pharmacy.purchasePrice')} rules={[{ required: true }]}><InputNumber min={0} precision={4} /></Form.Item></Space></Form></Modal><Modal title={t('pharmacy.editPriceTitle', { name: selectedDrug?.name || '' })} open={priceOpen} onCancel={() => setPriceOpen(false)} onOk={() => priceForm.submit()} okButtonProps={{ disabled: updatePrice.isPending }}><Form form={priceForm} layout="vertical" onFinish={(values) => updatePrice.mutate(values)}><Form.Item name="retail_price" label={t('pharmacy.retailPrice')} rules={[{ required: true }]}><InputNumber min={0} precision={4} style={{ width: '100%' }} /></Form.Item></Form></Modal><Modal title={t('pharmacy.adjustTitle', { name: selectedDrug?.name || '' })} open={adjustOpen} onCancel={() => setAdjustOpen(false)} onOk={() => adjustForm.submit()} okButtonProps={{ disabled: adjustInventory.isPending }}><Form form={adjustForm} layout="vertical" onFinish={(values) => adjustInventory.mutate(values)}><Form.Item name="batch_id" label={t('pharmacy.batch')} rules={[{ required: true }]}><Select options={selectedBatches.map((item: any) => { const days = daysUntilExpiry(item.expire_date); return { value: item.batch_id, label: <span className={days !== null && days < 0 ? 'expired-batch-option' : ''}>{t('pharmacy.currentStock', { batch: item.batch_number, count: item.available_quantity_min })}</span> }; })} /></Form.Item>{selectedBatch ? <div className="adjust-batch-summary"><strong>{selectedBatch.batch_number}</strong><span>{t('pharmacy.batchAvailable', { count: selectedBatch.available_quantity_min })}</span><span>{t('pharmacy.batchReserved', { count: selectedBatch.reserved_quantity_min })}</span><span>{t('pharmacy.batchSellable', { count: selectedBatch.sellable_quantity_min })}</span><span>{t('pharmacy.batchExpiry', { date: formatDate(selectedBatch.expire_date), days: daysUntilExpiry(selectedBatch.expire_date) ?? 0 })}</span></div> : null}<Form.Item name="quantity_delta_min_unit" label={t('pharmacy.adjustmentQuantity')} help={t('pharmacy.adjustmentHelp')} rules={[{ required: true }]}><InputNumber style={{ width: '100%' }} /></Form.Item><Form.Item name="reason" label={t('pharmacy.adjustmentReason')} rules={[{ required: true }]}><Input.TextArea rows={3} /></Form.Item></Form></Modal><CreateDrugModal open={drugOpen} onClose={() => { setDrugOpen(false); void client.invalidateQueries({ queryKey: ['inventory-overview'] }); }} /></div>;
}
