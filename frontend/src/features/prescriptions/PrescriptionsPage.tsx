import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Descriptions, Form, Input, InputNumber, List, Modal, Select, Tag, Typography } from 'antd';
import { CreditCard, Edit3, FileText, Search, XCircle } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney } from '../../shared/format';
import { StatusTag } from '../../shared/components/PageIntro';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { usePrescriptions } from './api';
import { useNotifications } from '../../stores';
import { PrescriptionCreateModal } from './PrescriptionCreateModal';
import { PatientRefundModal } from './PatientRefundModal';

type PrescriptionItem = {
  id: string;
  drug_id: string;
  snapshot_name: string;
  snapshot_specification?: string | null;
  snapshot_unit_price: number;
  quantity_min_unit: number;
  usage?: string | null;
  batch_allocations?: Array<{ batch_id: string; batch_number: string; expire_date: string; quantity_min_unit: number; allocation_type: string }>;
};
type Prescription = {
  id: string;
  prescription_no: string;
  status: string;
  total_amount: number;
  created_at?: string;
  patient_id?: string;
  patient_name?: string;
  doctor_id?: string;
  doctor_name?: string;
  items?: PrescriptionItem[];
  cancellation_reason?: string | null;
};
type PaymentForm = { amount: number; channel: string; platform_order_no?: string };
type RefundOrder = { id: string; refund_no: string; amount: number; status: string; refund_type: string; created_at: string; reason: string };

export function PrescriptionsPage() {
  const { t } = useTranslation();
  const { prescriptionId } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('created_desc');
  const [group, setGroup] = useState('status');
  const [editOpen, setEditOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [refundOpen, setRefundOpen] = useState(false);
  const [paymentForm] = Form.useForm<PaymentForm>();
  const [cancelForm] = Form.useForm<{ reason: string }>();
  const prescriptions = usePrescriptions(search);
  const detail = useQuery<Prescription>({
    queryKey: ['prescription', prescriptionId],
    queryFn: async () => (await api.get(`/prescriptions/${prescriptionId}`)).data,
    enabled: Boolean(prescriptionId),
  });
  const paymentDetail = useQuery({
    queryKey: ['prescription-payment', prescriptionId],
    queryFn: async () => (await api.get(`/prescriptions/${prescriptionId}/payments`)).data,
    enabled: Boolean(prescriptionId),
    retry: false,
  });
  const refunds = useQuery<{ items: RefundOrder[] }>({
    queryKey: ['prescription-refunds', prescriptionId],
    queryFn: async () => (await api.get('/payments/refunds', { params: { prescription_id: prescriptionId, page_size: 100 } })).data,
    enabled: Boolean(prescriptionId),
  });
  const confirm = useMutation({
    mutationFn: async () => (await api.post(`/prescriptions/${prescriptionId}/confirm`)).data,
    onSuccess: () => {
      notify({ title: t('prescriptions.confirmed'), message: t('prescriptions.confirmedDetail'), level: 'success' });
      void client.invalidateQueries({ queryKey: ['prescription', prescriptionId] });
      void client.invalidateQueries({ queryKey: ['prescriptions'] });
    },
    onError: (error: unknown) => {
      const response = (error as { response?: { data?: { error?: { message?: string }; detail?: string } } }).response?.data;
      notify({ title: t('prescriptions.confirmFailed'), message: response?.error?.message || response?.detail || t('prescriptions.confirmFailedDetail'), level: 'error' });
    },
  });
  const payment = useMutation({
    mutationFn: async (values: PaymentForm) => (await api.post(`/prescriptions/${prescriptionId}/payments`, values)).data,
    onSuccess: () => {
      notify({ title: t('prescriptions.paymentRegistered'), message: t('prescriptions.paymentRegisteredDetail'), level: 'success' });
      setPaymentOpen(false);
      paymentForm.resetFields();
      void client.invalidateQueries({ queryKey: ['prescription-payment', prescriptionId] });
      void client.invalidateQueries({ queryKey: ['payments'] });
    },
    onError: () => notify({ title: t('prescriptions.paymentFailed'), message: t('prescriptions.paymentFailedDetail'), level: 'error' }),
  });
  const cancel = useMutation({
    mutationFn: async (values: { reason: string }) => api.post(`/prescriptions/${prescriptionId}/cancel`, values),
    onSuccess: () => {
      notify({ title: t('prescriptions.cancelled'), message: t('prescriptions.cancelledDetail'), level: 'success' });
      setCancelOpen(false);
      cancelForm.resetFields();
      void client.invalidateQueries({ queryKey: ['prescription', prescriptionId] });
      void client.invalidateQueries({ queryKey: ['prescriptions'] });
    },
    onError: () => notify({ title: t('prescriptions.cancelFailed'), message: t('prescriptions.cancelFailedDetail'), level: 'error' }),
  });
  const items = useMemo(() => {
    const source = ((prescriptions.data?.items || []) as Prescription[]).filter((item) => `${item.id} ${item.prescription_no} ${item.patient_name || ''} ${item.patient_id || ''} ${item.doctor_id || ''}`.toLowerCase().includes(search.toLowerCase()));
    return source.sort((a, b) => sort === 'created_asc'
      ? String(a.created_at || '').localeCompare(String(b.created_at || ''))
      : sort === 'amount_desc' ? Number(b.total_amount) - Number(a.total_amount) : String(b.created_at || '').localeCompare(String(a.created_at || '')));
  }, [prescriptions.data, search, sort]);
  const groups = useMemo(() => {
    if (group === 'none') return [{ key: 'all', label: '', items }];
    const map = new Map<string, Prescription[]>();
    items.forEach((item) => map.set(item.status, [...(map.get(item.status) || []), item]));
    return Array.from(map.entries()).map(([key, grouped]) => ({ key, label: t(`status.${key}`, { defaultValue: key }), items: grouped }));
  }, [group, items, t]);
  const paymentChannel = Form.useWatch('channel', paymentForm);
  const openPayment = () => {
    paymentForm.setFieldsValue({ platform_order_no: undefined, amount: Number(detail.data?.total_amount || 0), channel: 'CASH' });
    setPaymentOpen(true);
  };
  const actions = detail.data?.status === 'DRAFT' ? <><Button icon={<Edit3 size={16} />} onClick={() => setEditOpen(true)}>{t('prescriptions.edit')}</Button><Button danger icon={<XCircle size={16} />} onClick={() => setCancelOpen(true)}>{t('prescriptions.cancel')}</Button><Button type="primary" disabled={confirm.isPending} onClick={() => confirm.mutate()}>{t('prescriptions.confirm')}</Button></> : detail.data?.status === 'CONFIRMED' && paymentDetail.data?.status !== 'PENDING' ? <><Button danger icon={<XCircle size={16} />} onClick={() => setCancelOpen(true)}>{t('prescriptions.cancel')}</Button><Button type="primary" icon={<CreditCard size={16} />} onClick={openPayment}>{t('prescriptions.registerPayment')}</Button></> : detail.data?.status === 'CONFIRMED' ? <><Button danger icon={<XCircle size={16} />} onClick={() => setCancelOpen(true)}>{t('prescriptions.cancel')}</Button><Tag color="orange">{t('prescriptions.pendingPayment')}</Tag></> : detail.data?.status === 'PAID' ? <Button danger onClick={() => setRefundOpen(true)}>{t('prescriptions.refundBeforeDispense')}</Button> : detail.data?.status === 'DISPENSED' ? <Button danger onClick={() => setRefundOpen(true)}>{t('prescriptions.returnMedication')}</Button> : null;

  return <div className={`split-workspace ${prescriptionId ? '' : 'selection-empty'}`}>
    <aside className="split-list has-list-toolbar">
      <div className="split-list-header"><div><Typography.Title level={4}>{t('prescriptions.title')}</Typography.Title><Typography.Text type="secondary">{t('prescriptions.count', { count: prescriptions.data?.total || 0 })}</Typography.Text></div></div>
      <div className="list-search-row"><Input allowClear prefix={<Search size={16} />} placeholder={t('prescriptions.search')} value={search} onChange={(event) => setSearch(event.target.value)} /><ListToolbar sortValue={sort} sortOptions={[{ value: 'created_desc', label: t('prescriptions.sortNewest') }, { value: 'created_asc', label: t('prescriptions.sortOldest') }, { value: 'amount_desc', label: t('prescriptions.sortAmount') }]} onSortChange={setSort} groupValue={group} groupOptions={[{ value: 'status', label: t('prescriptions.groupStatus') }, { value: 'none', label: t('prescriptions.groupNone') }]} onGroupChange={setGroup} /></div>
      <div className="split-list-scroll">{groups.map((section) => <section className="list-group" key={section.key}>{section.label ? <Typography.Text className="list-group-title" type="secondary">{section.label} · {section.items.length}</Typography.Text> : null}<List dataSource={section.items} renderItem={(item) => <List.Item className={prescriptionId === item.id ? 'selected' : ''} onClick={() => navigate(`/prescriptions/${item.id}`)}><List.Item.Meta avatar={<span className="list-avatar"><FileText size={17} /></span>} title={<span>{item.prescription_no} <StatusTag value={item.status} /></span>} description={`${item.patient_name || item.patient_id || t('common.none')} · ${formatMoney(item.total_amount)} · ${formatDate(item.created_at)}`} /></List.Item>} /></section>)}</div>
    </aside>
    {prescriptionId ? <section className="split-detail">{!detail.data ? null : <><div className="detail-header"><div><Typography.Title level={2}>{detail.data.prescription_no}</Typography.Title><Typography.Text type="secondary">{t('prescriptions.prescriptionId', { id: detail.data.id })}</Typography.Text></div><div className="detail-actions"><StatusTag value={detail.data.status} />{actions}</div></div><Descriptions className="detail-summary" column={{ xs: 1, md: 2, xl: 4 }}><Descriptions.Item label={t('common.patient')}>{detail.data.patient_name || detail.data.patient_id}</Descriptions.Item><Descriptions.Item label={t('common.doctor')}>{detail.data.doctor_name || detail.data.doctor_id}</Descriptions.Item><Descriptions.Item label={t('common.amount')}>{formatMoney(detail.data.total_amount)}</Descriptions.Item><Descriptions.Item label={t('common.createdAt')}>{formatDate(detail.data.created_at)}</Descriptions.Item></Descriptions>{detail.data.status === 'CANCELLED' ? <Card size="small" className="cancellation-reason"><Typography.Text strong>{t('prescriptions.cancellationReason')}</Typography.Text><Typography.Paragraph>{detail.data.cancellation_reason || t('common.none')}</Typography.Paragraph></Card> : null}<div className="detail-section"><div className="detail-section-title"><Typography.Title level={4}>{t('prescriptions.drugItems')}</Typography.Title><Typography.Text type="secondary">{t('prescriptions.itemCount', { count: detail.data.items?.length || 0 })}</Typography.Text></div><List bordered dataSource={detail.data.items || []} renderItem={(item) => <List.Item extra={<strong>{formatMoney(Number(item.snapshot_unit_price) * item.quantity_min_unit)}</strong>}><List.Item.Meta title={item.snapshot_name} description={`${item.snapshot_specification || t('common.none')} · ${item.usage || t('prescriptions.noUsage')}`} /><Tag>{t('prescriptions.minUnitCount', { count: item.quantity_min_unit })}</Tag></List.Item>} /></div>{refunds.data?.items?.length ? <div className="detail-section"><Typography.Title level={4}>{t('prescriptions.refundOrders')}</Typography.Title><List size="small" dataSource={refunds.data.items} renderItem={(refund) => <List.Item><List.Item.Meta title={refund.refund_no} description={`${refund.refund_type} · ${refund.reason}`} /><span>{formatMoney(refund.amount)} · <StatusTag value={refund.status} /></span></List.Item>} /></div> : null}</>}</section> : null}
    <PrescriptionCreateModal patientId={detail.data?.patient_id || ''} patientName={detail.data?.patient_name} prescription={editOpen ? detail.data : undefined} open={editOpen} onClose={() => setEditOpen(false)} onCreated={() => { void client.invalidateQueries({ queryKey: ['prescription', prescriptionId] }); void client.invalidateQueries({ queryKey: ['prescriptions'] }); }} />
    <PatientRefundModal open={refundOpen} prescriptionId={prescriptionId || ''} items={(detail.data?.items || []).map((item) => ({ ...item, batch_allocations: item.batch_allocations || [] }))} preDispense={detail.data?.status === 'PAID'} openAmount={Number(detail.data?.total_amount || 0)} onClose={() => setRefundOpen(false)} onSuccess={() => { void client.invalidateQueries({ queryKey: ['prescription', prescriptionId] }); void client.invalidateQueries({ queryKey: ['prescriptions'] }); void client.invalidateQueries({ queryKey: ['payments'] }); void client.invalidateQueries({ queryKey: ['prescription-refunds', prescriptionId] }); }} />
    <Modal title={t('prescriptions.registerPayment')} open={paymentOpen} onCancel={() => setPaymentOpen(false)} onOk={() => paymentForm.submit()} okButtonProps={{ disabled: payment.isPending }}><Form form={paymentForm} layout="vertical" onFinish={(values) => payment.mutate(values)}><Form.Item name="amount" label={t('prescriptions.receivableAmount')} rules={[{ required: true }]}><InputNumber min={0} precision={2} style={{ width: '100%' }} /></Form.Item><Form.Item name="channel" label={t('prescriptions.paymentChannel')} rules={[{ required: true }]}><Select options={[{ value: 'CASH', label: t('prescriptions.cash') }, { value: 'WECHAT', label: t('prescriptions.wechat') }, { value: 'ALIPAY', label: t('prescriptions.alipay') }, { value: 'CARD', label: t('prescriptions.card') }]} /></Form.Item>{paymentChannel !== 'CASH' ? <Form.Item name="platform_order_no" label={t('prescriptions.platformOrderNo')} help={t('prescriptions.platformOrderNoHint')} rules={[{ required: true }]}><Input /></Form.Item> : null}</Form></Modal>
    <Modal title={t('prescriptions.cancel')} open={cancelOpen} onCancel={() => setCancelOpen(false)} onOk={() => cancelForm.submit()} okButtonProps={{ disabled: cancel.isPending }}><Form form={cancelForm} layout="vertical" onFinish={(values) => cancel.mutate(values)}><Form.Item name="reason" label={t('prescriptions.cancelReason')} rules={[{ required: true, min: 2 }]}><Input.TextArea rows={4} /></Form.Item></Form></Modal>
  </div>;
}
