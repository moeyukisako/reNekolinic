import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Col, Form, Input, InputNumber, List, Modal, Row, Select, Space, Tag, Typography, type FormInstance } from 'antd';
import { FilePlus2, Plus, Save, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate } from '../../shared/format';
import { useNotifications } from '../../stores';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';

export type DiagnosisSnapshot = { id?: string; sequence_no?: number; icd_code: string; disease_name?: string; description: string; is_primary?: boolean };
export type MedicalRecordData = {
  id: string;
  patient_id: string;
  chief_complaint: string;
  diagnosis?: string | null;
  diagnoses: DiagnosisSnapshot[];
  height_cm?: number | null;
  weight_kg?: number | null;
  temperature_c?: number | null;
  pulse?: number | null;
  systolic_bp?: number | null;
  diastolic_bp?: number | null;
  current_history?: string | null;
  past_history?: string | null;
  medical_advice?: string | null;
  allergy_history: string;
  details?: { notes?: string };
  created_at: string;
  is_locked: boolean;
  allows_addendum: boolean;
  addenda: Array<{ id: string; author_id: string; author_name?: string | null; content: string; created_at: string }>;
};

type RecordForm = Omit<MedicalRecordData, 'id' | 'patient_id' | 'diagnosis' | 'diagnoses' | 'details' | 'created_at' | 'is_locked' | 'allows_addendum' | 'addenda' | 'medical_advice'> & { diagnoses: DiagnosisSnapshot[]; notes?: string };

function normalizeRecordValues(value: Partial<RecordForm>) {
  return JSON.stringify({
    diagnoses: (value.diagnoses || []).map((diagnosis) => ({ icd_code: diagnosis?.icd_code || '', disease_name: diagnosis?.disease_name || '', description: diagnosis?.description || '' })),
    height_cm: value.height_cm ?? null,
    weight_kg: value.weight_kg ?? null,
    temperature_c: value.temperature_c ?? null,
    pulse: value.pulse ?? null,
    systolic_bp: value.systolic_bp ?? null,
    diastolic_bp: value.diastolic_bp ?? null,
    chief_complaint: value.chief_complaint || '',
    current_history: value.current_history || '',
    past_history: value.past_history || '',
    allergy_history: value.allergy_history || '',
    notes: value.notes || '',
  });
}

type Props = { patientId: string; record?: MedicalRecordData; onSaved: () => void; onCancel?: () => void; onDirtyChange?: (dirty: boolean) => void };

export function MedicalRecordEditor({ patientId, record, onSaved, onCancel: providedOnCancel, onDirtyChange }: Props) {
  const { t } = useTranslation();
  const [form] = Form.useForm<RecordForm>();
  const [addendumOpen, setAddendumOpen] = useState(false);
  const [addendumForm] = Form.useForm<{ content: string }>();
  const [initialSnapshot, setInitialSnapshot] = useState('');
  const autoSaveRef = useRef(false);
  const failedAutoSaveSnapshotRef = useRef<string | undefined>(undefined);
  const notify = useNotifications((state) => state.push);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: async (values: RecordForm) => {
      const payload = { ...values, details: values.notes ? { notes: values.notes } : {}, allergy_history: values.allergy_history || t('patients.knownAllergy') };
      return record ? (await api.patch(`/patients/${patientId}/medical-records/${record.id}`, payload)).data : (await api.post(`/patients/${patientId}/medical-records`, payload)).data;
    },
    onSuccess: () => { const automatic = autoSaveRef.current; autoSaveRef.current = false; failedAutoSaveSnapshotRef.current = undefined; if (!automatic) notify({ title: t('patients.recordSaved', { defaultValue: 'Medical record saved' }), message: t('patients.recordSavedDetail', { defaultValue: 'The medical record has been updated.' }), level: 'success' }); void client.invalidateQueries({ queryKey: ['patient-records', patientId] }); onSaved(); },
    onError: (error: unknown) => { autoSaveRef.current = false; failedAutoSaveSnapshotRef.current = normalizeRecordValues(form.getFieldsValue(true)); const detail = (error as { response?: { data?: { error?: { message?: string } } } }).response?.data?.error?.message; notify({ title: t('patients.recordSaveFailed', { defaultValue: 'Medical record save failed' }), message: detail || t('patients.recordSaveFailedDetail', { defaultValue: 'Check the required fields and diagnosis snapshots.' }), level: 'error' }); },
  });
  const addendum = useMutation({
    mutationFn: async (values: { content: string }) => (await api.post(`/patients/${patientId}/medical-records/${record?.id}/addenda`, values)).data,
    onSuccess: () => { setAddendumOpen(false); addendumForm.resetFields(); void client.invalidateQueries({ queryKey: ['patient-records', patientId] }); notify({ title: t('patients.addendumSaved', { defaultValue: 'Addendum saved' }), message: t('patients.addendumSavedDetail', { defaultValue: 'The correction has been appended to the medical record.' }), level: 'success' }); },
  });
  const watchedValues = Form.useWatch([], form);
  const dirty = useMemo(() => Boolean(initialSnapshot) && normalizeRecordValues(watchedValues || {}) !== initialSnapshot, [initialSnapshot, watchedValues]);
  const onCancel = providedOnCancel ? () => providedOnCancel() : undefined;
  useEffect(() => {
    onDirtyChange?.(dirty);
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('nekolinic:record-dirty', { detail: { patientId, recordId: record?.id || 'new', dirty } }));
  }, [dirty, onDirtyChange, patientId]);
  useEffect(() => () => {
    onDirtyChange?.(false);
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('nekolinic:record-dirty', { detail: { patientId, recordId: record?.id || 'new', dirty: false } }));
  }, [onDirtyChange, patientId, record?.id]);
  useEffect(() => {
    if (!record) {
      form.resetFields();
      form.setFieldsValue({ diagnoses: [{ icd_code: '', disease_name: '', description: '' }], allergy_history: t('patients.knownAllergy') });
      setInitialSnapshot(normalizeRecordValues({ diagnoses: [{ icd_code: '', disease_name: '', description: '' }], allergy_history: t('patients.knownAllergy') }));
    } else {
      form.setFieldsValue({ ...record, diagnoses: record.diagnoses.length ? record.diagnoses : [{ icd_code: '', disease_name: '', description: '' }], notes: record.details?.notes });
      setInitialSnapshot(normalizeRecordValues({ ...record, diagnoses: record.diagnoses.length ? record.diagnoses : [{ icd_code: '', disease_name: '', description: '' }], notes: record.details?.notes }));
    }
    onDirtyChange?.(false);
  }, [form, record, t, onDirtyChange]);
  useEffect(() => {
    if (!record || record.is_locked || !dirty || save.isPending) return;
    if (failedAutoSaveSnapshotRef.current === normalizeRecordValues(form.getFieldsValue(true))) return;
    const timer = window.setTimeout(() => {
      autoSaveRef.current = true;
      form.submit();
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [dirty, form, record, save.isPending]);
  const readerText = (value?: string | number | null) => value === null || value === undefined || value === '' ? t('common.none') : String(value);
  const content = record && record.is_locked ? <>
    <DescriptionsBlock record={record} readerText={readerText} t={t} />
    {record.allows_addendum ? <Space direction="vertical" style={{ width: '100%' }}><Typography.Title level={5}>{t('patients.addenda', { defaultValue: 'Addenda' })}</Typography.Title>{record.addenda.length ? <List size="small" dataSource={record.addenda} renderItem={(item) => <List.Item><List.Item.Meta title={`${t('patients.addendumPrefix', { defaultValue: 'Supplement/correction' })} · ${item.author_name || item.author_id} · ${formatDate(item.created_at)}`} description={item.content} /></List.Item>} /> : <Typography.Text type="secondary">{t('patients.noAddenda', { defaultValue: 'No addenda' })}</Typography.Text>}<Button icon={<FilePlus2 size={15} />} onClick={() => setAddendumOpen(true)}>{t('patients.addAddendum', { defaultValue: 'Add supplement/correction' })}</Button></Space> : null}
  </> : <Form form={form} layout="vertical" onFinish={(values) => save.mutate(values)} onFinishFailed={() => { autoSaveRef.current = false; failedAutoSaveSnapshotRef.current = normalizeRecordValues(form.getFieldsValue(true)); }}><DiagnosisFields form={form} t={t} /><ClinicalFields t={t} /><Space><Button icon={<Save size={15} />} type="primary" htmlType="submit" loading={save.isPending}>{t('common.save')}</Button>{onCancel ? <Button icon={<X size={15} />} onClick={onCancel}>{t('common.cancel')}</Button> : null}</Space></Form>;
  const title = record?.is_locked ? t('patients.readOnlyRecord', { defaultValue: 'Read-only record' }) : record ? t('patients.editRecord', { defaultValue: 'Edit medical record' }) : t('patients.newRecordEditor', { defaultValue: 'New medical record' });
  return <Card size="small" className="medical-record-editor" title={title}>{record && !record.is_locked ? <Typography.Text type="secondary" className="record-lock-hint">{t('patients.recordUnlockedHint', { defaultValue: 'This record remains editable until a linked prescription is confirmed.' })}</Typography.Text> : null}{content}<Modal title={t('patients.addAddendum', { defaultValue: 'Add supplement/correction' })} open={addendumOpen} onCancel={() => setAddendumOpen(false)} onOk={() => addendumForm.submit()} okButtonProps={{ loading: addendum.isPending }}><Form form={addendumForm} layout="vertical" onFinish={(values) => addendum.mutate(values)}><Form.Item name="content" label={t('patients.addendumContent', { defaultValue: 'Supplement/correction' })} rules={[{ required: true, min: 1 }]}><Input.TextArea rows={5} placeholder={t('patients.addendumPlaceholder', { defaultValue: 'Example: Supplement/correction: ...' })} /></Form.Item></Form></Modal></Card>;
}

function DiagnosisFields({ form, t }: { form: FormInstance<RecordForm>; t: (key: string, options?: Record<string, unknown>) => string }) {
  const [search, setSearch] = useState('');
  const icd = useQuery<{ code: string; disease_name: string; pinyin_code: string }[]>({ queryKey: ['icd-codes', search], queryFn: async () => (await api.get('/icd-codes', { params: { search, limit: 50 } })).data });
  return <div className="record-diagnosis-fields"><div className="detail-section-title"><Typography.Title level={5}>{t('patients.diagnoses', { defaultValue: 'ICD diagnoses' })}</Typography.Title><Typography.Text type="secondary">{t('patients.primaryDiagnosisHint', { defaultValue: 'The first diagnosis is always the primary diagnosis.' })}</Typography.Text></div><Form.List name="diagnoses">{(fields, { add, remove }) => <>{fields.map((field, index) => <div key={field.key} className="diagnosis-editor-row"><Tag color={index === 0 ? 'blue' : 'default'}>{index === 0 ? t('patients.primaryDiagnosis', { defaultValue: 'Primary' }) : t('patients.secondaryDiagnosis', { defaultValue: 'Secondary' })}</Tag><Form.Item {...field} name={[field.name, 'icd_code']} rules={[{ required: true }]}><Select showSearch filterOption={false} onSearch={setSearch} loading={icd.isLoading} placeholder={t('patients.selectIcd', { defaultValue: 'Search ICD code or disease' })} options={(icd.data || []).map((item) => ({ value: item.code, label: `${item.code} · ${item.disease_name} · ${item.pinyin_code}` }))} /></Form.Item><Form.Item {...field} name={[field.name, 'description']} className="diagnosis-description" rules={[{ required: true }]}><Input.TextArea autoSize={{ minRows: 1, maxRows: 3 }} placeholder={t('patients.diagnosisDescription', { defaultValue: 'Description' })} /></Form.Item>{index > 0 ? <Button type="text" danger onClick={() => remove(field.name)}>{t('common.remove', { defaultValue: 'Remove' })}</Button> : null}</div>)}<Button icon={<Plus size={15} />} type="dashed" onClick={() => add({ icd_code: '', description: '' })}>{t('patients.addDiagnosis', { defaultValue: 'Add diagnosis' })}</Button></>}</Form.List></div>;
}

function ClinicalFields({ t }: { t: (key: string, options?: Record<string, unknown>) => string }) {
  return <><Row gutter={12}><Col span={12}><Form.Item name="height_cm" label={t('patients.height')}><InputNumber min={0} style={{ width: '100%' }} /></Form.Item></Col><Col span={12}><Form.Item name="weight_kg" label={t('patients.weight')}><InputNumber min={0} style={{ width: '100%' }} /></Form.Item></Col><Col span={12}><Form.Item name="temperature_c" label={t('patients.temperature')}><InputNumber min={25} max={45} step={0.1} style={{ width: '100%' }} /></Form.Item></Col><Col span={12}><Form.Item name="pulse" label={t('patients.pulse')}><InputNumber min={0} style={{ width: '100%' }} /></Form.Item></Col><Col span={12}><Form.Item name="systolic_bp" label={t('patients.systolicBp')}><InputNumber min={0} style={{ width: '100%' }} /></Form.Item></Col><Col span={12}><Form.Item name="diastolic_bp" label={t('patients.diastolicBp')}><InputNumber min={0} style={{ width: '100%' }} /></Form.Item></Col></Row><Form.Item name="chief_complaint" label={t('patients.chiefComplaint')} rules={[{ required: true }]}><Input.TextArea rows={2} /></Form.Item><Form.Item name="current_history" label={t('patients.currentHistory')}><Input.TextArea rows={2} /></Form.Item><Form.Item name="past_history" label={t('patients.pastHistory')}><Input.TextArea rows={2} /></Form.Item><Form.Item name="allergy_history" label={t('patients.allergy')} rules={[{ required: true }]}><Input.TextArea rows={2} /></Form.Item><Form.Item name="notes" label={t('patients.notes')}><Input.TextArea rows={2} /></Form.Item></>;
}

function DescriptionsBlock({ record, readerText, t }: { record: MedicalRecordData; readerText: (value?: string | number | null) => string; t: (key: string, options?: Record<string, unknown>) => string }) {
  return <div className="record-reader"><Typography.Text type="secondary">{t('patients.readOnlyRecord', { defaultValue: 'Read-only record' })}</Typography.Text><List size="small" dataSource={record.diagnoses} renderItem={(diagnosis, index) => <List.Item><List.Item.Meta title={<span><Tag color={index === 0 ? 'blue' : 'default'}>{index === 0 ? t('patients.primaryDiagnosis', { defaultValue: 'Primary' }) : t('patients.secondaryDiagnosis', { defaultValue: 'Auxiliary diagnosis' })}</Tag>{diagnosis.icd_code} · {diagnosis.disease_name}</span>} description={diagnosis.description} /></List.Item>} /><Typography.Paragraph>{t('patients.chiefComplaint')}：{readerText(record.chief_complaint)}</Typography.Paragraph><Typography.Paragraph>{t('patients.currentHistory')}：{readerText(record.current_history)}</Typography.Paragraph><Typography.Paragraph>{t('patients.pastHistory')}：{readerText(record.past_history)}</Typography.Paragraph><Typography.Paragraph>{t('patients.allergy')}：{readerText(record.allergy_history)}</Typography.Paragraph><Typography.Paragraph>{t('patients.height')}：{readerText(record.height_cm)} cm · {t('patients.weight')}：{readerText(record.weight_kg)} kg · {t('patients.temperature')}：{readerText(record.temperature_c)} °C · {t('patients.pulse')}：{readerText(record.pulse)}</Typography.Paragraph><Typography.Paragraph>{t('patients.bloodPressure')}：{readerText(record.systolic_bp)}/{readerText(record.diastolic_bp)} mmHg</Typography.Paragraph></div>;
}
