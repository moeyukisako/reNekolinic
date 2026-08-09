import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Collapse, Form, Input, List, Modal, Select, Tabs, Typography } from 'antd';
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

type PatientForm = { name: string; gender: string; phone?: string; id_card?: string };
type PrescriptionSummary = { id: string; prescription_no: string; patient_name?: string | null; doctor_name?: string | null; status: string; payment_status?: string | null; total_amount: number; medical_record_id?: string | null };

export function PatientsPage() {
  const { t } = useTranslation();
  const { patientId } = useParams();
  const navigateRoute = useNavigate();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('created_desc');
  const [group, setGroup] = useState('none');
  const [patientOpen, setPatientOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [newRecordOpen, setNewRecordOpen] = useState(false);
  const [dirtyEditors, setDirtyEditors] = useState<Record<string, boolean>>({});
  const [pendingPatientPath, setPendingPatientPath] = useState<string | null>(null);
  const [prescriptionRecordId, setPrescriptionRecordId] = useState<string>();
  const [patientForm] = Form.useForm<PatientForm>();
  const [editForm] = Form.useForm<PatientForm>();
  const [mergeForm] = Form.useForm<{ duplicate_id: string }>();
  useEffect(() => {
    setDirtyEditors({});
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<{ patientId?: string; recordId?: string; dirty?: boolean }>).detail;
      if (detail.patientId === patientId && detail.recordId) setDirtyEditors((current) => ({ ...current, [detail.recordId as string]: Boolean(detail.dirty) }));
    };
    window.addEventListener('nekolinic:record-dirty', handler);
    return () => window.removeEventListener('nekolinic:record-dirty', handler);
  }, [patientId]);
  const recordEditorDirty = Object.values(dirtyEditors).some(Boolean);
  const patients = usePatients(search);
  const patient = useQuery({ queryKey: ['patient', patientId], queryFn: async () => (await api.get(`/patients/${patientId}`)).data, enabled: Boolean(patientId) });
  const records = useQuery<{ items: MedicalRecordData[] }>({ queryKey: ['patient-records', patientId], queryFn: async () => (await api.get(`/patients/${patientId}/medical-records`, { params: { page_size: 100 } })).data, enabled: Boolean(patientId) });
  const prescriptions = useQuery<{ items: PrescriptionSummary[] }>({ queryKey: ['patient-prescriptions', patientId], queryFn: async () => (await api.get('/prescriptions', { params: { patient_id: patientId, page_size: 100 } })).data, enabled: Boolean(patientId) });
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
  const createPatient = useMutation({ mutationFn: async (values: PatientForm) => (await api.post('/patients', { ...values, metadata: {} })).data, onSuccess: (created) => { void client.invalidateQueries({ queryKey: ['patients'] }); setPatientOpen(false); patientForm.resetFields(); navigate(`/patients/${created.id}`); } });
  const updatePatient = useMutation({ mutationFn: async (values: PatientForm) => (await api.patch(`/patients/${patientId}`, values)).data, onSuccess: () => { void client.invalidateQueries({ queryKey: ['patient', patientId] }); void client.invalidateQueries({ queryKey: ['patients'] }); setEditOpen(false); } });
  const merge = useMutation({ mutationFn: async (values: { duplicate_id: string }) => (await api.post(`/patients/${patientId}/merge/${values.duplicate_id}`)).data, onSuccess: (target) => { notify({ title: t('patients.mergeSuccess'), message: t('patients.mergeSuccessDetail'), level: 'success' }); void client.invalidateQueries({ queryKey: ['patients'] }); setMergeOpen(false); mergeForm.resetFields(); navigate(`/patients/${target.id}`); } });
  const recordItems = records.data?.items || [];
  const latestRecordId = recordItems[0]?.id;
  const patientPrescriptions = prescriptions.data?.items || [];
  const requestPatientNavigation = (path: string) => {
    if (!recordEditorDirty) { navigateRoute(path); return; }
    setPendingPatientPath(path);
    Modal.confirm({
      title: t('patients.unsavedTitle', { defaultValue: 'Unsaved changes' }),
      content: t('patients.unsavedMessage', { defaultValue: 'Unsaved changes will be lost. Continue?' }),
      okButtonProps: { danger: true },
      onOk: () => discardRecordEditor(path),
      onCancel: () => setPendingPatientPath(null),
    });
  };
  const navigate = (path: string) => {
    if (path === '/patients' || path.startsWith('/patients/')) { requestPatientNavigation(path); return; }
    navigateRoute(path);
  };
  const discardRecordEditor = (pathOverride?: string) => {
    setNewRecordOpen(false);
    setDirtyEditors({});
    const path = pathOverride || pendingPatientPath;
    setPendingPatientPath(null);
    if (path) navigateRoute(path);
  };
  const statusLabel = (item: PrescriptionSummary) => item.status === 'CONFIRMED' && item.payment_status === 'PENDING' ? t('prescriptions.pendingPayment') : t(`status.${item.status}`, { defaultValue: item.status });
  const duplicateOptions = sorted.filter((item: Patient) => item.id !== patientId).map((item: Patient) => ({ value: item.id, label: `${item.name} · ${item.phone || item.id_card || t('patients.noContactOption')}` }));
  const recordCollapseItems = recordItems.map((record) => {
    const linked = patientPrescriptions.filter((item) => item.medical_record_id === record.id);
    const label = <div className="record-collapse-title"><span>{record.diagnoses[0]?.disease_name || t('patients.visitRecord')} · {formatDate(record.created_at)}</span>{record.id === latestRecordId ? <Button size="small" type="text" icon={<FilePlus2 size={15} />} onClick={(event) => { event.stopPropagation(); setPrescriptionRecordId(record.id); }}>{t('patients.createPrescription')}</Button> : null}</div>;
    return { key: record.id, label, children: <><MedicalRecordEditor patientId={patientId || ''} record={record} onSaved={() => void client.invalidateQueries({ queryKey: ['patient-records', patientId] })} /><div className="record-linked-prescriptions"><Typography.Title level={5}>{t('patients.prescriptions')}</Typography.Title>{linked.length ? <List size="small" dataSource={linked} renderItem={(item) => <List.Item onClick={() => navigate(`/prescriptions/${item.id}`)}><List.Item.Meta avatar={<FileText size={15} />} title={item.prescription_no} description={`${statusLabel(item)} · ${formatMoney(item.total_amount)}`} /><StatusTag value={item.status} /></List.Item>} /> : <Typography.Text type="secondary">{t('patients.noPrescriptions')}</Typography.Text>}</div></> };
  });
  const sortOptions = [{ value: 'created_desc', label: t('patients.sortNewest') }, { value: 'created_asc', label: t('patients.sortOldest') }, { value: 'name_asc', label: t('patients.sortNameAsc') }, { value: 'name_desc', label: t('patients.sortNameDesc') }];
  const groupOptions = [{ value: 'none', label: t('patients.groupNone') }, { value: 'gender', label: t('patients.groupGender') }];
  return <div className={`split-workspace ${patientId ? '' : 'selection-empty'}`}><aside className="split-list has-list-toolbar"><div className="split-list-header"><div><Typography.Title level={4}>{t('patients.title')}</Typography.Title><Typography.Text type="secondary">{t('patients.activeCount', { count: patients.data?.total || 0 })}</Typography.Text></div><Button type="primary" icon={<Plus size={16} />} onClick={() => setPatientOpen(true)}>{t('patients.create')}</Button></div><div className="list-search-row"><Input allowClear prefix={<Search size={16} />} placeholder={t('patients.search')} value={search} onChange={(event) => setSearch(event.target.value)} /><ListToolbar sortValue={sort} sortOptions={sortOptions} onSortChange={setSort} groupValue={group} groupOptions={groupOptions} onGroupChange={setGroup} /></div><div className="split-list-scroll patient-list">{groups.map((section) => <section className="list-group" key={section.key}>{section.label ? <Typography.Text className="list-group-title" type="secondary">{section.label} · {section.items.length}</Typography.Text> : null}<List dataSource={section.items} renderItem={(item: Patient) => <List.Item className={patientId === item.id ? 'selected' : ''} onClick={() => navigate(`/patients/${item.id}`)}><List.Item.Meta avatar={<span className="list-avatar"><UserRound size={17} /></span>} title={item.name} description={item.phone || item.id_card || t('patients.noContact')} /></List.Item>} /></section>)}</div></aside>{patientId ? <section className="split-detail"><div className="detail-header"><div><Typography.Title level={2}>{patient.data?.name}</Typography.Title><Typography.Text type="secondary">{t('patients.patientId', { id: patient.data?.id })}</Typography.Text><div className="patient-inline-meta">{genderLabel(patient.data?.gender)} · {patient.data?.phone || t('patients.noPhone')} · {patient.data?.id_card || t('patients.noIdCard')}</div></div><div className="detail-actions"><Button icon={<Edit3 size={16} />} onClick={() => { editForm.setFieldsValue(patient.data); setEditOpen(true); }}>{t('patients.editProfile')}</Button><Button icon={<Merge size={16} />} onClick={() => setMergeOpen(true)}>{t('patients.merge')}</Button><Button icon={<FilePlus2 size={16} />} onClick={() => setNewRecordOpen(true)}>{t('patients.addRecord')}</Button></div></div>{newRecordOpen ? <MedicalRecordEditor patientId={patientId} onSaved={() => setNewRecordOpen(false)} onCancel={() => setNewRecordOpen(false)} /> : null}<Tabs items={[{ key: 'records', label: t('patients.records'), children: recordItems.length ? <Collapse items={recordCollapseItems} /> : <Empty description={t('patients.noRecords')} /> }, { key: 'prescriptions', label: t('patients.prescriptions'), children: patientPrescriptions.length ? <List dataSource={patientPrescriptions} renderItem={(item) => <List.Item className="clickable-row" onClick={() => navigate(`/prescriptions/${item.id}`)}><List.Item.Meta title={`${item.prescription_no} · ${item.patient_name || patient.data?.name}`} description={`${item.doctor_name || t('patients.doctorFallback')} · ${statusLabel(item)} · ${formatMoney(item.total_amount)}`} /><StatusTag value={item.status} /></List.Item>} /> : <Empty description={t('patients.noPrescriptions')} /> }]} /></section> : null}<PrescriptionCreateModal patientId={patientId || ''} patientName={patient.data?.name} medicalRecordId={prescriptionRecordId} open={Boolean(prescriptionRecordId)} onClose={() => setPrescriptionRecordId(undefined)} onCreated={(id) => { void client.invalidateQueries({ queryKey: ['patient-prescriptions', patientId] }); setPrescriptionRecordId(undefined); navigate(`/prescriptions/${id}`); }} /><Modal title={t('patients.createTitle')} open={patientOpen} onCancel={() => setPatientOpen(false)} onOk={() => patientForm.submit()} okButtonProps={{ disabled: createPatient.isPending }}><Form form={patientForm} layout="vertical" onFinish={(values) => createPatient.mutate(values)} initialValues={{ gender: 'UNKNOWN' }}><Form.Item name="name" label={t('patients.name')} rules={[{ required: true }]}><Input /></Form.Item><Form.Item name="gender" label={t('patients.gender')}><Select options={[{ value: 'UNKNOWN', label: t('patients.genderUnknown') }, { value: 'MALE', label: t('patients.genderMale') }, { value: 'FEMALE', label: t('patients.genderFemale') }]} /></Form.Item><Form.Item name="phone" label={t('patients.phone')}><Input /></Form.Item><Form.Item name="id_card" label={t('patients.idCard')}><Input /></Form.Item></Form></Modal><Modal title={t('patients.editTitle')} open={editOpen} onCancel={() => setEditOpen(false)} onOk={() => editForm.submit()} okButtonProps={{ disabled: updatePatient.isPending }}><Form form={editForm} layout="vertical" onFinish={(values) => updatePatient.mutate(values)}><Form.Item name="name" label={t('patients.name')} rules={[{ required: true }]}><Input /></Form.Item><Form.Item name="gender" label={t('patients.gender')}><Select options={[{ value: 'UNKNOWN', label: t('patients.genderUnknown') }, { value: 'MALE', label: t('patients.genderMale') }, { value: 'FEMALE', label: t('patients.genderFemale') }]} /></Form.Item><Form.Item name="phone" label={t('patients.phone')}><Input /></Form.Item><Form.Item name="id_card" label={t('patients.idCard')}><Input /></Form.Item></Form></Modal><Modal title={t('patients.mergeTitle')} open={mergeOpen} onCancel={() => setMergeOpen(false)} onOk={() => mergeForm.submit()} okButtonProps={{ disabled: merge.isPending }}><Typography.Paragraph type="warning">{t('patients.mergeWarning')}</Typography.Paragraph><Form form={mergeForm} layout="vertical" onFinish={(values) => merge.mutate(values)}><Form.Item name="duplicate_id" label={t('patients.duplicatePatient')} rules={[{ required: true }]}><Select showSearch optionFilterProp="label" options={duplicateOptions} /></Form.Item></Form></Modal></div>;
}
