import { useEffect, useMemo, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, Col, Row, Space, Statistic, Tag, Typography, message } from 'antd';
import { Activity, ClipboardList, CreditCard, Package, Users } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import type { AxiosError } from 'axios';
import { api, endpoints } from '../../api';
import { useAuth, useNotifications } from '../../stores';
import { formatDate } from '../../shared/format';
import { PageIntro } from '../../shared/components/PageIntro';
import { EmptyText } from '../../shared/components/EmptyText';
import type { WorkflowTask } from '../../types/domain';

type ApiError = { error?: { message?: string } };

const labelKey: Record<string, string> = { PAYMENT_REQUIRED: 'taskPaymentRequired', PAYMENT_CONFIRM_PENDING: 'taskPaymentConfirm', DISPENSE_PENDING: 'taskDispense', REFUND_CONFIRM_PENDING: 'taskRefund' };

export function DashboardPage() {
  const { t } = useTranslation();
  const user = useAuth((state) => state.user);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const push = useNotifications((state) => state.push);
  const seenOutbox = useRef(new Set<string>());
  const patientsQuery = useQuery({ queryKey: ['dashboard-patients'], queryFn: async () => (await api.get('/patients', { params: { page_size: 1 } })).data });
  const inventoryQuery = useQuery({ queryKey: ['dashboard-inventory'], queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data });
  const tasksQuery = useQuery({ queryKey: ['workflow-tasks'], queryFn: async () => (await api.get(endpoints.workflow.tasks, { params: { page_size: 100 } })).data });
  const errorMessage = (error: unknown) => (error as AxiosError<ApiError>).response?.data?.error?.message || t('common.loadFailed', { defaultValue: 'Operation failed' });
  const claim = useMutation({ mutationFn: (id: string) => api.post(endpoints.workflow.claim(id)), onSuccess: () => queryClient.invalidateQueries({ queryKey: ['workflow-tasks'] }), onError: (error: unknown) => message.error(errorMessage(error)) });

  useEffect(() => {
    const token = useAuth.getState().accessToken;
    if (!token) return;
    const controller = new AbortController();
    fetch(`${api.defaults.baseURL}${endpoints.workflow.stream}`, { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal }).then(async (response) => {
      if (!response.body) return;
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (!controller.signal.aborted) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        buffer = chunks.pop() || '';
        for (const chunk of chunks) {
          if (chunk.startsWith('event: ready')) continue;
          const line = chunk.split('\n').find((item) => item.startsWith('data: '));
          if (!line) continue;
          try {
            const event = JSON.parse(line.slice(6));
            if (event.outbox_id && seenOutbox.current.has(event.outbox_id)) continue;
            if (event.outbox_id) seenOutbox.current.add(event.outbox_id);
            queryClient.invalidateQueries({ queryKey: ['workflow-tasks'] });
            push({ title: t('workflow.tasks', { defaultValue: 'Workflow task' }), message: event.task_type || event.event_type || '', level: 'info' });
          } catch { /* keep the stream alive for malformed messages */ }
        }
      }
    }).catch(() => undefined);
    return () => controller.abort();
  }, [push, queryClient, t]);

  const tasks = (tasksQuery.data?.items || []) as WorkflowTask[];
  const lowStock = ((inventoryQuery.data?.items || []) as Array<{ sellable_quantity_min?: number; available_quantity_min?: number }>).filter((item) => Number(item.sellable_quantity_min ?? item.available_quantity_min ?? 0) <= 10);
  const overdue = useMemo(() => tasks.filter((task) => task.due_at && new Date(task.due_at).getTime() < Date.now()), [tasks]);
  const countBy = (type: string) => tasks.filter((task) => task.task_type === type).length;
  const openTask = (task: WorkflowTask) => {
    switch (task.task_type) {
      case 'PAYMENT_REQUIRED':
        navigate(`/prescriptions/${task.aggregate_id}`);
        return;
      case 'PAYMENT_CONFIRM_PENDING':
        navigate(`/payments/${task.aggregate_id}`);
        return;
      case 'REFUND_CONFIRM_PENDING':
        if (task.context?.original_payment_id) {
          navigate(`/payments/${task.context.original_payment_id}`);
        } else if (task.context?.prescription_id) {
          navigate(`/prescriptions/${task.context.prescription_id}`);
        } else {
          navigate('/payments');
        }
        return;
      case 'DISPENSE_PENDING':
        navigate(`/pharmacy?tab=dispense&prescription_id=${task.aggregate_id}`);
        return;
      default:
        navigate(task.aggregate_type === 'prescription' ? `/prescriptions/${task.aggregate_id}` : '/');
    }
  };

  return <div className="page-content">
    <PageIntro title={t('dashboard.welcomeTitle', { name: `${user?.real_name || user?.username || ''}`, defaultValue: `${user?.real_name || user?.username || ''}, welcome back` })} />
    <Row gutter={[16, 16]}>
      <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/patients')}><Statistic title={t('dashboard.patients')} value={patientsQuery.data?.total ?? 0} prefix={<Users size={18} />} /></Card></Col>
      <Col xs={24} sm={12} xl={6}><Card hoverable><Statistic title={t('workflow.totalTasks', { defaultValue: 'Total tasks' })} value={tasks.length} prefix={<ClipboardList size={18} />} /></Card></Col>
      <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/pharmacy?tab=inventory&filter=low-stock')}><Statistic title={t('dashboard.lowStock')} value={lowStock.length} prefix={<Package size={18} />} /></Card></Col>
      <Col xs={24} sm={12} xl={6}><Card hoverable><Statistic title={t('workflow.overdueTasks', { defaultValue: 'Overdue' })} value={overdue.length} prefix={<CreditCard size={18} />} /></Card></Col>
    </Row>
    <Card className="section-card" title={<Space><Activity size={16} />{t('workflow.tasks', { defaultValue: 'Workflow tasks' })}</Space>} loading={tasksQuery.isLoading}>
      {!tasksQuery.isError && !tasks.length ? <EmptyText /> : <div className="workflow-task-list">{tasks.map((task) => {
        const overdueTask = task.due_at && new Date(task.due_at).getTime() < Date.now();
        const title = t(`workflow.${labelKey[task.task_type] || 'taskDefault'}`, { defaultValue: task.task_type });
        return <Card key={task.id} size="small" className={overdueTask ? 'workflow-task overdue' : 'workflow-task'} onClick={() => openTask(task)}>
          <Space direction="vertical" size={4} style={{ width: '100%' }}>
            <Space wrap><Typography.Text strong>{title}</Typography.Text><Tag color={task.status === 'CLAIMED' ? 'processing' : 'gold'}>{task.status === 'CLAIMED' ? t('workflow.taskClaimed', { defaultValue: 'Claimed' }) : task.status}</Tag><Tag color={overdueTask ? 'red' : 'default'}>{t('workflow.waiting', { defaultValue: 'Waiting' })} {formatDate(task.created_at)}</Tag></Space>
            <Typography.Text>{task.context?.prescription_no || task.context?.order_no || task.context?.refund_no || task.context?.return_no || task.context?.receipt_no || task.aggregate_id}</Typography.Text>
            {task.context?.patient_name && <Typography.Text type="secondary">{task.context.patient_name}</Typography.Text>}
            <Space><Button size="small" onClick={(event) => { event.stopPropagation(); claim.mutate(task.id); }} disabled={task.status !== 'OPEN' || claim.isPending}>{t('workflow.claim', { defaultValue: 'Claim' })}</Button><Button size="small" type="primary" onClick={(event) => { event.stopPropagation(); openTask(task); }} disabled={task.status !== 'CLAIMED' || task.assignee_id !== user?.id}>{t('workflow.openTask', { defaultValue: 'Open' })}</Button></Space>
          </Space>
        </Card>;
      })}</div>}
    </Card>
  </div>;
}
