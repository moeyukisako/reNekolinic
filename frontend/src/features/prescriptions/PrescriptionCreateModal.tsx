import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button, Form, Input, InputNumber, Modal, Select, Space, Tag, Typography } from 'antd';
import { Copy, Droplets, Plus, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useNotifications } from '../../stores';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { FREQUENCY_CODES, expectedQuantity, frequencyLabel, routeLabel, routeOptionsFor } from './groups';
import type { DrugInjectionRole, PrescriptionGroupType, PrescriptionItemRole } from './groups';

type ItemValue = { drug_id: string; dose_per_admin?: number; quantity_min_unit: number; usage?: string; role?: PrescriptionItemRole };
type GroupValue = { group_type: PrescriptionGroupType; route?: string; frequency?: string; days: number; drip_rate?: number; group_note?: string; items: ItemValue[] };
type FormValues = { prescription_no: string; usage_summary?: string; groups: GroupValue[] };
type InventoryRow = { drug_id: string; available_quantity_min: number; reserved_quantity_min?: number; sellable_quantity_min?: number; expire_date: string };
type DrugRow = { id: string; product_name?: string | null; generic_name: string; specification: string; dosage_form?: string | null; min_unit?: string | null; pinyin_code?: string | null; barcode?: string | null; injection_role?: DrugInjectionRole | null };
type PrescriptionDraft = {
  id: string;
  prescription_no: string;
  usage_summary?: string | null;
  groups?: Array<{ id: string; group_type: PrescriptionGroupType; route?: string | null; frequency?: string | null; days: number; drip_rate?: number | null; group_note?: string | null; items?: Array<{ drug_id: string; quantity_min_unit: number; dose_per_admin?: number | null; usage?: string | null; role?: PrescriptionItemRole | null }> }>;
  items?: Array<{ drug_id: string; quantity_min_unit: number; usage?: string | null; group_id?: string | null }>;
};

type Props = { patientId: string; patientName?: string; medicalRecordId?: string; prescription?: PrescriptionDraft; open: boolean; onClose: () => void; onCreated: (id: string) => void };

const SINGLE_GROUP: GroupValue = { group_type: 'SINGLE', days: 1, frequency: 'TID', route: 'PO', items: [{ drug_id: '', quantity_min_unit: 1, role: 'SINGLE' }] };
const INFUSION_GROUP: GroupValue = { group_type: 'INFUSION', days: 1, frequency: 'QD', route: 'IV_DRIP', items: [{ drug_id: '', quantity_min_unit: 1, role: 'SOLVENT' }] };

function cloneGroup(group: GroupValue): GroupValue {
  return { ...group, items: (group.items || []).map((item) => ({ ...item })) };
}

/**
 * Which drugs may fill a slot, from the catalogue's declared injection_role.
 * A solvent slot takes only carriers; an additive slot takes only injectables
 * (a carrier can also be the sole content of a bottle, so it stays eligible);
 * a single-drug line takes anything.
 */
function fitsRole(drug: DrugRow, role: PrescriptionItemRole): boolean {
  const injectionRole = drug.injection_role || 'NONE';
  if (role === 'SOLVENT') return injectionRole === 'SOLVENT';
  if (role === 'ADDITIVE') return injectionRole !== 'NONE';
  return true;
}

function drugLabel(drug: DrugRow, available: number, t: (key: string, options?: Record<string, unknown>) => string): string {
  return `${drug.product_name || drug.generic_name} · ${drug.generic_name} · ${drug.specification} · ${t('prescriptions.stockAvailable', { count: available })}`;
}

export function PrescriptionCreateModal({ patientId, patientName, medicalRecordId, prescription, open, onClose, onCreated }: Props) {
  const { t } = useTranslation();
  const [form] = Form.useForm<FormValues>();
  const [drugSearch, setDrugSearch] = useState('');
  const watchedGroups = (Form.useWatch('groups', form) || []) as GroupValue[];
  const notify = useNotifications((state) => state.push);
  const drugs = useQuery<{ items: DrugRow[] }>({ queryKey: ['drugs', 'prescription-select', drugSearch], queryFn: async () => (await api.get('/inventory/drugs', { params: { search: drugSearch || undefined, page_size: 50 } })).data, enabled: open });
  const inventory = useQuery<{ items: InventoryRow[] }>({ queryKey: ['inventory-overview', 'prescription-select'], queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data, enabled: open });
  const stockByDrug = useMemo(() => (inventory.data?.items || []).reduce((map, row) => {
    const expiry = new Date(`${row.expire_date}T23:59:59`);
    if (Number.isNaN(expiry.getTime()) || expiry < new Date()) return map;
    const sellable = Number(row.sellable_quantity_min ?? Math.max(Number(row.available_quantity_min || 0) - Number(row.reserved_quantity_min || 0), 0));
    return map.set(row.drug_id, (map.get(row.drug_id) || 0) + Math.max(sellable, 0));
  }, new Map<string, number>()), [inventory.data]);
  const drugById = useMemo(() => new Map((drugs.data?.items || []).map((item) => [item.id, item])), [drugs.data]);
  const editing = Boolean(prescription?.id);
  const save = useMutation<{ id: string; prescription_no: string }, Error, FormValues>({
    mutationFn: async (values) => {
      const groups = values.groups.map((group) => ({
        group_type: group.group_type,
        route: group.route || null,
        frequency: group.frequency || null,
        days: group.days || 1,
        drip_rate: group.group_type === 'INFUSION' ? group.drip_rate || null : null,
        group_note: group.group_note || null,
        items: group.items.map((item, index) => ({
          drug_id: item.drug_id,
          quantity_min_unit: item.quantity_min_unit,
          dose_per_admin: item.dose_per_admin || null,
          usage: item.usage || null,
          role: group.group_type === 'INFUSION' ? (index === 0 ? 'SOLVENT' : 'ADDITIVE') : 'SINGLE',
        })),
      }));
      return editing && prescription
        ? (await api.patch(`/prescriptions/${prescription.id}`, { groups, usage_summary: values.usage_summary, metadata: {} })).data
        : (await api.post('/prescriptions', { prescription_no: values.prescription_no, groups, usage_summary: values.usage_summary, patient_id: patientId, medical_record_id: medicalRecordId, metadata: {} })).data;
    },
    onSuccess: (saved) => { notify({ title: t(editing ? 'prescriptions.updated' : 'prescriptions.created'), message: saved.prescription_no, level: 'success' }); form.resetFields(); onClose(); onCreated(saved.id); },
    onError: () => notify({ title: t(editing ? 'prescriptions.updateFailed' : 'prescriptions.createFailed'), message: t('prescriptions.saveFailedDetail'), level: 'error' }),
  });
  const handleFinish = (values: FormValues) => {
    // Form.List's own validator renders into Form.ErrorList, which is easy to
    // miss at the bottom of a long modal, so an empty order also raises a toast.
    if (!values.groups?.length) { notify({ title: t('prescriptions.groupsRequired'), message: t('prescriptions.groupsRequiredDetail'), level: 'error' }); return; }
    const emptyGroup = values.groups.some((group) => !group.items?.length || group.items.every((item) => !item?.drug_id));
    if (emptyGroup) { notify({ title: t('prescriptions.groupsRequired'), message: t('prescriptions.emptyGroupDetail'), level: 'error' }); return; }
    const singleDrugIds = values.groups.filter((group) => group.group_type === 'SINGLE').flatMap((group) => group.items.map((item) => item.drug_id)).filter(Boolean);
    if (new Set(singleDrugIds).size !== singleDrugIds.length) { notify({ title: t('prescriptions.duplicateDrug'), message: t('prescriptions.duplicateDrugDetail'), level: 'error' }); return; }
    const duplicateInsideGroup = values.groups.some((group) => { const ids = group.items.map((item) => item.drug_id).filter(Boolean); return new Set(ids).size !== ids.length; });
    if (duplicateInsideGroup) { notify({ title: t('prescriptions.duplicateDrug'), message: t('prescriptions.duplicateDrugDetail'), level: 'error' }); return; }
    const required = new Map<string, number>();
    values.groups.forEach((group) => group.items.forEach((item) => { if (item.drug_id) required.set(item.drug_id, (required.get(item.drug_id) || 0) + Number(item.quantity_min_unit || 0)); }));
    const insufficient = Array.from(required.entries()).find(([drugId, quantity]) => quantity > (stockByDrug.get(drugId) || 0));
    if (insufficient) { notify({ title: t('prescriptions.insufficient'), message: t('prescriptions.insufficientDetail'), level: 'error' }); return; }
    save.mutate(values);
  };
  useEffect(() => {
    if (!open) return;
    setDrugSearch('');
    if (editing && prescription) {
      const existing: GroupValue[] = (prescription.groups || []).map((group) => ({
        group_type: group.group_type,
        route: group.route || undefined,
        frequency: group.frequency || undefined,
        days: group.days || 1,
        drip_rate: group.drip_rate || undefined,
        group_note: group.group_note || undefined,
        items: (group.items || []).map((item) => ({ drug_id: item.drug_id, quantity_min_unit: item.quantity_min_unit, dose_per_admin: item.dose_per_admin || undefined, usage: item.usage || undefined, role: item.role || undefined })),
      }));
      // Orders created before grouping existed only carry a flat item list.
      const legacy: GroupValue[] = existing.length ? [] : (prescription.items || []).map((item) => ({ ...cloneGroup(SINGLE_GROUP), items: [{ drug_id: item.drug_id, quantity_min_unit: item.quantity_min_unit, usage: item.usage || undefined, role: 'SINGLE' as PrescriptionItemRole }] }));
      form.setFieldsValue({ prescription_no: prescription.prescription_no, usage_summary: prescription.usage_summary || undefined, groups: existing.length ? existing : legacy });
    } else {
      form.setFieldsValue({ prescription_no: `RX-${Date.now()}`, usage_summary: undefined, groups: [cloneGroup(SINGLE_GROUP)] });
    }
  }, [editing, form, open, prescription]);
  const recalculate = (groupIndex: number) => {
    const group = (form.getFieldValue(['groups', groupIndex]) || {}) as GroupValue;
    (group.items || []).forEach((item, itemIndex) => {
      if (!item?.dose_per_admin) return;
      form.setFieldValue(['groups', groupIndex, 'items', itemIndex, 'quantity_min_unit'], expectedQuantity(item.dose_per_admin, group.frequency, group.days));
    });
  };
  const optionsFor = (groupIndex: number, itemIndex: number, role: PrescriptionItemRole) => {
    const currentGroup = watchedGroups[groupIndex];
    const usedInGroup = (currentGroup?.items || []).filter((_, index) => index !== itemIndex).map((item) => item?.drug_id).filter(Boolean);
    const usedInOtherSingles = watchedGroups.flatMap((group, index) => index !== groupIndex && group?.group_type === 'SINGLE' ? (group.items || []).map((item) => item?.drug_id) : []).filter(Boolean);
    return (drugs.data?.items || [])
      .filter((drug) => fitsRole(drug, role))
      .map((drug) => {
        const available = stockByDrug.get(drug.id) || 0;
        const blocked = usedInGroup.includes(drug.id) || (role === 'SINGLE' && usedInOtherSingles.includes(drug.id));
        return { value: drug.id, disabled: available <= 0 || blocked, label: drugLabel(drug, available, t) };
      });
  };
  const minUnitOf = (drugId?: string) => drugById.get(drugId || '')?.min_unit || '';
  /** Keep the route legal: picking an ampoule on a PO line must not leave PO set. */
  const onDrugPicked = (groupIndex: number, itemIndex: number, drugId: string) => {
    if (itemIndex !== 0) return;
    const group = (form.getFieldValue(['groups', groupIndex]) || {}) as GroupValue;
    if (group.group_type === 'INFUSION') return;
    const allowed = routeOptionsFor('SINGLE', drugById.get(drugId)?.injection_role);
    if (!group.route || !allowed.includes(group.route)) form.setFieldValue(['groups', groupIndex, 'route'], allowed[0]);
  };
  const renderSchedule = (groupName: number, groupIndex: number, infusion: boolean) => {
    // A single-drug line takes its route set from the drug itself, so an oral
    // tablet never offers IV and an ampoule never offers 口服 / 外用.
    const leadDrugId = watchedGroups[groupIndex]?.items?.[0]?.drug_id;
    const routeCodes = routeOptionsFor(infusion ? 'INFUSION' : 'SINGLE', drugById.get(leadDrugId || '')?.injection_role);
    return <div className="prescription-group-schedule">
    <Form.Item name={[groupName, 'route']} label={t('prescriptions.routeField')}><Select style={{ width: 130 }} options={routeCodes.map((code) => ({ value: code, label: routeLabel(code) }))} /></Form.Item>
    <Form.Item name={[groupName, 'frequency']} label={t('prescriptions.frequencyField')}><Select style={{ width: 130 }} onChange={() => recalculate(groupIndex)} options={FREQUENCY_CODES.map((code) => ({ value: code, label: `${code} · ${frequencyLabel(code)}` }))} /></Form.Item>
    <Form.Item name={[groupName, 'days']} label={t('prescriptions.days')} rules={[{ required: true }]}><InputNumber min={1} max={90} style={{ width: 90 }} onChange={() => recalculate(groupIndex)} /></Form.Item>
    {infusion ? <Form.Item name={[groupName, 'drip_rate']} label={t('prescriptions.dripRate')}><InputNumber min={1} max={999} style={{ width: 100 }} /></Form.Item> : null}
    <Form.Item name={[groupName, 'group_note']} label={t('prescriptions.groupNote')} className="prescription-group-note"><Input allowClear /></Form.Item>
  </div>;
  };
  const renderGroupBody = (groupName: number, groupIndex: number, infusion: boolean) => <>
    {renderSchedule(groupName, groupIndex, infusion)}
    <Form.List name={[groupName, 'items']}>{(itemFields, { add: addItem, remove: removeItem }) => <>
      {itemFields.map((itemField, itemIndex) => {
        const role: PrescriptionItemRole = infusion ? (itemIndex === 0 ? 'SOLVENT' : 'ADDITIVE') : 'SINGLE';
        const drugId = watchedGroups[groupIndex]?.items?.[itemIndex]?.drug_id;
        const available = stockByDrug.get(drugId || '') || 0;
        return <Space key={itemField.key} align="start" className={`prescription-line ${role === 'ADDITIVE' ? 'is-additive' : ''}`}>
          {infusion ? <Tag className="prescription-role-tag" color={role === 'SOLVENT' ? 'geekblue' : 'cyan'}>{t(role === 'SOLVENT' ? 'prescriptions.solvent' : 'prescriptions.additive')}</Tag> : null}
          <Form.Item name={[itemField.name, 'drug_id']} rules={[{ required: true, message: t('prescriptions.selectDrugRequired') }]}>
            <Select showSearch filterOption={false} onSearch={setDrugSearch} onChange={(value: string) => onDrugPicked(groupIndex, itemIndex, value)} placeholder={t(role === 'SOLVENT' ? 'prescriptions.selectSolvent' : role === 'ADDITIVE' ? 'prescriptions.selectAdditive' : 'prescriptions.selectDrug')} style={{ width: 250 }} options={optionsFor(groupIndex, itemIndex, role)} />
          </Form.Item>
          <Form.Item name={[itemField.name, 'dose_per_admin']} tooltip={t('prescriptions.dosePerAdmin')}>
            <InputNumber min={1} disabled={!drugId} placeholder={t('prescriptions.dosePerAdmin')} style={{ width: 120 }} addonAfter={minUnitOf(drugId) || undefined} onChange={() => recalculate(groupIndex)} />
          </Form.Item>
          <Form.Item name={[itemField.name, 'quantity_min_unit']} rules={[{ required: true, message: t('prescriptions.quantityRequired') }]} extra={t('prescriptions.availableStock', { count: available })}>
            <InputNumber min={1} max={available > 0 ? available : 1} disabled={!drugId} placeholder={t('prescriptions.quantity')} style={{ width: 120 }} addonAfter={minUnitOf(drugId) || undefined} onChange={() => form.setFieldValue(['groups', groupIndex, 'items', itemIndex, 'dose_per_admin'], undefined)} />
          </Form.Item>
          {infusion ? null : <Form.Item name={[itemField.name, 'usage']}><Input placeholder={t('prescriptions.usage')} style={{ width: 180 }} /></Form.Item>}
          {itemIndex === 0 ? null : <Button type="text" danger aria-label={t('common.cancel')} icon={<Trash2 size={16} />} onClick={() => removeItem(itemField.name)} />}
        </Space>;
      })}
      {infusion ? <Button type="link" size="small" icon={<Plus size={14} />} onClick={() => addItem({ quantity_min_unit: 1, role: 'ADDITIVE' })}>{t('prescriptions.addAdditive')}</Button> : null}
    </>}</Form.List>
  </>;
  // form.submit() swallows failures silently: the Form.List rule rejects and
  // onFinish never runs, so an empty order looked like a dead OK button.
  // Validating here lets us scroll to the field AND surface a toast.
  const handleOk = async () => {
    try {
      handleFinish(await form.validateFields());
    } catch {
      if (!(form.getFieldValue('groups') || []).length) notify({ title: t('prescriptions.groupsRequired'), message: t('prescriptions.groupsRequiredDetail'), level: 'error' });
      else notify({ title: t('prescriptions.incompleteForm'), message: t('prescriptions.incompleteFormDetail'), level: 'error' });
      // Only registered leaf fields are scrollable; an empty list has none.
      try { form.scrollToField(['groups'], { behavior: 'smooth', block: 'center' }); } catch { /* nothing to scroll to */ }
    }
  };
  return <Modal title={t(editing ? 'prescriptions.editTitle' : 'prescriptions.createTitle', { name: patientName || t('prescriptions.currentPatient') })} width={860} open={open} onCancel={onClose} onOk={handleOk} okButtonProps={{ disabled: save.isPending }}>
    <Form form={form} layout="vertical" onFinish={handleFinish}>
      <Form.Item name="prescription_no" label={t('prescriptions.number')} rules={[{ required: true }]}><Input disabled={editing} /></Form.Item>
      <Form.List name="groups" rules={[{ validator: async (_, values) => { if (!values?.length) throw new Error(t('prescriptions.groupsRequired')); } }]}>{(groupFields, { add, remove }, { errors }) => <>
        <div className="form-list-heading">
          <strong>{t('prescriptions.drugItems')}</strong>
          <Space>
            <Button type="dashed" icon={<Plus size={15} />} onClick={() => add(cloneGroup(SINGLE_GROUP))}>{t('prescriptions.addDrug')}</Button>
            <Button type="dashed" icon={<Droplets size={15} />} onClick={() => add(cloneGroup(INFUSION_GROUP))}>{t('prescriptions.addInfusionGroup')}</Button>
          </Space>
        </div>
        {groupFields.map((groupField, groupIndex) => {
          const group = watchedGroups[groupIndex];
          const infusion = group?.group_type === 'INFUSION';
          return <section className={`prescription-group ${infusion ? 'is-infusion' : ''}`} key={groupField.key}>
            <header className="prescription-group-header">
              <Space size={6}>
                <Tag color={infusion ? 'blue' : 'default'}>{t('prescriptions.groupNo', { no: groupIndex + 1 })}</Tag>
                <Typography.Text type="secondary">{infusion ? t('prescriptions.groupTypeInfusion') : t('prescriptions.groupTypeSingle')}</Typography.Text>
              </Space>
              <Space size={4}>
                <Button type="text" size="small" icon={<Copy size={15} />} onClick={() => add(cloneGroup(form.getFieldValue(['groups', groupIndex]) as GroupValue))}>{t('prescriptions.duplicateGroup')}</Button>
                <Button type="text" size="small" danger icon={<Trash2 size={15} />} aria-label={t('prescriptions.removeGroup')} onClick={() => remove(groupField.name)} />
              </Space>
            </header>
            {renderGroupBody(groupField.name, groupIndex, infusion)}
          </section>;
        })}
        <Form.ErrorList errors={errors} />
      </>}</Form.List>
      <Form.Item name="usage_summary" label={t('prescriptions.usageSummary')}><Input.TextArea rows={3} /></Form.Item>
    </Form>
  </Modal>;
}
