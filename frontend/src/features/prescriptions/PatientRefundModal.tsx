import { useEffect, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button, Form, Input, InputNumber, List, Modal, Select, Tag, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { formatDate, formatMoney } from '../../shared/format';
import { useNotifications } from '../../stores';

type BatchAllocation = {
  batch_id: string;
  batch_number: string;
  expire_date: string;
  quantity_min_unit: number;
  allocation_type: string;
};

export type RefundPrescriptionItem = {
  id: string;
  snapshot_name: string;
  snapshot_specification?: string | null;
  snapshot_unit_price: number;
  quantity_min_unit: number;
  batch_allocations?: BatchAllocation[];
};

type ReturnFormValues = {
  reason: string;
  items: Array<{
    prescription_item_id: string;
    quantity_to_return?: number;
    action: 'RESTOCK' | 'DISPOSE';
  }>;
};

type Props = {
  open: boolean;
  prescriptionId: string;
  items: RefundPrescriptionItem[];
  preDispense: boolean;
  openAmount?: number;
  onClose: () => void;
  onSuccess: () => void;
  basePath?: string;
};

type PreviousReturn = { status: string; items?: Array<{ prescription_item_id: string; quantity_min_unit: number }> };

export function PatientRefundModal({ open, prescriptionId, items, preDispense, openAmount, onClose, onSuccess, basePath = '/prescriptions' }: Props) {
  const { t } = useTranslation();
  const [form] = Form.useForm<ReturnFormValues>();
  const notify = useNotifications((state) => state.push);
  const previousReturns = useQuery<{ items: PreviousReturn[] }>({
    queryKey: ['prescription-returns', prescriptionId],
    queryFn: async () => ({ items: await api.get(`${basePath}/${prescriptionId}/returns`).then((response) => response.data) }),
    enabled: open && Boolean(prescriptionId) && !preDispense,
  });
  const returnedByItem = useMemo(() => {
    const totals = new Map<string, number>();
    for (const returnOrder of previousReturns.data?.items || []) {
      if (returnOrder.status !== 'COMPLETED') continue;
      for (const item of returnOrder.items || []) totals.set(item.prescription_item_id, (totals.get(item.prescription_item_id) || 0) + Number(item.quantity_min_unit));
    }
    return totals;
  }, [previousReturns.data]);
  const watchedItems = Form.useWatch('items', form) || [];
  const calculatedRefund = useMemo(() => watchedItems.reduce((total, row, index) => total + Number(row?.quantity_to_return || 0) * Number(items[index]?.snapshot_unit_price || 0), 0), [items, watchedItems]);

  useEffect(() => {
    if (!open) return;
    form.setFieldsValue({
      reason: '',
      items: items.map((item) => ({ prescription_item_id: item.id, quantity_to_return: undefined, action: 'RESTOCK' })),
    });
  }, [form, items, open]);

  const refund = useMutation({
    mutationFn: async (values: ReturnFormValues) => {
      if (preDispense) {
        return (await api.post(`${basePath}/${prescriptionId}/refunds`, { reason: values.reason })).data;
      }
      const selectedItems = values.items.filter((item) => Number(item.quantity_to_return || 0) > 0).map((item) => ({
        prescription_item_id: item.prescription_item_id,
        quantity_to_return: Number(item.quantity_to_return),
        action: item.action,
      }));
      if (!selectedItems.length) throw new Error(t('prescriptions.returnNoItems'));
      return (await api.post(`${basePath}/${prescriptionId}/returns`, { reason: values.reason, items: selectedItems })).data;
    },
    onSuccess: (data) => {
      notify({ title: t('prescriptions.returned'), message: t('prescriptions.returnedDetail', { refundNo: data.refund_order?.refund_no || data.refund_no || '' }), level: 'success' });
      form.resetFields();
      onClose();
      onSuccess();
    },
    onError: (error: unknown) => {
      const response = (error as { response?: { data?: { error?: { message?: string }; detail?: string } } }).response?.data;
      notify({ title: t('prescriptions.returnFailed'), message: response?.error?.message || response?.detail || (error instanceof Error ? error.message : t('prescriptions.returnFailedDetail')), level: 'error' });
    },
  });

  return (
    <Modal
      title={preDispense ? t('prescriptions.refundBeforeDispenseTitle') : t('prescriptions.returnTitle')}
      open={open}
      width={760}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={preDispense ? t('prescriptions.refundSubmit') : t('prescriptions.returnSubmit')}
      okButtonProps={{ disabled: refund.isPending || (!preDispense && (!previousReturns.isSuccess || previousReturns.isFetching)) }}
    >
      <Form form={form} layout="vertical" onFinish={(values) => refund.mutate(values)}>
        {!preDispense && <Typography.Paragraph type="warning">{t(previousReturns.isError ? 'common.loadFailed' : 'stock.pending')}</Typography.Paragraph>}
        {preDispense ? (
          <>
            <Typography.Paragraph type="warning">{t('prescriptions.refundBeforeDispenseWarning')}</Typography.Paragraph>
          <Typography.Paragraph strong>{t('prescriptions.refundAmount', { amount: formatMoney(openAmount || 0) })}</Typography.Paragraph>
          </>
        ) : (
          <List
          size="small"
          dataSource={items}
          renderItem={(item, index) => {
            const allocations = (item.batch_allocations || []).filter((allocation) => allocation.allocation_type === 'DISPENSED');
            const remainingReturnable = Math.max(Number(item.quantity_min_unit) - Number(returnedByItem.get(item.id) || 0), 0);
            return (
              <List.Item>
                <div style={{ width: '100%' }}>
                  <Typography.Text strong>{item.snapshot_name}</Typography.Text>
                  <Typography.Text type="secondary"> · {item.snapshot_specification || t('common.none')} · {formatMoney(item.snapshot_unit_price)}</Typography.Text>
                  <div className="table-secondary">
                    {allocations.length ? allocations.map((allocation) => <span key={allocation.batch_id}>{allocation.batch_number} · {formatDate(allocation.expire_date)} · {t('prescriptions.minUnitCount', { count: allocation.quantity_min_unit })} </span>) : t('prescriptions.returnNoBatch')}
                  </div>
                  <div className="return-item-fields">
                    <Form.Item name={['items', index, 'prescription_item_id']} hidden><Input /></Form.Item>
                    <Form.Item name={['items', index, 'quantity_to_return']} label={t('prescriptions.returnQuantity')} help={t('prescriptions.returnQuantityHint', { count: remainingReturnable })} rules={[{ type: 'number', min: 0, max: remainingReturnable, message: t('prescriptions.returnQuantityExceeded', { count: remainingReturnable }) }]}>
                      <InputNumber min={0} max={remainingReturnable} disabled={remainingReturnable === 0} style={{ width: 150 }} />
                    </Form.Item>
                    <Form.Item name={['items', index, 'action']} label={t('prescriptions.returnAction')}>
                      <Select style={{ width: 150 }} options={[{ value: 'RESTOCK', label: t('prescriptions.restock') }, { value: 'DISPOSE', label: t('prescriptions.dispose') }]} />
                    </Form.Item>
                  </div>
                </div>
              </List.Item>
            );
          }}
          />
        )}
        <Form.Item name="reason" label={t('prescriptions.returnReason')} rules={[{ required: true, min: 2 }]}>
          <Input.TextArea rows={3} placeholder={t('prescriptions.returnReasonPlaceholder')} />
        </Form.Item>
      </Form>
      {!preDispense ? <Tag>{t('prescriptions.returnAmountPreview', { amount: formatMoney(calculatedRefund) })}</Tag> : null}
    </Modal>
  );
}
