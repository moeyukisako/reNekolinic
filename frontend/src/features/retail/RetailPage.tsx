import { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Form, Input, InputNumber, List, Modal, Select, Space, Typography } from 'antd';
import { Plus, Search, ShoppingBag, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../../api';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { formatDate, formatMoney } from '../../shared/format';
import { StatusTag } from '../../shared/components/PageIntro';
import { useNotifications } from '../../stores';
import { PatientRefundModal } from '../prescriptions/PatientRefundModal';
import { PrintButton } from '../../shared/print/PrintButton';
import { DEFAULT_PAPER, type PrescriptionPrintData } from '../../shared/print/types';

type Drug = { id: string; generic_name: string; product_name?: string | null; dispensing_category: string; retail_price: number; specification: string };
type InventoryRow = { drug_id: string; sellable_quantity_min: number };
type Item = { id: string; drug_id?: string; snapshot_name: string; quantity_min_unit: number; snapshot_unit_price: number; snapshot_specification: string; batch_allocations?: Array<{ batch_id: string; batch_number: string; expire_date: string; quantity_min_unit: number; allocation_type: string }> };
type RetailOrder = { id: string; prescription_no: string; status: string; total_amount: number; created_at: string; payment_id?: string | null; payment_status?: string | null; items: Item[] };
type RefundOrder = { id: string; refund_no: string; amount: number; refund_type: string; status: string; reason: string; original_payment_id?: string };
type PaymentValues = { channel: string; platform_order_no?: string };
type RetailForm = { items: Array<{ drug_id: string; quantity_min_unit: number }> };

export function RetailPage() {
  const { t } = useTranslation();
  const { orderId } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [refundOpen, setRefundOpen] = useState(false);
  const [form] = Form.useForm<RetailForm>();
  const [paymentForm] = Form.useForm<PaymentValues>();
  const paymentChannel = Form.useWatch('channel', paymentForm);
  const selectedItems = Form.useWatch('items', form) || [];

  const orders = useQuery<{ items: RetailOrder[]; total: number }>({ queryKey: ['retail-orders', search], queryFn: async () => (await api.get('/retail-orders', { params: { search: search || undefined, page_size: 100 } })).data });
  const drugs = useQuery<{ items: Drug[] }>({ queryKey: ['retail-drugs'], queryFn: async () => (await api.get('/inventory/drugs', { params: { page_size: 100 } })).data });
  const inventory = useQuery<{ items: Array<InventoryRow & { generic_name: string; product_name?: string | null }> }>({ queryKey: ['retail-inventory'], queryFn: async () => (await api.get('/inventory/drug-summary', { params: { page_size: 100 } })).data, retry: false });
  const detail = useQuery<RetailOrder>({ queryKey: ['retail-order', orderId], queryFn: async () => (await api.get(`/retail-orders/${orderId}`)).data, enabled: Boolean(orderId) });
  const payment = useQuery<{ id: string; order_no: string; status: string }>({ queryKey: ['retail-payment', orderId], queryFn: async () => (await api.get(`/prescriptions/${orderId}/payments`)).data, enabled: Boolean(orderId && detail.data?.payment_id), retry: false });
  const refunds = useQuery<{ items: RefundOrder[] }>({ queryKey: ['retail-refunds', orderId], queryFn: async () => (await api.get('/payments/refunds', { params: { prescription_id: orderId, page_size: 100 } })).data, enabled: Boolean(orderId) });
  useEffect(() => { if (inventory.error) notify({ title: t('retail.failed'), message: t('retail.inventoryFailed', { defaultValue: 'Inventory could not be loaded.' }), level: 'error' }); }, [inventory.error, notify, t]);
  const stockByDrug = useMemo(() => (inventory.data?.items || []).reduce<Record<string, number>>((result, row) => { result[row.drug_id] = Number(row.sellable_quantity_min); return result; }, {}), [inventory.data]);
  const options = useMemo(() => (drugs.data?.items || []).filter((drug) => !drug.dispensing_category.startsWith('RX')).map((drug) => {
    const stock = stockByDrug[drug.id] || 0;
    const selectedElsewhere = selectedItems.some((item, index) => item?.drug_id === drug.id && index !== selectedItems.findIndex((candidate) => candidate?.drug_id === drug.id));
    return { value: drug.id, disabled: stock <= 0 || selectedElsewhere, label: `${drug.product_name || drug.generic_name} · ${drug.specification} · ${t('retail.stock', { count: stock, defaultValue: `Stock ${stock}` })} · ${formatMoney(drug.retail_price)}` };
  }), [drugs.data, selectedItems, stockByDrug, t]);

  const create = useMutation({ mutationFn: async (values: RetailForm) => (await api.post('/retail-orders', values)).data, onSuccess: (data: RetailOrder) => { setOpen(false); form.resetFields(); void client.invalidateQueries({ queryKey: ['retail-orders'] }); navigate(`/retail/${data.id}`); notify({ title: t('retail.created'), message: t('retail.createdDetail'), level: 'success' }); }, onError: () => notify({ title: t('retail.failed'), message: t('retail.failedDetail'), level: 'error' }) });
  const confirm = useMutation({ mutationFn: async () => (await api.post(`/prescriptions/${orderId}/confirm`)).data, onSuccess: () => { void client.invalidateQueries({ queryKey: ['retail-order', orderId] }); void client.invalidateQueries({ queryKey: ['retail-orders'] }); notify({ title: t('retail.confirmed'), message: t('retail.confirmedDetail'), level: 'success' }); }, onError: () => notify({ title: t('retail.failed'), message: t('retail.failedDetail'), level: 'error' }) });
  const registerPayment = useMutation({ mutationFn: async (values: PaymentValues) => (await api.post(`/prescriptions/${orderId}/payments`, { ...values, amount: detail.data?.total_amount })).data, onSuccess: () => { setPaymentOpen(false); paymentForm.resetFields(); void client.invalidateQueries({ queryKey: ['retail-order', orderId] }); notify({ title: t('retail.paymentRegistered'), message: t('retail.paymentRegisteredDetail'), level: 'success' }); }, onError: () => notify({ title: t('retail.failed'), message: t('retail.failedDetail'), level: 'error' }) });
  const confirmPayment = useMutation({ mutationFn: async () => (await api.post(`/payments/${detail.data?.payment_id}/confirm`)).data, onSuccess: () => { void client.invalidateQueries({ queryKey: ['retail-order', orderId] }); void client.invalidateQueries({ queryKey: ['retail-payment', orderId] }); notify({ title: t('retail.paymentConfirmed'), message: t('retail.paymentConfirmedDetail'), level: 'success' }); }, onError: () => notify({ title: t('retail.failed'), message: t('retail.failedDetail'), level: 'error' }) });
  const dispense = useMutation({ mutationFn: async () => (await api.post(`/prescriptions/${orderId}/dispense`, {}, { headers: { 'Idempotency-Key': crypto.randomUUID() } })).data, onSuccess: () => { void client.invalidateQueries({ queryKey: ['retail-order', orderId] }); void client.invalidateQueries({ queryKey: ['retail-orders'] }); void client.invalidateQueries({ queryKey: ['inventory-overview'] }); notify({ title: t('retail.dispensed'), message: t('retail.dispensedDetail'), level: 'success' }); }, onError: () => notify({ title: t('retail.failed'), message: t('retail.failedDetail'), level: 'error' }) });
  const pendingRefund = refunds.data?.items.some((refund) => refund.status === 'PENDING') || false;
  const receiptJob = detail.data && ['CONFIRMED', 'PAID', 'DISPENSED', 'CANCELLED'].includes(detail.data.status) ? { kind: 'RETAIL_RECEIPT' as const, paper: DEFAULT_PAPER.RETAIL_RECEIPT, data: detail.data as PrescriptionPrintData } : null;
  const retailActions = pendingRefund
    ? <Typography.Text type="warning">{t('prescriptions.refundPending', { defaultValue: 'Refund is awaiting confirmation.' })}</Typography.Text>
    : <>
      {detail.data?.status === 'DRAFT' ? <Button type="primary" onClick={() => confirm.mutate()} loading={confirm.isPending}>{t('retail.confirm')}</Button> : null}
      {detail.data?.status === 'CONFIRMED' && !detail.data.payment_id ? <Button type="primary" onClick={() => { paymentForm.setFieldsValue({ channel: 'CASH' }); setPaymentOpen(true); }}>{t('retail.registerPayment')}</Button> : null}
      {detail.data?.status === 'CONFIRMED' && detail.data.payment_status === 'PENDING' ? <Button type="primary" onClick={() => confirmPayment.mutate()} loading={confirmPayment.isPending}>{t('retail.confirmPayment')}</Button> : null}
      {detail.data?.status === 'PAID' ? <><Button type="primary" onClick={() => dispense.mutate()} loading={dispense.isPending}>{t('retail.dispense')}</Button><Button danger onClick={() => setRefundOpen(true)}>{t('prescriptions.refundBeforeDispense')}</Button><PrintButton job={receiptJob} /></> : null}
      {detail.data?.status === 'DISPENSED' ? <><Button danger onClick={() => setRefundOpen(true)}>{t('prescriptions.returnMedication')}</Button><PrintButton job={receiptJob} /></> : null}
    </>;

  return <div className="split-workspace">
    <aside className="split-list has-list-toolbar"><div className="split-list-header"><div><Typography.Title level={4}>{t('retail.title')}</Typography.Title><Typography.Text type="secondary">{t('retail.description')}</Typography.Text></div><Button type="primary" icon={<Plus size={16} />} onClick={() => setOpen(true)}>{t('retail.sell')}</Button></div><Input prefix={<Search size={16} />} allowClear placeholder={t('retail.search')} value={search} onChange={(event) => setSearch(event.target.value)} /><div className="split-list-scroll"><List dataSource={orders.data?.items || []} renderItem={(item) => <List.Item className={orderId === item.id ? 'selected' : ''} onClick={() => navigate(`/retail/${item.id}`)}><List.Item.Meta avatar={<span className="list-avatar"><ShoppingBag size={16} /></span>} title={item.prescription_no} description={`${formatDate(item.created_at)} · ${formatMoney(item.total_amount)}`} /><StatusTag value={item.status} /></List.Item>} /></div></aside>
    {orderId && detail.data ? <section className="split-detail"><Card title={detail.data.prescription_no} extra={<StatusTag value={detail.data.status} />}><Typography.Paragraph type="secondary">{t('retail.orderId')}: {detail.data.id}</Typography.Paragraph><List dataSource={detail.data.items || []} renderItem={(item) => <List.Item><List.Item.Meta title={item.snapshot_name} description={`${item.snapshot_specification} · ${t('retail.quantity')}: ${item.quantity_min_unit}`} /><Typography.Text>{formatMoney(item.snapshot_unit_price * item.quantity_min_unit)}</Typography.Text></List.Item>} /><Typography.Title level={4}>{formatMoney(detail.data.total_amount)}</Typography.Title>{payment.data ? <Typography.Paragraph type="secondary">{t('retail.payment')}: <Button type="link" onClick={() => navigate(`/payments/${payment.data.id}`)}>{payment.data.order_no}</Button> · {payment.data.status}</Typography.Paragraph> : null}{refunds.data?.items.length ? <div className="detail-section"><Typography.Title level={4}>{t('payments.refundOrders', { defaultValue: 'Refund orders' })}</Typography.Title><List size="small" dataSource={refunds.data.items} renderItem={(refund) => <List.Item className="clickable-row" onClick={() => refund.original_payment_id ? navigate(`/payments/${refund.original_payment_id}?refund=${refund.id}`) : undefined}><List.Item.Meta title={refund.refund_no} description={`${refund.refund_type} · ${refund.reason}`} /><Space><span>{formatMoney(refund.amount)}</span><StatusTag value={refund.status} /></Space></List.Item>} /></div> : null}<Space>{retailActions}</Space></Card></section> : null}
    <Modal title={t('retail.sellTitle')} open={open} closable closeIcon={<X size={18} />} onCancel={() => setOpen(false)} onOk={() => form.submit()} okButtonProps={{ loading: create.isPending }}>
      <Form form={form} layout="vertical" onFinish={(values) => create.mutate(values)} initialValues={{ items: [{ quantity_min_unit: 1 }] }}>
        <Form.List name="items">
          {(fields, { add, remove }) => <>
            {fields.map((field, index) => {
              const selected = selectedItems[field.name]?.drug_id;
              const maxStock = selected ? stockByDrug[selected] || 0 : undefined;
              return <Space key={field.key} align="start" style={{ display: 'flex', width: '100%' }}>
                <Form.Item {...field} name={[field.name, 'drug_id']} rules={[{ required: true }]} style={{ flex: 1 }}>
                  <Select showSearch optionFilterProp="label" options={options} placeholder={t('retail.selectDrug')} />
                </Form.Item>
                <Form.Item {...field} name={[field.name, 'quantity_min_unit']} rules={[{ required: true, type: 'number', min: 1, max: maxStock }]}>
                  <InputNumber min={1} max={maxStock} disabled={!selected} />
                </Form.Item>
                {index > 0 ? <Button type="text" danger icon={<X size={16} />} aria-label={t('common.remove', { defaultValue: 'Remove' })} onClick={() => remove(field.name)} /> : null}
              </Space>;
            })}
            <Button type="dashed" onClick={() => add({ quantity_min_unit: 1 })}>{t('retail.addItem')}</Button>
          </>}
        </Form.List>
      </Form>
    </Modal>
    <Modal title={t('retail.registerPayment')} open={paymentOpen} onCancel={() => setPaymentOpen(false)} onOk={() => paymentForm.submit()} okButtonProps={{ loading: registerPayment.isPending }}><Form form={paymentForm} layout="vertical" onFinish={(values) => registerPayment.mutate(values)}><Form.Item name="channel" label={t('prescriptions.paymentChannel')} rules={[{ required: true }]}><Select options={[{ value: 'CASH', label: t('prescriptions.cash') }, { value: 'WECHAT', label: t('prescriptions.wechat') }, { value: 'ALIPAY', label: t('prescriptions.alipay') }, { value: 'CARD', label: t('prescriptions.card') }]} /></Form.Item>{paymentChannel && paymentChannel !== 'CASH' ? <Form.Item name="platform_order_no" label={t('prescriptions.platformOrderNo')} rules={[{ required: true }]}><Input /></Form.Item> : null}</Form></Modal>
    <PatientRefundModal open={refundOpen} prescriptionId={orderId || ''} basePath="/retail-orders" items={(detail.data?.items || []).map((item) => ({ ...item, batch_allocations: item.batch_allocations || [] }))} preDispense={detail.data?.status === 'PAID'} openAmount={Number(detail.data?.total_amount || 0)} onClose={() => setRefundOpen(false)} onSuccess={() => { void client.invalidateQueries({ queryKey: ['retail-order', orderId] }); void client.invalidateQueries({ queryKey: ['retail-orders'] }); void client.invalidateQueries({ queryKey: ['retail-payment', orderId] }); void client.invalidateQueries({ queryKey: ['retail-refunds', orderId] }); void client.invalidateQueries({ queryKey: ['payments'] }); }} />
  </div>;
}
