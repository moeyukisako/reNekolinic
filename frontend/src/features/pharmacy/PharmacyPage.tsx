import { invalidateOrders, invalidateStock } from '../../api/invalidate';
import { allPages } from '../../api/pages';
import { requestId } from '../../shared/requestId';
import { useStock } from './useStock';
import { useRef, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Card,
  Col,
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
  Upload,
  Row,
} from 'antd';
import type { UploadFile } from 'antd';
import {
  AlertTriangle,
  History,
  PackageCheck,
  PackagePlus,
  Pencil,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney } from '../../shared/format';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { StatusTag } from '../../shared/components/PageIntro';
import { EmptyText } from '../../shared/components/EmptyText';
import { useAuth, useNotifications } from '../../stores';
import { CreateDrugModal } from './CreateDrugModal';
import { attachItems, groupHeaderLabel } from '../prescriptions/groups';
import type { PrescriptionGroup } from '../prescriptions/groups';
import { QueryState } from '../../shared/components/QueryState';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';

type ReceiveValues = {
  receipt_no?: string;
  supplier_name: string;
  items: Array<{
    drug_id: string;
    batch_number: string;
    expire_date: string;
    quantity_min_unit: number;
    unit_price: number;
  }>;
};

type PriceValues = { retail_price: number };
type ClassificationValues = { dispensing_category: string; reimbursement_category: string; injection_role: string };
type AdjustmentValues = { batch_id: string; quantity_delta_min_unit: number; reason: string };
type ReversalValues = { reason: string };

type InventoryBatchRow = {
  drug_id: string;
  generic_name: string;
  product_name?: string | null;
  batch_id: string;
  batch_number: string;
  expire_date: string;
  available_quantity_min: number;
  reserved_quantity_min: number;
  sellable_quantity_min: number;
  retail_price: number;
};
type DrugRow = { id: string; generic_name: string; product_name?: string | null; pinyin_code?: string | null; specification: string; retail_price: number; dispensing_category: string; reimbursement_category: string; injection_role?: string | null };
type BatchAllocation = { batch_id: string; batch_number: string; expire_date: string; quantity_min_unit: number; allocation_type: string };
type DispenseItem = { id: string; group_id?: string | null; role?: 'SINGLE' | 'SOLVENT' | 'ADDITIVE' | null; snapshot_name: string; snapshot_specification: string; quantity_min_unit: number; usage?: string | null; batch_allocations?: BatchAllocation[] };
type DispenseRow = { id: string; prescription_no: string; patient_id?: string | null; patient_name?: string | null; order_type?: string; items?: DispenseItem[]; groups?: PrescriptionGroup[]; total_amount: number; created_at: string; status: string };
type CatalogRow = { id: string; name: string; genericName: string; pinyinCode?: string | null; dispensingCategory: string; reimbursementCategory: string; injectionRole?: string | null; quantity: number; reserved: number; batches: number; retailPrice: number; earliestExpiry: string | null; daysUntilExpiry: number | null; hasExpired: boolean; hasExpiring: boolean; expiredBatches: number };
type AdjustmentRow = { id: string; operator_id: string; operator_name?: string | null; reason: string; adjustment_type: string; status: string; created_at: string };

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
  const [activeTab, setActiveTab] = useState(searchParams.get('tab') || 'dispense');
  const [expandedDispenseRows, setExpandedDispenseRows] = useState<string[]>([]);
  const [receiveOpen, setReceiveOpen] = useState(false);
  const [drugOpen, setDrugOpen] = useState(false);
  const [priceOpen, setPriceOpen] = useState(false);
  const [classificationOpen, setClassificationOpen] = useState(false);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [reverseOpen, setReverseOpen] = useState(false);
  const [selectedDrug, setSelectedDrug] = useState<CatalogRow>();
  const [reverseTarget, setReverseTarget] = useState<AdjustmentRow>();
  const [receiveFiles, setReceiveFiles] = useState<UploadFile[]>([]);
  const [inventorySearch, setInventorySearch] = useState('');
  const [inventorySort, setInventorySort] = useState('quantity_asc');
  const [inventoryFilter, setInventoryFilter] = useState(
    searchParams.get('filter') === 'low-stock'
      ? 'low'
      : searchParams.get('filter') === 'expiring'
        ? 'expiring'
        : searchParams.get('filter') === 'alerts'
          ? 'alerts'
        : 'none',
  );
  const [receiveForm] = Form.useForm<ReceiveValues>();
  const [priceForm] = Form.useForm<PriceValues>();
  const [classificationForm] = Form.useForm<ClassificationValues>();
  const [adjustForm] = Form.useForm<AdjustmentValues>();
  const [reverseForm] = Form.useForm<ReversalValues>();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);

  const permissions = useAuth(state => state.user?.permissions) ?? [];
  const canReadRx = permissions.includes('prescription:read');
  const canReadRetail = permissions.includes('retail_order:read');
  const queue = useQuery<{ items: DispenseRow[] }>({
    queryKey: ['pharmacy-queue', canReadRx, canReadRetail], staleTime: 0,
    queryFn: async ({ signal }) => {
      const [prescriptions, retailOrders] = await Promise.all([
        canReadRx ? allPages<DispenseRow>('/prescriptions', { status: 'PAID' }, signal) : { items: [] },
        canReadRetail ? allPages<DispenseRow>('/retail-orders', { status: 'PAID' }, signal) : { items: [] },
      ]);
      return { items: [...prescriptions.items, ...retailOrders.items].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))) };
    },
  });
  const drugs = useQuery({
    queryKey: ['drugs'],
    queryFn: ({ signal }) => allPages<DrugRow>('/inventory/drugs', {}, signal),
  });
  const stock = useStock();
  const batches = useQuery({
    queryKey: ['inventory-overview', 'batches', selectedDrug?.id],
    enabled: adjustOpen && Boolean(selectedDrug), staleTime: 0,
    queryFn: ({ signal }) => allPages<InventoryBatchRow>('/inventory/overview', { drug_id: selectedDrug?.id }, signal),
  });
  const adjustments = useQuery({
    queryKey: ['inventory-adjustments'],
    queryFn: ({ signal }) => allPages<AdjustmentRow>('/inventory/adjustments', {}, signal), enabled: activeTab === 'adjustments',
  });

  useEffect(() => {
    const tab = searchParams.get('tab');
    if (tab === 'inventory' || tab === 'dispense' || tab === 'adjustments') setActiveTab(tab);
    const filter = searchParams.get('filter');
    if (filter === 'low-stock') setInventoryFilter('low');
    if (filter === 'expiring') setInventoryFilter('expiring');
    if (filter === 'alerts') setInventoryFilter('alerts');
  }, [searchParams]);

  const reallocate = useMutation({
    mutationFn: (id: string) => api.post('/prescriptions/' + id + '/reallocate'),
    onSuccess: async (_, id) => {
      await invalidateOrders(client);
      setExpandedDispenseRows([id]);
      notify({ title: t('stock.replaced'), message: t('stock.check'), level: 'success' });
    },
    onError: () => notify({ title: t('stock.failed'), message: t('stock.refund'), level: 'error' }),
  });
  const dispense = useMutation({
    mutationFn: async (id: string) => (
      await api.post(`/prescriptions/${id}/dispense`, {}, { headers: { 'Idempotency-Key': `dispense:${id}` } })
    ).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.dispenseDone'), message: t('pharmacy.dispenseDoneDetail'), level: 'success' });
      void invalidateOrders(client);
    },
    onError: () => notify({ title: t('pharmacy.dispenseFailed'), message: t('pharmacy.dispenseFailedDetail'), level: 'error' }),
  });

  const receiptAttempt = useRef<{ body: string; key: string }>();
  const receive = useMutation({
    mutationFn: async (values: ReceiveValues) => {
      const receipt = {
          receipt_no: values.receipt_no || undefined,
          supplier_name: values.supplier_name,
          items: values.items.map((item) => ({
            drug_id: item.drug_id,
            new_batch: { batch_number: item.batch_number, expire_date: item.expire_date },
            quantity_min_unit: item.quantity_min_unit,
            unit_price: item.unit_price,
          })),
      };
      const body = JSON.stringify(receipt);
      if (receiptAttempt.current?.body !== body) receiptAttempt.current = { body, key: requestId() };
      const response = await api.post('/purchase-receipts', receipt, {
        headers: { 'Idempotency-Key': receiptAttempt.current.key },
      });
      receiptAttempt.current = undefined;
      for (const file of receiveFiles) {
        if (!file.originFileObj) continue;
        const body = new FormData();
        body.append('file', file.originFileObj);
        try {
          await api.post(`/purchase-receipts/${response.data.receipt_id}/attachments`, body);
        } catch {
          notify({ title: t('stock.attachment'), message: file.name, level: 'error' });
        }
      }
      return response.data;
    },
    onSuccess: () => {
      notify({ title: t('pharmacy.received'), message: t('pharmacy.receivedDetail'), level: 'success' });
      receiveForm.resetFields();
      receiveForm.setFieldsValue({ items: [{}] as ReceiveValues['items'] });
      setReceiveFiles([]);
      setReceiveOpen(false);
      void invalidateStock(client);
      void client.invalidateQueries({ queryKey: ['purchases'] });
    },
    onError: () => notify({ title: t('pharmacy.receiveFailed'), message: t('pharmacy.receiveFailedDetail'), level: 'error' }),
  });

  const updatePrice = useMutation({
    mutationFn: async (values: PriceValues) => (
      selectedDrug ? (await api.patch(`/inventory/drugs/${selectedDrug.id}/retail-price`, values)).data : undefined
    ),
    onSuccess: () => {
      notify({ title: t('pharmacy.priceUpdated'), message: t('pharmacy.priceUpdatedDetail'), level: 'success' });
      setPriceOpen(false);
      void client.invalidateQueries({ queryKey: ['drugs'] });
      void invalidateStock(client);
    },
    onError: () => notify({ title: t('pharmacy.priceFailed'), message: t('pharmacy.priceFailedDetail'), level: 'error' }),
  });

  const updateClassification = useMutation({
    mutationFn: async (values: ClassificationValues) => selectedDrug ? (await api.patch(`/inventory/drugs/${selectedDrug.id}/classification`, values)).data : undefined,
    onSuccess: () => {
      setClassificationOpen(false);
      void client.invalidateQueries({ queryKey: ['drugs'] });
      notify({ title: t('pharmacy.classificationUpdated'), message: t('pharmacy.classificationUpdatedDetail'), level: 'success' });
    },
    onError: () => notify({ title: t('pharmacy.classificationFailed'), message: t('pharmacy.classificationFailedDetail'), level: 'error' }),
  });

  const adjustInventory = useMutation({
    mutationFn: async (values: AdjustmentValues) => (
      await api.post('/inventory/adjustments', {
        reason: values.reason,
        items: [{ batch_id: values.batch_id, quantity_delta_min_unit: values.quantity_delta_min_unit }],
      })
    ).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.adjusted'), message: t('pharmacy.adjustedDetail'), level: 'success' });
      setAdjustOpen(false);
      adjustForm.resetFields();
      void invalidateStock(client);
      void client.invalidateQueries({ queryKey: ['inventory-adjustments'] });
    },
    onError: () => notify({ title: t('pharmacy.adjustFailed'), message: t('pharmacy.adjustFailedDetail'), level: 'error' }),
  });

  const expireBatch = useMutation({
    mutationFn: async (batchId: string) => (await api.post(`/inventory/batches/${batchId}/expire`)).data,
    onSuccess: () => {
      notify({ title: t('pharmacy.expiredProcessed'), message: t('pharmacy.expiredProcessedDetail'), level: 'success' });
      void invalidateStock(client);
      void client.invalidateQueries({ queryKey: ['inventory-adjustments'] });
    },
    onError: () => notify({ title: t('pharmacy.expiredProcessFailed'), message: t('pharmacy.expiredProcessFailedDetail'), level: 'error' }),
  });

  const reverseAdjustment = useMutation({
    mutationFn: async (values: ReversalValues) => (
      reverseTarget ? (await api.post(`/inventory/adjustments/${reverseTarget.id}/reverse`, values)).data : undefined
    ),
    onSuccess: () => {
      notify({ title: t('pharmacy.adjustmentReversed'), message: t('pharmacy.adjustmentReversedDetail'), level: 'success' });
      setReverseOpen(false);
      setReverseTarget(undefined);
      reverseForm.resetFields();
      void invalidateStock(client);
      void client.invalidateQueries({ queryKey: ['inventory-adjustments'] });
    },
    onError: () => notify({ title: t('pharmacy.adjustmentReverseFailed'), message: t('pharmacy.adjustmentReverseFailedDetail'), level: 'error' }),
  });

  const targetPrescriptionId = searchParams.get('prescription_id');
  const rows = useMemo(() => {
    const items = queue.data?.items ?? [];
    const target = items.find(row => row.id === targetPrescriptionId);
    return target ? [target, ...items.filter(row => row !== target)] : items;
  }, [queue.data, targetPrescriptionId]);

  useEffect(() => {
    if (activeTab !== 'dispense' || !targetPrescriptionId || !rows.some((row: DispenseRow) => row.id === targetPrescriptionId)) return;
    setExpandedDispenseRows([targetPrescriptionId]);
    const timer = window.setTimeout(() => document.querySelector(`[data-row-key="${targetPrescriptionId}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0);
    return () => window.clearTimeout(timer);
  }, [activeTab, rows, targetPrescriptionId]);
  const catalog = useMemo<CatalogRow[]>(() => {
    if (!stock.data) return [];
    return (drugs.data?.items ?? []).map(drug => {
      const row = stock.data.get(drug.id);
      const earliestExpiry = row?.next_expiry ?? null;
      const days = daysUntilExpiry(earliestExpiry);
      return {
        id: drug.id, name: drug.product_name || drug.generic_name,
        genericName: drug.generic_name, pinyinCode: drug.pinyin_code,
        dispensingCategory: drug.dispensing_category, reimbursementCategory: drug.reimbursement_category,
        injectionRole: drug.injection_role || 'NONE', retailPrice: drug.retail_price,
        quantity: Number(row?.sellable_quantity_min ?? 0), reserved: Number(row?.reserved_quantity_min ?? 0),
        batches: row?.batch_count ?? 0, earliestExpiry, daysUntilExpiry: days,
        hasExpiring: days !== null && days >= 0 && days <= 90, hasExpired: Boolean(row?.expired_batches),
        expiredBatches: row?.expired_batches ?? 0,
      };
    });
  }, [drugs.data, stock.data]);

  const inventoryCatalog = useMemo(() => {
    const searched = catalog.filter((item) => `${item.name} ${item.genericName} ${item.pinyinCode || ''}`.toLowerCase().includes(inventorySearch.toLowerCase()));
    const filtered = searched.filter((item) => (
      inventoryFilter === 'none'
      || (inventoryFilter === 'low' && item.quantity > 0 && item.quantity <= 10)
      || (inventoryFilter === 'empty' && item.quantity === 0)
      || (inventoryFilter === 'expiring' && item.hasExpiring)
      || (inventoryFilter === 'expired' && item.hasExpired)
      || (inventoryFilter === 'alerts' && (item.quantity <= 10 || item.hasExpiring || item.hasExpired))
    ));
    return filtered.sort((a, b) => (
      inventorySort === 'name_asc'
        ? a.name.localeCompare(b.name, 'zh-CN')
        : inventorySort === 'quantity_desc'
          ? b.quantity - a.quantity
          : a.quantity - b.quantity
    ));
  }, [catalog, inventoryFilter, inventorySearch, inventorySort]);

  const inventorySummary = useMemo(() => ({
    drugCount: catalog.length,
    totalQuantity: catalog.reduce((sum, item) => sum + item.quantity, 0),
    lowCount: catalog.filter((item) => item.quantity > 0 && item.quantity <= 10).length,
    expiringCount: catalog.filter((item) => item.hasExpiring).length,
  }), [catalog]);

  const selectedBatches = batches.data?.items ?? [];
  const adjustableBatches = selectedBatches.filter((item) => (daysUntilExpiry(item.expire_date) ?? 0) >= 0);
  const selectedBatchId = Form.useWatch('batch_id', adjustForm);
  const selectedBatch = selectedBatches.find((item) => item.batch_id === selectedBatchId);
  const receiveDrugOptions = ((drugs.data?.items || []) as DrugRow[]).map((item) => ({
    value: item.id,
    label: `${item.product_name || item.generic_name} · ${item.specification}`,
    searchText: `${item.generic_name} ${item.product_name || ''} ${item.pinyin_code || ''} ${item.specification || ''}`,
  }));

  const showExpired = async (row: CatalogRow) => {
    try {
      const data = await allPages<InventoryBatchRow>('/inventory/overview', { drug_id: row.id });
      const batch = data.items.find(item => item.available_quantity_min > 0 && !item.reserved_quantity_min && (daysUntilExpiry(item.expire_date) ?? 0) < 0);
      if (!batch) {
        notify({ title: t('stock.held'), message: t('stock.check'), level: 'error' });
        return;
      }
      Modal.confirm({
        title: t('pharmacy.expiredProcessTitle'),
        content: t('pharmacy.expiredProcessWarning', { drug: row.name, batch: batch.batch_number, date: formatDate(batch.expire_date) }),
        okText: t('pharmacy.expiredProcessConfirm'), cancelText: t('common.cancel'),
        onOk: () => expireBatch.mutate(batch.batch_id),
      });
    } catch { notify({ title: t('stock.failed'), message: t('stock.check'), level: 'error' }); }
  };
  const dispenseColumns = [
    { title: t('pharmacy.prescriptionNo'), dataIndex: 'prescription_no' },
    { title: t('common.patient'), dataIndex: 'patient_name', render: (value: string, row: DispenseRow) => value || row.patient_id },
    {
      title: t('pharmacy.drugsAndQuantity'),
      render: (_: unknown, row: DispenseRow) => row.items?.length ? (
        <div className="dispense-inline-items">
          {attachItems(row.groups || [], row.items).map((section, index) => (
            <div className="dispense-inline-group" key={section.group?.id || `ungrouped-${index}`}>
              {section.group ? <span className="dispense-inline-group-title">{groupHeaderLabel(section.group)}</span> : null}
              {section.items.map((item) => (
                <div className={`dispense-inline-item ${item.role === 'ADDITIVE' ? 'is-additive' : ''}`} key={item.id}>
                  <strong>{item.snapshot_name} × {item.quantity_min_unit}</strong>
                  <span>{item.batch_allocations?.length
                    ? item.batch_allocations.map((batch) => `${batch.batch_number} · ${formatDate(batch.expire_date)} · ${batch.quantity_min_unit}`).join(' / ')
                    : t('pharmacy.noBatchAllocation')}</span>
                </div>
              ))}
            </div>
          ))}
        </div>
      ) : t('pharmacy.noDrugItems'),
    },
    { title: t('common.amount'), dataIndex: 'total_amount', render: (value: number) => formatMoney(value) },
    { title: t('common.createdAt'), dataIndex: 'created_at', render: (value: string) => formatDate(value) },
    { title: t('common.status'), dataIndex: 'status', render: (value: string) => <StatusTag value={value} /> },
    {
      title: t('common.actions'),
      render: (_: unknown, row: DispenseRow) => row.items?.some(item =>
        item.batch_allocations?.some(batch => (daysUntilExpiry(batch.expire_date) ?? 0) < 0)) ? (
        <Button danger disabled={reallocate.isPending} onClick={() => Modal.confirm({
          title: t('stock.held'), content: t('stock.check'), okText: t('stock.replace'),
          cancelText: t('common.cancel'), onOk: () => reallocate.mutate(row.id),
        })}>{t('stock.replace')}</Button>
      ) : (
        <Button
          type="primary"
          size="small"
          disabled={dispense.isPending}
          onClick={() => Modal.confirm({
            title: t('pharmacy.confirmDispenseTitle'),
            content: t('pharmacy.confirmDispenseDetail'),
            okText: t('pharmacy.confirmDispense'),
            cancelText: t('common.cancel'),
            onOk: () => dispense.mutate(row.id),
          })}
        >
          {t('pharmacy.dispense')}
        </Button>
      ),
    },
  ];

  const inventoryColumns = [
    { title: t('pharmacy.drug'), dataIndex: 'name', render: (value: string, row: CatalogRow) => <div><strong>{value}</strong><div className="table-secondary">{row.genericName}</div></div> },
    { title: t('pharmacy.dispensingCategory'), render: (_: unknown, row: CatalogRow) => <Button type="text" onClick={() => { setSelectedDrug(row); classificationForm.setFieldsValue({ dispensing_category: row.dispensingCategory, reimbursement_category: row.reimbursementCategory, injection_role: row.injectionRole || 'NONE' }); setClassificationOpen(true); }}><Space size={4}><Tag>{row.dispensingCategory}</Tag><Tag>{t(`pharmacy.${row.reimbursementCategory === 'CLASS_A' ? 'classA' : row.reimbursementCategory === 'CLASS_B' ? 'classB' : 'classC'}`)}</Tag>{row.injectionRole && row.injectionRole !== 'NONE' ? <Tag color={row.injectionRole === 'SOLVENT' ? 'geekblue' : 'cyan'}>{t(row.injectionRole === 'SOLVENT' ? 'pharmacy.injectionRoleSolvent' : 'pharmacy.injectionRoleAdditive')}</Tag> : null}<Pencil size={13} /></Space></Button> },
    { title: t('pharmacy.stockQuantity'), dataIndex: 'quantity', render: (value: number) => <strong>{value}</strong> },
    { title: t('pharmacy.batchCount'), dataIndex: 'batches' },
    {
      title: t('pharmacy.retailPrice'),
      dataIndex: 'retailPrice',
      render: (value: number | null, row: CatalogRow) => (
        <button
          type="button"
          className="inline-price-edit"
          aria-label={t('pharmacy.editRetailPrice', { name: row.name })}
          onClick={() => {
            setSelectedDrug(row);
            priceForm.setFieldsValue({ retail_price: row.retailPrice ?? 0 });
            setPriceOpen(true);
          }}
        >
          <span>{value == null ? t('pharmacy.unsetPrice') : formatMoney(value)}</span>
          <Pencil size={13} />
        </button>
      ),
    },
    {
      title: t('pharmacy.nearestExpiry'),
      dataIndex: 'earliestExpiry',
      render: (value: string | null, row: CatalogRow) => value ? (
        <div>
          <div>{formatDate(value)}</div>
          <div className={`table-secondary ${(row.daysUntilExpiry ?? 0) < 0 ? 'expiry-overdue' : ''}`}>
            {(row.daysUntilExpiry ?? 0) < 0
              ? t('pharmacy.expiredBy', { count: Math.abs(row.daysUntilExpiry ?? 0) })
              : row.daysUntilExpiry === 0
                ? t('pharmacy.expiresToday')
                : t('pharmacy.expiresIn', { count: row.daysUntilExpiry ?? 0 })}
          </div>
        </div>
      ) : t('common.none'),
    },
    {
      title: t('common.status'),
      render: (_: unknown, row: CatalogRow) => row.hasExpired
        ? <Tag color="red">{t('pharmacy.expired')}</Tag>
        : row.quantity === 0
          ? <Tag>{t('pharmacy.outOfStock')}</Tag>
          : row.hasExpiring
            ? <Tag color="orange">{t('pharmacy.expiring')}</Tag>
          : <Tag color={row.quantity <= 10 ? 'orange' : 'green'}>{row.quantity <= 10 ? t('pharmacy.lowStock') : t('pharmacy.normal')}</Tag>,
    },
    {
      title: t('common.actions'),
      render: (_: unknown, row: CatalogRow) => (
        <Space>
          <Button
            type="text"
            icon={<SlidersHorizontal size={15} />}
            onClick={() => {
              setSelectedDrug(row);
              adjustForm.resetFields();
              setAdjustOpen(true);
            }}
          >
            {t('pharmacy.adjustStock')}
          </Button>
          {row.expiredBatches ? (
            <Button
              type="text"
              danger
              icon={<AlertTriangle size={15} />}
              onClick={() => void showExpired(row)}
            >
              {t('pharmacy.processExpired')}
            </Button>
          ) : null}
        </Space>
      ),
    },
  ];

  const adjustmentColumns = [
    { title: t('common.createdAt'), dataIndex: 'created_at', render: (value: string) => formatDate(value) },
    { title: t('common.operator'), dataIndex: 'operator_name', render: (value: string, row: AdjustmentRow) => value || row.operator_id },
    { title: t('pharmacy.adjustmentReason'), dataIndex: 'reason' },
    { title: t('common.status'), dataIndex: 'status', render: (value: string) => <StatusTag value={value} /> },
    {
      title: t('common.actions'),
      render: (_: unknown, row: AdjustmentRow) => row.status === 'ACTIVE' && row.adjustment_type === 'ADJUSTMENT' ? (
        <Button
          type="text"
          danger
          icon={<RotateCcw size={15} />}
          onClick={() => {
            setReverseTarget(row);
            reverseForm.resetFields();
            setReverseOpen(true);
          }}
        >
          {t('pharmacy.reverseAdjustment')}
        </Button>
      ) : null,
    },
  ];

  const groupLabelOf = (row: DispenseRow, item: DispenseItem) => {
    const group = (row.groups || []).find((candidate) => candidate.id === item.group_id);
    return group ? groupHeaderLabel(group) : '';
  };

  const dispenseExpanded = (row: DispenseRow) => (
    <div className="dispense-expanded">
      <List
        size="small"
        dataSource={row.items || []}
        locale={{ emptyText: <EmptyText /> }}
        renderItem={(item: DispenseItem) => (
          <List.Item className={item.role === 'ADDITIVE' ? 'is-additive' : ''}>
            <List.Item.Meta
              title={`${item.snapshot_name} · ${item.snapshot_specification}`}
              description={[groupLabelOf(row, item), item.usage || t('prescriptions.noUsage')].filter(Boolean).join(' · ')}
            />
            <div className="dispense-batch-list">
              {(item.batch_allocations || []).map((batch) => (
                <span key={`${batch.batch_id}-${batch.allocation_type}`}>
                  {batch.batch_number} · {formatDate(batch.expire_date)} · {t('prescriptions.minUnitCount', { count: batch.quantity_min_unit })}
                </span>
              ))}
            </div>
          </List.Item>
        )}
      />
    </div>
  );

  const inventoryContent = (
    <div className="pharmacy-inventory">
      <div className="pharmacy-stats">
        <Card><Statistic title={t('pharmacy.drugTypes')} value={inventorySummary.drugCount} suffix={t('pharmacy.kinds')} /></Card>
        <Card><Statistic title={t('pharmacy.stockTotal')} value={inventorySummary.totalQuantity} suffix={t('pharmacy.units')} /></Card>
        <Card><Statistic title={t('pharmacy.lowStock')} value={inventorySummary.lowCount} suffix={t('pharmacy.kinds')} /></Card>
        <Card><Statistic title={t('pharmacy.expiring90')} value={inventorySummary.expiringCount} suffix={t('pharmacy.kinds')} /></Card>
      </div>
      <div className="list-search-row pharmacy-list-toolbar">
        <Input allowClear placeholder={t('pharmacy.search')} value={inventorySearch} onChange={(event) => setInventorySearch(event.target.value)} />
        <Space className="inventory-primary-actions">
          <Button icon={<Plus size={16} />} onClick={() => setDrugOpen(true)}>{t('pharmacy.createDrug')}</Button>
          <Button type="primary" icon={<PackagePlus size={16} />} onClick={() => setReceiveOpen(true)}>{t('pharmacy.receiveDrug')}</Button>
        </Space>
        <ListToolbar
          sortValue={inventorySort}
          sortOptions={[
            { value: 'quantity_asc', label: t('pharmacy.sortStockAsc') },
            { value: 'quantity_desc', label: t('pharmacy.sortStockDesc') },
            { value: 'name_asc', label: t('pharmacy.sortName') },
          ]}
          onSortChange={setInventorySort}
          groupValue={inventoryFilter}
          groupOptions={[
            { value: 'none', label: t('pharmacy.allDrugs') },
            { value: 'alerts', label: t('pharmacy.alerts', { defaultValue: 'Stock alerts' }) },
            { value: 'low', label: t('pharmacy.lowStock') },
            { value: 'empty', label: t('pharmacy.outOfStock') },
            { value: 'expiring', label: t('pharmacy.expiring') },
            { value: 'expired', label: t('pharmacy.expired') },
          ]}
          onGroupChange={setInventoryFilter}
        />
      </div>
      <Table
        rowKey="id"
        rowClassName={(row: CatalogRow) => row.hasExpired ? 'inventory-row-expired' : row.quantity === 0 ? 'inventory-row-empty' : row.hasExpiring ? 'inventory-row-expiring' : ''}
        columns={inventoryColumns}
        dataSource={inventoryCatalog}
        pagination={{ pageSize: 20 }}
        locale={{ emptyText: <EmptyText /> }}
      />
    </div>
  );

  return (
    <div className="pharmacy-workspace">
      <Tabs
        activeKey={activeTab}
        onChange={(key) => {
          setActiveTab(key);
          setSearchParams((current) => {
            current.set('tab', key);
            return current;
          });
        }}
        items={[
          {
            key: 'dispense',
            label: <span><PackageCheck size={15} /> {t('pharmacy.dispenseTab')} <Tag>{rows.length}</Tag></span>,
            children: <QueryState loading={queue.isLoading} error={queue.error} empty={!rows.length}><Table<DispenseRow> key={targetPrescriptionId} rowKey="id" columns={dispenseColumns} dataSource={rows} rowClassName={(row) => row.id === targetPrescriptionId ? 'workflow-target-row' : ''} expandable={{ expandedRowKeys: expandedDispenseRows, onExpandedRowsChange: (keys) => setExpandedDispenseRows(keys.map(String)), expandedRowRender: dispenseExpanded, rowExpandable: (row) => Boolean(row.items?.length) }} pagination={{ pageSize: 20 }} /></QueryState>,
          },
          { key: 'inventory', label: <span><SlidersHorizontal size={15} /> {t('pharmacy.inventoryTab')}</span>, children: <QueryState loading={stock.isLoading || drugs.isLoading} error={stock.error || drugs.error}>{inventoryContent}</QueryState> },
          { key: 'adjustments', label: <span><History size={15} /> {t('pharmacy.adjustmentHistory')}</span>, children: <QueryState loading={adjustments.isLoading} error={adjustments.error} empty={!adjustments.data?.items?.length}><Table<AdjustmentRow> rowKey="id" columns={adjustmentColumns} dataSource={adjustments.data?.items || []} pagination={{ pageSize: 20 }} /></QueryState> },
        ]}
      />

      <Modal title={t('pharmacy.receiveTitle')} open={receiveOpen} width={960} onCancel={() => setReceiveOpen(false)} onOk={() => receiveForm.submit()} okButtonProps={{ disabled: receive.isPending }}>
        <Form form={receiveForm} layout="vertical" initialValues={{ items: [{}] }} onFinish={(values) => receive.mutate(values)}>
          <Space wrap align="start" style={{ width: '100%' }}>
            <Form.Item name="receipt_no" label={t('pharmacy.receiptNoOptional')} style={{ flex: 1 }}><Input placeholder={t('pharmacy.receiptNoPlaceholder')} /></Form.Item>
            <Form.Item name="supplier_name" label={t('pharmacy.supplier')} rules={[{ required: true }]} style={{ flex: 1 }}><Input /></Form.Item>
          </Space>
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <>
                {fields.map((field, index) => (
                  <Card size="small" key={field.key} style={{ marginBottom: 12 }}>
                    <Row gutter={[12, 0]} align="top">
                      <Col xs={24} md={8}>
                        <Form.Item name={[field.name, 'drug_id']} label={index === 0 ? t('pharmacy.drugType') : undefined} rules={[{ required: true, message: t('pharmacy.drugRequired') }]}>
                          <Select showSearch optionFilterProp="searchText" options={receiveDrugOptions} placeholder={t('pharmacy.selectDrug')} />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={6}>
                        <Form.Item name={[field.name, 'batch_number']} label={index === 0 ? t('pharmacy.newBatchNumber') : undefined} rules={[{ required: true }]}>
                          <Input placeholder={t('pharmacy.batchNumberPlaceholder')} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={4}>
                        <Form.Item name={[field.name, 'expire_date']} label={index === 0 ? t('pharmacy.expiry') : undefined} rules={[{ required: true }]}>
                          <Input type="date" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={3}>
                        <Form.Item name={[field.name, 'quantity_min_unit']} label={index === 0 ? t('pharmacy.receiveQuantity') : undefined} rules={[{ required: true }]}>
                          <InputNumber min={1} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={3}>
                        <Form.Item name={[field.name, 'unit_price']} label={index === 0 ? t('pharmacy.purchasePrice') : undefined} rules={[{ required: true }]}>
                          <InputNumber min={0} precision={4} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={24} style={{ textAlign: 'right' }}>
                        {fields.length > 1 ? <Button type="text" danger icon={<Trash2 size={15} />} onClick={() => remove(field.name)}>{t('common.delete')}</Button> : null}
                      </Col>
                    </Row>
                  </Card>
                ))}
                <Button type="dashed" block icon={<Plus size={16} />} onClick={() => add()}>{t('pharmacy.addReceiveItem')}</Button>
              </>
            )}
          </Form.List>
          <Form.Item label={t('purchases.attachment')}>
            <Upload beforeUpload={() => false} fileList={receiveFiles} onChange={({ fileList }) => setReceiveFiles(fileList)} accept=".pdf,image/*" multiple>
              <Button>{t('purchases.uploadAttachment')}</Button>
            </Upload>
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={t('pharmacy.editPriceTitle', { name: selectedDrug?.name || '' })} open={priceOpen} onCancel={() => setPriceOpen(false)} onOk={() => priceForm.submit()} okButtonProps={{ disabled: updatePrice.isPending }}>
        <Form form={priceForm} layout="vertical" onFinish={(values) => updatePrice.mutate(values)}><Form.Item name="retail_price" label={t('pharmacy.retailPrice')} rules={[{ required: true }]}><InputNumber min={0} precision={4} style={{ width: '100%' }} /></Form.Item></Form>
      </Modal>

      <Modal title={t('pharmacy.editClassification', { name: selectedDrug?.name || '' })} open={classificationOpen} onCancel={() => setClassificationOpen(false)} onOk={() => classificationForm.submit()} okButtonProps={{ disabled: updateClassification.isPending }}>
        <Form form={classificationForm} layout="vertical" onFinish={(values) => updateClassification.mutate(values)}><Form.Item name="dispensing_category" label={t('pharmacy.dispensingCategory')} rules={[{ required: true }]}><Select options={['OTC-GREEN', 'OTC-RED', 'RX', 'RX-SPIRIT-1', 'RX-SPIRIT-2'].map((value) => ({ value, label: value }))} /></Form.Item><Form.Item name="reimbursement_category" label={t('pharmacy.reimbursementCategory')} rules={[{ required: true }]}><Select options={[{ value: 'CLASS_A', label: t('pharmacy.classA') }, { value: 'CLASS_B', label: t('pharmacy.classB') }, { value: 'CLASS_C', label: t('pharmacy.classC') }]} /></Form.Item><Form.Item name="injection_role" label={t('pharmacy.injectionRole')} tooltip={t('pharmacy.injectionRoleHint')} rules={[{ required: true }]}><Select options={[{ value: 'NONE', label: t('pharmacy.injectionRoleNone') }, { value: 'SOLVENT', label: t('pharmacy.injectionRoleSolvent') }, { value: 'ADDITIVE', label: t('pharmacy.injectionRoleAdditive') }]} /></Form.Item></Form>
      </Modal>

      <Modal title={t('pharmacy.adjustTitle', { name: selectedDrug?.name || '' })} open={adjustOpen} onCancel={() => setAdjustOpen(false)} onOk={() => adjustForm.submit()} okButtonProps={{ disabled: adjustInventory.isPending }}>
        <Form form={adjustForm} layout="vertical" onFinish={(values) => adjustInventory.mutate(values)}>
          <Form.Item name="batch_id" label={t('pharmacy.batch')} rules={[{ required: true }]}><Select options={adjustableBatches.map((item) => ({ value: item.batch_id, label: t('pharmacy.currentStock', { batch: item.batch_number, count: item.available_quantity_min }) }))} /></Form.Item>
          {selectedBatch ? <div className="adjust-batch-summary"><strong>{selectedBatch.batch_number}</strong><span>{t('pharmacy.batchAvailable', { count: selectedBatch.available_quantity_min })}</span><span>{t('pharmacy.batchReserved', { count: selectedBatch.reserved_quantity_min })}</span><span>{t('pharmacy.batchSellable', { count: selectedBatch.sellable_quantity_min })}</span><span>{t('pharmacy.batchExpiry', { date: formatDate(selectedBatch.expire_date), days: daysUntilExpiry(selectedBatch.expire_date) ?? 0 })}</span></div> : null}
          <Form.Item name="quantity_delta_min_unit" label={t('pharmacy.adjustmentQuantity')} help={t('pharmacy.adjustmentHelp')} rules={[{ required: true }]}><InputNumber style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="reason" label={t('pharmacy.adjustmentReason')} rules={[{ required: true }]}><Input.TextArea rows={3} /></Form.Item>
        </Form>
      </Modal>

      <Modal title={t('pharmacy.reverseAdjustment')} open={reverseOpen} onCancel={() => setReverseOpen(false)} onOk={() => reverseForm.submit()} okButtonProps={{ disabled: reverseAdjustment.isPending }}>
        <Form form={reverseForm} layout="vertical" onFinish={(values) => reverseAdjustment.mutate(values)}><Form.Item name="reason" label={t('pharmacy.reversalReason')} rules={[{ required: true }]}><Input.TextArea rows={4} /></Form.Item></Form>
      </Modal>

      <CreateDrugModal open={drugOpen} onClose={() => { setDrugOpen(false); void invalidateStock(client); void client.invalidateQueries({ queryKey: ['drugs'] }); }} />
    </div>
  );
}
