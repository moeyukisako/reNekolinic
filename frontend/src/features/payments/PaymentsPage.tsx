import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { App, Button, Descriptions, Form, Input, List, Modal, Space, Tooltip, Typography } from 'antd';
import { CheckCircle2, CircleAlert, Copy, CreditCard, RotateCcw, Search, XCircle } from 'lucide-react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { formatDate, formatMoney, shortId } from '../../shared/format';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { StatusTag } from '../../shared/components/PageIntro';
import { useNotifications } from '../../stores';
import { EmptyText } from '../../shared/components/EmptyText';
import { copyText } from '../../shared/clipboard';

type Payment = { id: string; order_no: string; prescription_id: string; prescription_no?: string | null; order_type?: string; patient_name?: string | null; amount: number; channel: string; platform_order_no?: string | null; status: string; paid_at?: string | null; created_at?: string; operator_id: string; operator_name?: string | null };
type RefundOrder = { id: string; refund_no: string; prescription_id: string; amount: number; refund_type: string; channel: string; status: string; reason: string; created_at: string; operator_name?: string | null };

export function PaymentsPage() {
  const { t } = useTranslation();
  const { paymentId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const { message } = App.useApp();
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('date_desc');
  const [group, setGroup] = useState('status');
  const [rejectRefundId, setRejectRefundId] = useState<string>();
  const [rejectForm] = Form.useForm<{ reason: string }>();
  const statusFilter = searchParams.get('status')?.toUpperCase();
  const list = useQuery<{ items: Payment[]; total: number }>({ queryKey: ['payments', statusFilter, search], queryFn: async () => (await api.get('/payments', { params: { search: search || undefined, page_size: 100, ...(statusFilter ? { status: statusFilter } : {}) } })).data });
  const selected = list.data?.items.find((item) => item.id === paymentId);
  const refunds = useQuery<{ items: RefundOrder[] }>({ queryKey: ['payment-refunds', selected?.prescription_id], queryFn: async () => (await api.get('/payments/refunds', { params: { prescription_id: selected?.prescription_id, page_size: 100 } })).data, enabled: Boolean(selected?.prescription_id) });
  const confirm = useMutation({ mutationFn: async (id: string) => (await api.post(`/payments/${id}/confirm`)).data, onSuccess: () => { notify({ title: t('payments.confirmed'), message: t('payments.confirmedDetail'), level: 'success' }); void client.invalidateQueries({ queryKey: ['payments'] }); void client.invalidateQueries({ queryKey: ['prescriptions'] }); }, onError: () => notify({ title: t('payments.confirmFailed'), message: t('payments.confirmFailedDetail'), level: 'error' }) });
  const confirmRefund = useMutation({ mutationFn: async (id: string) => (await api.post(`/payments/refunds/${id}/confirm`)).data, onSuccess: () => { message.success(t('payments.refundConfirmed')); void client.invalidateQueries({ queryKey: ['payment-refunds'] }); void client.invalidateQueries({ queryKey: ['prescription-refunds'] }); void client.invalidateQueries({ queryKey: ['retail-refunds'] }); }, onError: () => message.error(t('payments.refundConfirmFailed')) });
  const rejectRefund = useMutation({ mutationFn: async (values: { reason: string }) => (await api.post(`/payments/refunds/${rejectRefundId}/reject`, values)).data, onSuccess: () => { setRejectRefundId(undefined); rejectForm.resetFields(); message.success(t('payments.refundRejected', { defaultValue: 'Refund rejected' })); void client.invalidateQueries({ queryKey: ['payment-refunds'] }); void client.invalidateQueries({ queryKey: ['prescription-refunds'] }); void client.invalidateQueries({ queryKey: ['retail-refunds'] }); void client.invalidateQueries({ queryKey: ['prescriptions'] }); void client.invalidateQueries({ queryKey: ['retail-orders'] }); void client.invalidateQueries({ queryKey: ['pharmacy-queue'] }); void client.invalidateQueries({ queryKey: ['inventory-overview'] }); }, onError: () => message.error(t('payments.refundRejectFailed', { defaultValue: 'Refund rejection failed' })) });
  const statusIcon = (status: string) => status === 'PAID' ? <CheckCircle2 className="status-icon success" size={16} /> : status === 'VOID' ? <XCircle className="status-icon error" size={16} /> : <CircleAlert className="status-icon warning" size={16} />;
  const items = useMemo(() => {
    const source = (list.data?.items || []).filter((item) => `${item.order_no} ${item.channel} ${item.prescription_id} ${item.prescription_no || ''} ${item.platform_order_no || ''}`.toLowerCase().includes(search.toLowerCase()));
    return source.sort((a, b) => sort === 'amount_desc' ? Number(b.amount) - Number(a.amount) : sort === 'date_asc' ? String(a.created_at || '').localeCompare(String(b.created_at || '')) : String(b.created_at || '').localeCompare(String(a.created_at || '')));
  }, [list.data, search, sort]);
  const groups = useMemo(() => {
    if (group === 'none') return [{ key: 'all', label: '', items }];
    const map = new Map<string, Payment[]>();
    items.forEach((item) => map.set(item.status, [...(map.get(item.status) || []), item]));
    return Array.from(map.entries()).map(([key, grouped]) => ({ key, label: t(`status.${key}`, { defaultValue: key }), items: grouped }));
  }, [group, items, t]);
  const channelLabel = (channel?: string) => channel ? t(`prescriptions.${channel.toLowerCase()}`, { defaultValue: channel }) : t('common.none');
  const copyPrescriptionId = async () => { if (!selected?.prescription_id) return; try { await copyText(selected.prescription_id); message.success(t('common.copied')); } catch { message.error(t('common.copyFailed')); } };
  const openOrder = () => { if (!selected) return; navigate(selected.order_type === 'RETAIL' ? `/retail/${selected.prescription_id}` : `/prescriptions/${selected.prescription_id}`); };
  const orderLabel = selected?.order_type === 'RETAIL' ? t('payments.retailOrder', { defaultValue: 'Retail order' }) : t('payments.prescription');
  return <div className={`split-workspace ${paymentId ? '' : 'selection-empty'}`}>
    <aside className="split-list"><div className="split-list-header"><div><Typography.Title level={4}>{t('payments.title')}</Typography.Title><Typography.Text type="secondary">{t('payments.count', { count: list.data?.total || 0 })}</Typography.Text></div></div><div className="list-search-row"><Input allowClear prefix={<Search size={16} />} placeholder={t('payments.search')} value={search} onChange={(event) => setSearch(event.target.value)} /><ListToolbar sortValue={sort} sortOptions={[{ value: 'date_desc', label: t('payments.sortNewest') }, { value: 'date_asc', label: t('payments.sortOldest') }, { value: 'amount_desc', label: t('payments.sortAmount') }]} onSortChange={setSort} groupValue={group} groupOptions={[{ value: 'status', label: t('payments.groupStatus') }, { value: 'none', label: t('payments.groupNone') }]} onGroupChange={setGroup} /></div><div className="split-list-scroll">{groups.map((section) => <section className="list-group" key={section.key}>{section.label ? <Typography.Text className="list-group-title" type="secondary">{section.label} · {section.items.length}</Typography.Text> : null}<List dataSource={section.items} renderItem={(item) => <List.Item className={paymentId === item.id ? 'selected' : ''} onClick={() => navigate(`/payments/${item.id}`)}><List.Item.Meta avatar={<span className="list-avatar">{statusIcon(item.status)}</span>} title={<span>{item.order_no} {statusIcon(item.status)}</span>} description={`${item.order_type === 'RETAIL' ? t('payments.retailOrder', { defaultValue: 'Retail order' }) : t('payments.prescription')} · ${formatMoney(item.amount)} · ${formatDate(item.paid_at || item.created_at)}`} /></List.Item>} /></section>)}</div></aside>
    {paymentId ? <section className="split-detail">{!selected ? <EmptyText /> : <><div className="detail-header"><div><Typography.Title level={2}>{selected.order_no}</Typography.Title><Typography.Text type="secondary">{t('payments.paymentId', { id: selected.id })}</Typography.Text></div><div className="detail-actions"><StatusTag value={selected.status} />{selected.status === 'PENDING' ? <Button type="primary" icon={<CreditCard size={16} />} disabled={confirm.isPending} onClick={() => confirm.mutate(selected.id)}>{t('payments.confirm')}</Button> : null}</div></div><Descriptions className="detail-summary" column={{ xs: 1, md: 2 }}><Descriptions.Item label={orderLabel}><Space><Button type="link" onClick={openOrder}>{selected.prescription_no || selected.prescription_id}</Button><span className="copyable-id"><Tooltip title={t('common.copy')}><Button type="text" size="small" icon={<Copy size={14} />} aria-label={t('common.copy')} onClick={copyPrescriptionId} /></Tooltip></span></Space></Descriptions.Item><Descriptions.Item label={t('common.amount')}>{formatMoney(selected.amount)}</Descriptions.Item><Descriptions.Item label={t('payments.channel')}>{channelLabel(selected.channel)}</Descriptions.Item><Descriptions.Item label={t('prescriptions.platformOrderNo')}>{selected.platform_order_no || t('common.none')}</Descriptions.Item><Descriptions.Item label={t('payments.confirmedAt')}>{formatDate(selected.paid_at)}</Descriptions.Item><Descriptions.Item label={t('common.operator')}>{selected.operator_name || shortId(selected.operator_id)}</Descriptions.Item></Descriptions>{refunds.data?.items?.length ? <div className="detail-section"><Typography.Title level={4}>{t('payments.refundOrders')}</Typography.Title><List size="small" dataSource={refunds.data.items} renderItem={(refund) => <List.Item onClick={() => navigate(`/payments/${selected.id}?refund=${refund.id}`)} className="clickable-row"><List.Item.Meta avatar={<RotateCcw size={16} />} title={refund.refund_no} description={`${refund.refund_type} · ${refund.reason}`} /><Space><span>{formatMoney(refund.amount)}</span><StatusTag value={refund.status} />{refund.status === 'PENDING' ? <><Button size="small" danger onClick={(event) => { event.stopPropagation(); setRejectRefundId(refund.id); }}>{t('payments.rejectRefund', { defaultValue: 'Reject' })}</Button><Button size="small" type="primary" onClick={(event) => { event.stopPropagation(); confirmRefund.mutate(refund.id); }}>{t('payments.confirmRefund')}</Button></> : null}</Space></List.Item>} /></div> : null}</>}</section> : null}
    <Modal title={t('payments.rejectRefund', { defaultValue: 'Reject refund' })} open={Boolean(rejectRefundId)} onCancel={() => { setRejectRefundId(undefined); rejectForm.resetFields(); }} onOk={() => rejectForm.submit()} okButtonProps={{ danger: true, loading: rejectRefund.isPending }}><Form form={rejectForm} layout="vertical" onFinish={(values) => rejectRefund.mutate(values)}><Form.Item name="reason" label={t('payments.rejectionReason', { defaultValue: 'Rejection reason' })} rules={[{ required: true, min: 2 }]}><Input.TextArea rows={4} /></Form.Item></Form></Modal>
  </div>;
}
