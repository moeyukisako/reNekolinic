import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button, Form, Input, InputNumber, Modal, Select, Space } from 'antd';
import { Plus, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useNotifications } from '../../stores';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';

type FormValues = { prescription_no: string; usage_summary?: string; items: { drug_id: string; quantity_min_unit: number; usage?: string }[] };
type InventoryRow = { drug_id: string; available_quantity_min: number; reserved_quantity_min?: number; sellable_quantity_min?: number; expire_date: string };
type DrugRow = { id: string; product_name?: string | null; generic_name: string; specification: string; pinyin_code?: string | null; barcode?: string | null };
type PrescriptionDraft = { id: string; prescription_no: string; usage_summary?: string | null; items?: Array<{ drug_id: string; quantity_min_unit: number; usage?: string | null }> };

type Props = { patientId: string; patientName?: string; medicalRecordId?: string; prescription?: PrescriptionDraft; open: boolean; onClose: () => void; onCreated: (id: string) => void };

export function PrescriptionCreateModal({ patientId, patientName, medicalRecordId, prescription, open, onClose, onCreated }: Props) {
  const { t } = useTranslation();
  const [form] = Form.useForm<FormValues>();
  const [drugSearch, setDrugSearch] = useState('');
  const watchedItems = Form.useWatch('items', form) || [];
  const notify = useNotifications((state) => state.push);
  const drugs = useQuery<{ items: DrugRow[] }>({ queryKey: ['drugs', 'prescription-select', drugSearch], queryFn: async () => (await api.get('/inventory/drugs', { params: { search: drugSearch || undefined, page_size: 50 } })).data, enabled: open });
  const inventory = useQuery<{ items: InventoryRow[] }>({ queryKey: ['inventory-overview', 'prescription-select'], queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data, enabled: open });
  const stockByDrug = useMemo(() => (inventory.data?.items || []).reduce((map, row) => {
    const expiry = new Date(`${row.expire_date}T23:59:59`);
    if (Number.isNaN(expiry.getTime()) || expiry < new Date()) return map;
    const sellable = Number(row.sellable_quantity_min ?? Math.max(Number(row.available_quantity_min || 0) - Number(row.reserved_quantity_min || 0), 0));
    return map.set(row.drug_id, (map.get(row.drug_id) || 0) + Math.max(sellable, 0));
  }, new Map<string, number>()), [inventory.data]);
  const editing = Boolean(prescription?.id);
  const save = useMutation<{ id: string; prescription_no: string }, Error, FormValues>({
    mutationFn: async (values) => editing && prescription ? (await api.patch(`/prescriptions/${prescription.id}`, { items: values.items, usage_summary: values.usage_summary, metadata: {} })).data : (await api.post('/prescriptions', { ...values, patient_id: patientId, medical_record_id: medicalRecordId, metadata: {} })).data,
    onSuccess: (saved) => { notify({ title: t(editing ? 'prescriptions.updated' : 'prescriptions.created'), message: saved.prescription_no, level: 'success' }); form.resetFields(); onClose(); onCreated(saved.id); },
    onError: () => notify({ title: t(editing ? 'prescriptions.updateFailed' : 'prescriptions.createFailed'), message: t('prescriptions.saveFailedDetail'), level: 'error' }),
  });
  const handleFinish = (values: FormValues) => {
    const drugIds = values.items.map((item) => item.drug_id).filter(Boolean);
    if (new Set(drugIds).size !== drugIds.length) { notify({ title: t('prescriptions.duplicateDrug', { defaultValue: 'Duplicate drug' }), message: t('prescriptions.duplicateDrugDetail', { defaultValue: 'Select each drug only once and adjust its quantity in the same row.' }), level: 'error' }); return; }
    const insufficient = values.items.find((item) => Number(item.quantity_min_unit) > (stockByDrug.get(item.drug_id) || 0));
    if (insufficient) { notify({ title: t('prescriptions.insufficient'), message: t('prescriptions.insufficientDetail'), level: 'error' }); return; }
    save.mutate(values);
  };
  useEffect(() => { if (!open) return; setDrugSearch(''); if (editing && prescription) form.setFieldsValue({ prescription_no: prescription.prescription_no, usage_summary: prescription.usage_summary || undefined, items: (prescription.items || []).map((item) => ({ ...item, usage: item.usage || undefined })) }); else form.setFieldsValue({ prescription_no: `RX-${Date.now()}`, items: [{ quantity_min_unit: 1 }] }); }, [editing, form, open, prescription]);
  return <Modal title={t(editing ? 'prescriptions.editTitle' : 'prescriptions.createTitle', { name: patientName || t('prescriptions.currentPatient') })} width={720} open={open} onCancel={onClose} onOk={() => form.submit()} okButtonProps={{ disabled: save.isPending }}>
    <Form form={form} layout="vertical" onFinish={handleFinish}><Form.Item name="prescription_no" label={t('prescriptions.number')} rules={[{ required: true }]}><Input disabled={editing} /></Form.Item>
      <Form.List name="items" rules={[{ validator: async (_, values) => { if (!values?.length) throw new Error(t('prescriptions.atLeastOneDrug')); } }]}>{(fields, { add, remove }, { errors }) => <><div className="form-list-heading"><strong>{t('prescriptions.drugItems')}</strong><Button type="dashed" icon={<Plus size={15} />} onClick={() => add({ quantity_min_unit: 1 })}>{t('prescriptions.addDrug')}</Button></div>{fields.map((field) => <Space key={field.key} align="start" className="prescription-line"><Form.Item {...field} name={[field.name, 'drug_id']} rules={[{ required: true, message: t('prescriptions.selectDrugRequired') }]}><Select showSearch filterOption={false} onSearch={setDrugSearch} placeholder={t('prescriptions.selectDrug')} style={{ width: 260 }} options={(drugs.data?.items || []).map((item) => { const available = stockByDrug.get(item.id) || 0; const usedElsewhere = watchedItems.some((row, index) => index !== field.name && row?.drug_id === item.id); return { value: item.id, disabled: available <= 0 || usedElsewhere, label: `${item.product_name || item.generic_name} · ${item.generic_name} · ${item.pinyin_code || ''} · ${item.specification} · ${t('prescriptions.stockAvailable', { count: available })}` }; })} /></Form.Item><Form.Item noStyle shouldUpdate={(previous, current) => previous.items?.[field.name]?.drug_id !== current.items?.[field.name]?.drug_id}>{({ getFieldValue }) => { const drugId = getFieldValue(['items', field.name, 'drug_id']) as string | undefined; const available = stockByDrug.get(drugId || '') || 0; return <Form.Item {...field} name={[field.name, 'quantity_min_unit']} rules={[{ required: true, message: t('prescriptions.quantityRequired') }]} extra={t('prescriptions.availableStock', { count: available })}><InputNumber min={1} max={available > 0 ? available : 1} disabled={!drugId} placeholder={t('prescriptions.quantity')} /></Form.Item>; }}</Form.Item><Form.Item {...field} name={[field.name, 'usage']}><Input placeholder={t('prescriptions.usage')} style={{ width: 220 }} /></Form.Item><Button type="text" danger aria-label={t('common.cancel')} icon={<Trash2 size={16} />} onClick={() => remove(field.name)} /></Space>)}<Form.ErrorList errors={errors} /></>}</Form.List>
      <Form.Item name="usage_summary" label={t('prescriptions.usageSummary')}><Input.TextArea rows={3} /></Form.Item>
    </Form>
  </Modal>;
}
