import { useCallback, useEffect, useMemo, useState } from 'react';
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

function drugLabel(drug: DrugRow, available: number, t: (key: string, options?: Record<string, unknown>) => string): string {
  return `${drug.product_name || drug.generic_name} · ${drug.generic_name} · ${drug.specification} · ${t('prescriptions.stockAvailable', { count: available })}`;
}

/** The role filter the API applies for a slot. A single-drug line takes anything. */
function roleFilterOf(role: PrescriptionItemRole): string | undefined {
  return role === 'SINGLE' ? undefined : role;
}

const NO_DRUGS: DrugRow[] = [];

type DrugPickerProps = {
  role: PrescriptionItemRole;
  value?: string;
  onChange?: (value: string | undefined) => void;
  placeholder: string;
  /** Drugs already on the order that this slot may not repeat. */
  blockedIds: string[];
  stockByDrug: Map<string, number>;
  /** Lets the parent resolve min_unit and injection_role for any drug seen here. */
  onLoaded: (drugs: DrugRow[]) => void;
};

/**
 * One drug slot's select. Each slot owns its own query, so typing in one line no
 * longer swaps out the options under every other line — the previous shared search
 * state made a picked drug vanish from its own dropdown as soon as a sibling was
 * searched, which is why a chosen drug could not be cleared or replaced.
 *
 * The role filter is applied by the API, so a solvent slot lists carriers without
 * the operator having to search for one first.
 */
function DrugPicker({ role, value, onChange, placeholder, blockedIds, stockByDrug, onLoaded }: DrugPickerProps) {
  const { t } = useTranslation();
  const [search, setSearch] = useState('');
  const roleFilter = roleFilterOf(role);
  const drugs = useQuery<{ items: DrugRow[] }>({
    queryKey: ['drugs', 'prescription-slot', roleFilter ?? 'ANY', search],
    queryFn: async () => (await api.get('/inventory/drugs', { params: { search: search || undefined, injection_role: roleFilter, page_size: 50 } })).data,
    // Options are re-read as the operator types, so holding the previous page keeps
    // the list from flashing empty between keystrokes.
    placeholderData: (previous) => previous,
  });
  // A shared empty array, so an unresolved query does not hand the effect below a
  // fresh identity on every render.
  const rows = drugs.data?.items || NO_DRUGS;
  useEffect(() => { if (rows.length) onLoaded(rows); }, [rows, onLoaded]);
  // The selected drug may not be in the current page of results — it was picked
  // under a different search. Without this the select renders a bare UUID and the
  // clear affordance is the only way back out.
  const selected = useQuery<DrugRow>({
    queryKey: ['drug', value],
    queryFn: async () => (await api.get(`/inventory/drugs/${value}`)).data,
    enabled: Boolean(value) && !rows.some((row) => row.id === value),
  });
  useEffect(() => { if (selected.data) onLoaded([selected.data]); }, [selected.data, onLoaded]);
  const listed = selected.data && !rows.some((row) => row.id === selected.data?.id) ? [selected.data, ...rows] : rows;
  const options = listed.map((drug) => {
    const available = stockByDrug.get(drug.id) || 0;
    return {
      value: drug.id,
      // The current value is never disabled: an out-of-stock drug already on the
      // order must stay selectable, or the field cannot round-trip.
      disabled: drug.id !== value && (available <= 0 || blockedIds.includes(drug.id)),
      label: drugLabel(drug, available, t),
    };
  });
  return (
    <Select
      showSearch
      allowClear
      filterOption={false}
      value={value}
      onChange={(next: string | undefined) => onChange?.(next ?? undefined)}
      onSearch={setSearch}
      // Reset to the unfiltered list once the dropdown closes, so reopening the
      // slot does not show the leftovers of the last search.
      onDropdownVisibleChange={(open) => { if (!open) setSearch(''); }}
      loading={drugs.isFetching}
      notFoundContent={drugs.isFetching ? t('common.loading') : t('prescriptions.noDrugMatch')}
      placeholder={placeholder}
      style={{ width: 250 }}
      options={options}
    />
  );
}

export function PrescriptionCreateModal({ patientId, patientName, medicalRecordId, prescription, open, onClose, onCreated }: Props) {
  const { t } = useTranslation();
  const [form] = Form.useForm<FormValues>();
  const watchedGroups = (Form.useWatch('groups', form) || []) as GroupValue[];
  const notify = useNotifications((state) => state.push);
  // Every drug any slot has loaded, so min_unit and route eligibility can be
  // resolved for a drug regardless of which slot's search surfaced it.
  const [seenDrugs, setSeenDrugs] = useState<Map<string, DrugRow>>(new Map());
  const rememberDrugs = useCallback((rows: DrugRow[]) => {
    setSeenDrugs((previous) => {
      const unseen = rows.filter((row) => previous.get(row.id) !== row);
      if (!unseen.length) return previous;
      const next = new Map(previous);
      unseen.forEach((row) => next.set(row.id, row));
      return next;
    });
  }, []);
  const inventory = useQuery<{ items: InventoryRow[] }>({ queryKey: ['inventory-overview', 'prescription-select'], queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data, enabled: open });
  const stockByDrug = useMemo(() => (inventory.data?.items || []).reduce((map, row) => {
    const expiry = new Date(`${row.expire_date}T23:59:59`);
    if (Number.isNaN(expiry.getTime()) || expiry < new Date()) return map;
    const sellable = Number(row.sellable_quantity_min ?? Math.max(Number(row.available_quantity_min || 0) - Number(row.reserved_quantity_min || 0), 0));
    return map.set(row.drug_id, (map.get(row.drug_id) || 0) + Math.max(sellable, 0));
  }, new Map<string, number>()), [inventory.data]);
  const drugById = seenDrugs;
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
  /** Drugs a slot may not repeat: another line in the same group, or the same drug
   *  standing alone in a second single-drug group. */
  const blockedIdsFor = (groupIndex: number, itemIndex: number, role: PrescriptionItemRole): string[] => {
    const usedInGroup = (watchedGroups[groupIndex]?.items || []).filter((_, index) => index !== itemIndex).map((item) => item?.drug_id);
    const usedInOtherSingles = role === 'SINGLE'
      ? watchedGroups.flatMap((group, index) => index !== groupIndex && group?.group_type === 'SINGLE' ? (group.items || []).map((item) => item?.drug_id) : [])
      : [];
    return [...usedInGroup, ...usedInOtherSingles].filter((id): id is string => Boolean(id));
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
            <DrugPicker
              role={role}
              placeholder={t(role === 'SOLVENT' ? 'prescriptions.selectSolvent' : role === 'ADDITIVE' ? 'prescriptions.selectAdditive' : 'prescriptions.selectDrug')}
              blockedIds={blockedIdsFor(groupIndex, itemIndex, role)}
              stockByDrug={stockByDrug}
              onLoaded={rememberDrugs}
              // Form.Item chains this after its own value update, so drug_id is
              // already stored by the time this runs.
              onChange={(value) => {
                // Clearing the drug invalidates the dose and quantity derived from it.
                if (!value) {
                  form.setFieldValue(['groups', groupIndex, 'items', itemIndex, 'dose_per_admin'], undefined);
                  form.setFieldValue(['groups', groupIndex, 'items', itemIndex, 'quantity_min_unit'], 1);
                } else {
                  onDrugPicked(groupIndex, itemIndex, value);
                }
              }}
            />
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
