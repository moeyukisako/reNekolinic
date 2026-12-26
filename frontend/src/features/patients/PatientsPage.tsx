import { allPages } from '../../api/pages';
import { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Collapse, DatePicker, Form, Input, InputNumber, List, Modal, Select, Space, Tabs, Typography } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { Edit3, FilePlus2, FileText, Merge, Plus, Search, UserRound } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { formatDate, formatMoney } from '../../shared/format';
import { useNotifications } from '../../stores';
import { Patient, usePatients } from './api';
import { ListToolbar } from '../../shared/components/ListToolbar';
import { EmptyText as Empty } from '../../shared/components/EmptyText';
import { StatusTag } from '../../shared/components/PageIntro';
import { MedicalRecordData, MedicalRecordEditor } from './MedicalRecordEditor';
import { PrescriptionCreateModal } from '../prescriptions/PrescriptionCreateModal';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { PrintButton } from '../../shared/print/PrintButton';
import { DEFAULT_PAPER, type MedicalRecordPrintData, type PatientPrintData } from '../../shared/print/types';

/** `birth_date` is a Dayjs in the form (DatePicker's own value type) and an
 *  ISO date on the wire; `age` is a plain number in both. */
type PatientForm = { name: string; gender: string; phone?: string; id_card?: string; birth_date?: Dayjs | null; age?: number | null };

/** Age is required on a prescription, so the API insists on either a birth date or
 *  an explicit age. A birth date always wins — the API recomputes `age` from it on
 *  every write, so a stored age cannot drift as the years pass. */
function patientPayload(values: PatientForm) {
  return { ...values, birth_date: values.birth_date ? values.birth_date.format('YYYY-MM-DD') : null, age: values.age ?? null };
}

/** Identity fields shared by the create and edit modals.
 *
 * Entering a birth date fills the age box immediately, so the operator sees the
 * value that will be printed rather than discovering it after saving.
 */
function PatientIdentityFields({ form }: { form: ReturnType<typeof Form.useForm<PatientForm>>[0] }) {
  const { t } = useTranslation();
  return (
    <>
      <Form.Item name="name" label={t('patients.name')} rules={[{ required: true }]}><Input /></Form.Item>
      <Form.Item name="gender" label={t('patients.gender')}>
        <Select options={[{ value: 'UNKNOWN', label: t('patients.genderUnknown') }, { value: 'MALE', label: t('patients.genderMale') }, { value: 'FEMALE', label: t('patients.genderFemale') }]} />
      </Form.Item>
      <Form.Item name="birth_date" label={t('patients.birthDate')}>
        <DatePicker
          style={{ width: '100%' }}
          format="YYYY-MM-DD"
          // A birth date in the future, or before living memory, is a typo.
          disabledDate={(value) => value.isAfter(dayjs(), 'day') || value.isBefore(dayjs().subtract(200, 'year'), 'day')}
          onChange={(value) => form.setFieldValue('age', value ? dayjs().diff(value, 'year') : undefined)}
        />
      </Form.Item>
      <Form.Item
        name="age"
        label={t('patients.age')}
        // Either field satisfies the requirement, so the rule reads both.
        rules={[{ validator: async (_rule, value) => { if (value === undefined || value === null) { if (!form.getFieldValue('birth_date')) throw new Error(t('patients.ageRequired')); } } }]}
        extra={form.getFieldValue('birth_date') ? t('patients.ageFromBirthDate') : undefined}
      >
        <InputNumber min={0} max={199} precision={0} style={{ width: '100%' }} />
      </Form.Item>
      <Form.Item name="phone" label={t('patients.phone')}><Input /></Form.Item>
      <Form.Item name="id_card" label={t('patients.idCard')}><Input /></Form.Item>
    </>
  );
}
type PrescriptionSummary = { id: string; prescription_no: string; patient_name?: string | null; doctor_name?: string | null; status: string; payment_status?: string | null; total_amount: number; medical_record_id?: string | null };

export function PatientsPage() {
  const { t } = useTranslation();
  const { patientId } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('created_desc');
  const [group, setGroup] = useState('none');
  const [patientOpen, setPatientOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [draftPatient, setDraftPatient] = useState<string>();
  const [prescriptionRecordId, setPrescriptionRecordId] = useState<string>();
  const [patientForm] = Form.useForm<PatientForm>();
  const [editForm] = Form.useForm<PatientForm>();
  const [mergeForm] = Form.useForm<{ duplicate_id: string }>();
  const patients = usePatients(search);
  const patient = useQuery({ queryKey: ['patient', patientId], queryFn: async () => (await api.get(`/patients/${patientId}`)).data, enabled: Boolean(patientId) });
  const records = useQuery<{ items: MedicalRecordData[] }>({ queryKey: ['patient-records', patientId], queryFn: ({ signal }) => allPages<MedicalRecordData>(`/patients/${patientId}/medical-records`, {  }, signal), enabled: Boolean(patientId) });
  const prescriptions = useQuery<{ items: PrescriptionSummary[] }>({ queryKey: ['patient-prescriptions', patientId], queryFn: ({ signal }) => allPages<PrescriptionSummary>('/prescriptions', { patient_id: patientId }, signal), enabled: Boolean(patientId) });
  const genderLabel = (value?: string) => t(value === 'MALE' ? 'patients.genderMale' : value === 'FEMALE' ? 'patients.genderFemale' : 'patients.genderUnspecified');
  const sorted = useMemo(() => [...(patients.data?.items || [])].sort((a: Patient, b: Patient) => {
    if (sort === 'name_asc') return a.name.localeCompare(b.name, 'zh-CN') || a.id.localeCompare(b.id);
    if (sort === 'name_desc') return b.name.localeCompare(a.name, 'zh-CN') || b.id.localeCompare(a.id);
    if (sort === 'created_asc') return String(a.created_at || a.id).localeCompare(String(b.created_at || b.id));
    return String(b.created_at || b.id).localeCompare(String(a.created_at || a.id));
  }), [patients.data, sort]);
  const groups = useMemo(() => {
    if (group === 'none') return [{ key: 'all', label: '', items: sorted }];
    const grouped = new Map<string, Patient[]>();
    sorted.forEach((item: Patient) => { const key = item.gender || 'UNKNOWN'; grouped.set(key, [...(grouped.get(key) || []), item]); });
    return Array.from(grouped.entries()).map(([key, items]) => ({ key, label: genderLabel(key), items }));
  }, [group, sorted, t]);
  const createPatient = useMutation({ mutationFn: async (values: PatientForm) => (await api.post('/patients', { ...patientPayload(values), metadata: {} })).data, onSuccess: (created) => { void client.invalidateQueries({ queryKey: ['patients'] }); setPatientOpen(false); patientForm.resetFields(); navigate(`/patients/${created.id}`); } });
  const updatePatient = useMutation({ mutationFn: async (values: PatientForm) => (await api.patch(`/patients/${patientId}`, patientPayload(values))).data, onSuccess: () => { void client.invalidateQueries({ queryKey: ['patient', patientId] }); void client.invalidateQueries({ queryKey: ['patients'] }); setEditOpen(false); } });
  const merge = useMutation({ mutationFn: async (values: { duplicate_id: string }) => (await api.post(`/patients/${patientId}/merge/${values.duplicate_id}`)).data, onSuccess: (target) => { notify({ title: t('patients.mergeSuccess'), message: t('patients.mergeSuccessDetail'), level: 'success' }); void client.invalidateQueries({ queryKey: ['patients'] }); setMergeOpen(false); mergeForm.resetFields(); navigate(`/patients/${target.id}`); } });
  const recordItems = records.data?.items || [];
  const latestRecordId = recordItems[0]?.id;
  const patientPrescriptions = prescriptions.data?.items || [];
  const statusLabel = (item: PrescriptionSummary) => item.status === 'CONFIRMED' && item.payment_status === 'PENDING' ? t('prescriptions.pendingPayment') : t(`status.${item.status}`, { defaultValue: item.status });
  const duplicateOptions = sorted.filter((item: Patient) => item.id !== patientId).map((item: Patient) => ({ value: item.id, label: `${item.name} · ${item.phone || item.id_card || t('patients.noContactOption')}` }));
  const patientPrintData: PatientPrintData | null = patient.data ? { id: patient.data.id, name: patient.data.name, gender: patient.data.gender, phone: patient.data.phone, id_card: patient.data.id_card, age: patient.data.age, birth_date: patient.data.birth_date, metadata: patient.data.metadata || {} } : null;
  const recordCollapseItems = recordItems.map((record) => {
    const linked = patientPrescriptions.filter((item) => item.medical_record_id === record.id);
    const printJob = patientPrintData ? { kind: 'MEDICAL_RECORD' as const, paper: DEFAULT_PAPER.MEDICAL_RECORD, data: record as MedicalRecordPrintData, patient: patientPrintData } : null;
    const label = <div className="record-collapse-title"><span>{record.diagnoses[0]?.disease_name || t('patients.visitRecord')} · {formatDate(record.created_at)}</span><Space>{record.id === latestRecordId ? <Button size="small" type="text" icon={<FilePlus2 size={15} />} onClick={(event) => { event.stopPropagation(); setPrescriptionRecordId(record.id); }}>{t('patients.createPrescription')}</Button> : null}<PrintButton job={printJob} /></Space></div>;
    const historical = record.id !== latestRecordId;
    const readonlyRecord = historical
      ? { ...record, is_locked: true, allows_addendum: false }
      : record;
    return { key: record.id, label, children: <><MedicalRecordEditor key={record.id} patientId={record.patient_id} record={readonlyRecord} onSaved={() => void client.invalidateQueries({ queryKey: ['patient-records', patientId] })} /><div className="record-linked-prescriptions"><Typography.Title level={5}>{t('patients.prescriptions')}</Typography.Title>{linked.length ? <List size="small" dataSource={linked} renderItem={(item) => <List.Item onClick={() => navigate(`/prescriptions/${item.id}`)}><List.Item.Meta avatar={<FileText size={15} />} title={item.prescription_no} description={`${statusLabel(item)} · ${formatMoney(item.total_amount)}`} /><StatusTag value={item.status} /></List.Item>} /> : <Typography.Text type="secondary">{t('patients.noPrescriptions')}</Typography.Text>}</div></> };
  });
  const sortOptions = [{ value: 'created_desc', label: t('patients.sortNewest') }, { value: 'created_asc', label: t('patients.sortOldest') }, { value: 'name_asc', label: t('patients.sortNameAsc') }, { value: 'name_desc', label: t('patients.sortNameDesc') }];
  const groupOptions = [{ value: 'none', label: t('patients.groupNone') }, { value: 'gender', label: t('patients.groupGender') }];
  return <div className={`split-workspace ${patientId ? '' : 'selection-empty'}`}><aside className="split-list has-list-toolbar"><div className="split-list-header"><div><Typography.Title level={4}>{t('patients.title')}</Typography.Title><Typography.Text type="secondary">{t('patients.activeCount', { count: patients.data?.total || 0 })}</Typography.Text></div><Button type="primary" icon={<Plus size={16} />} onClick={() => setPatientOpen(true)}>{t('patients.create')}</Button></div><div className="list-search-row"><Input allowClear prefix={<Search size={16} />} placeholder={t('patients.search')} value={search} onChange={(event) => setSearch(event.target.value)} /><ListToolbar sortValue={sort} sortOptions={sortOptions} onSortChange={setSort} groupValue={group} groupOptions={groupOptions} onGroupChange={setGroup} /></div><div className="split-list-scroll patient-list">{groups.map((section) => <section className="list-group" key={section.key}>{section.label ? <Typography.Text className="list-group-title" type="secondary">{section.label} · {section.items.length}</Typography.Text> : null}<List dataSource={section.items} renderItem={(item: Patient) => <List.Item className={patientId === item.id ? 'selected' : ''} onClick={() => navigate(`/patients/${item.id}`)}><List.Item.Meta avatar={<span className="list-avatar"><UserRound size={17} /></span>} title={item.name} description={item.phone || item.id_card || t('patients.noContact')} /></List.Item>} /></section>)}</div></aside>{patientId && patient.data?.id === patientId ? <section key={`patient:${patientId}`} className="split-detail"><div className="detail-header"><div><Typography.Title level={2}>{patient.data?.name}</Typography.Title><Typography.Text type="secondary">{t('patients.patientId', { id: patient.data?.id })}</Typography.Text><div className="patient-inline-meta">{genderLabel(patient.data?.gender)} · {t('patients.ageYears', { count: patient.data?.age ?? 0 })} · {patient.data?.phone || t('patients.noPhone')} · {patient.data?.id_card || t('patients.noIdCard')}</div></div><div className="detail-actions"><Button icon={<Edit3 size={16} />} onClick={() => { editForm.setFieldsValue({ ...patient.data, birth_date: patient.data?.birth_date ? dayjs(patient.data.birth_date) : null }); setEditOpen(true); }}>{t('patients.editProfile')}</Button><Button icon={<Merge size={16} />} onClick={() => setMergeOpen(true)}>{t('patients.merge')}</Button><Button icon={<FilePlus2 size={16} />} onClick={() => setDraftPatient(patientId)}>{t('patients.addRecord')}</Button></div></div>{draftPatient === patientId ? <MedicalRecordEditor key={patientId} patientId={patientId} onSaved={() => setDraftPatient(undefined)} onCancel={() => setDraftPatient(undefined)} /> : null}<Tabs items={[{ key: 'records', label: t('patients.records'), children: records.isLoading ? null : recordItems.length ? <Collapse items={recordCollapseItems} /> : <Empty description={t('patients.noRecords')} /> }, { key: 'prescriptions', label: t('patients.prescriptions'), children: patientPrescriptions.length ? <List dataSource={patientPrescriptions} renderItem={(item) => <List.Item className="clickable-row" onClick={() => navigate(`/prescriptions/${item.id}`)}><List.Item.Meta title={`${item.prescription_no} · ${item.patient_name || patient.data?.name}`} description={`${item.doctor_name || t('patients.doctorFallback')} · ${statusLabel(item)} · ${formatMoney(item.total_amount)}`} /><StatusTag value={item.status} /></List.Item>} /> : <Empty description={t('patients.noPrescriptions')} /> }]} /></section> : null}<PrescriptionCreateModal key={`prescription:${patientId}`} patientId={patientId || ''} patientName={patient.data?.name} medicalRecordId={prescriptionRecordId} open={Boolean(prescriptionRecordId && prescriptionRecordId === latestRecordId)} onClose={() => setPrescriptionRecordId(undefined)} onCreated={(id) => { void client.invalidateQueries({ queryKey: ['patient-prescriptions', patientId] }); setPrescriptionRecordId(undefined); navigate(`/prescriptions/${id}`); }} /><Modal title={t('patients.createTitle')} open={patientOpen} onCancel={() => setPatientOpen(false)} onOk={() => patientForm.submit()} okButtonProps={{ disabled: createPatient.isPending }}><Form form={patientForm} layout="vertical" onFinish={(values) => createPatient.mutate(values)} initialValues={{ gender: 'UNKNOWN' }}><PatientIdentityFields form={patientForm} /></Form></Modal><Modal title={t('patients.editTitle')} open={editOpen} onCancel={() => setEditOpen(false)} onOk={() => editForm.submit()} okButtonProps={{ disabled: updatePatient.isPending }}><Form form={editForm} layout="vertical" onFinish={(values) => updatePatient.mutate(values)}><PatientIdentityFields form={editForm} /></Form></Modal><Modal title={t('patients.mergeTitle')} open={mergeOpen} onCancel={() => setMergeOpen(false)} onOk={() => mergeForm.submit()} okButtonProps={{ disabled: merge.isPending }}><Typography.Paragraph type="warning">{t('patients.mergeWarning')}</Typography.Paragraph><Form form={mergeForm} layout="vertical" onFinish={(values) => merge.mutate(values)}><Form.Item name="duplicate_id" label={t('patients.duplicatePatient')} rules={[{ required: true }]}><Select showSearch optionFilterProp="label" options={duplicateOptions} /></Form.Item></Form></Modal></div>;
}
