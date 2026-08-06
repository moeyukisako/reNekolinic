import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Card, Col, List, Row, Statistic, Typography } from 'antd';
import { Activity, ClipboardList, CreditCard, Package, Users } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useAuth } from '../../stores';
import { formatDate, formatMoney } from '../../shared/format';
import { PageIntro, StatusTag } from '../../shared/components/PageIntro';
import { EmptyText } from '../../shared/components/EmptyText';

export function DashboardPage() {
  const { t } = useTranslation();
  const user = useAuth((state) => state.user);
  const navigate = useNavigate();
  const patients = useQuery({ queryKey: ['dashboard-patients'], queryFn: async () => (await api.get('/patients', { params: { page_size: 1 } })).data });
  const dispense = useQuery({ queryKey: ['dashboard-dispense'], queryFn: async () => (await api.get('/prescriptions', { params: { status: 'PAID', page_size: 5 } })).data });
  const inventory = useQuery({ queryKey: ['dashboard-inventory'], queryFn: async () => (await api.get('/inventory/overview', { params: { page_size: 100 } })).data });
  const expiring = useQuery({ queryKey: ['dashboard-expiring'], queryFn: async () => (await api.get('/inventory/expiring', { params: { days: 90, page_size: 5 } })).data });
  const canReadPayments = user?.permissions?.includes('payment:read') ?? false;
  const payments = useQuery({ queryKey: ['dashboard-payments'], queryFn: async () => (await api.get('/payments', { params: { status: 'PENDING', page_size: 5 } })).data, enabled: canReadPayments });
  const lowStock = useMemo(() => (inventory.data?.items || []).filter((item: any) => Number(item.sellable_quantity_min ?? item.available_quantity_min) <= 10), [inventory.data]);
  return (
    <div className="page-content">
      <PageIntro title={t('dashboard.welcomeTitle', { name: user?.real_name || user?.username || t('dashboard.title') })} />
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/patients')}><Statistic title={t('dashboard.patients')} value={patients.data?.total ?? 0} prefix={<Users size={18} />} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/pharmacy?tab=dispense')}><Statistic title={t('dashboard.pendingDispense')} value={dispense.data?.total ?? 0} prefix={<ClipboardList size={18} />} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/pharmacy?tab=inventory&filter=low-stock')}><Statistic title={t('dashboard.lowStock')} value={lowStock.length} prefix={<Package size={18} />} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card hoverable onClick={() => navigate('/payments?status=pending')}><Statistic title={t('dashboard.pendingPayment')} value={payments.data?.total ?? 0} prefix={<CreditCard size={18} />} /></Card></Col>
      </Row>
      <Card className="section-card" title={t('dashboard.queue')}>
        <div className="queue-grid">
          <Card hoverable onClick={() => navigate('/pharmacy?tab=dispense')}>
            <Typography.Text strong>{t('dashboard.dispense')}</Typography.Text>
            {dispense.data?.items?.length ? <List size="small" dataSource={dispense.data.items} renderItem={(item: any) => <List.Item><List.Item.Meta title={item.prescription_no} description={`${item.patient_name || item.patient_id} · ${formatMoney(item.total_amount)}`} /></List.Item>} /> : <EmptyText />}
          </Card>
          <Card hoverable onClick={() => navigate('/pharmacy?tab=inventory&filter=expiring')}>
            <Typography.Text strong>{t('dashboard.expiring')}</Typography.Text>
            {expiring.data?.items?.length ? <List size="small" dataSource={expiring.data.items} renderItem={(item: any) => <List.Item><List.Item.Meta title={`${item.product_name || item.generic_name} · ${item.batch_number}`} description={formatDate(item.expire_date)} /></List.Item>} /> : <EmptyText />}
          </Card>
          <Card hoverable onClick={() => navigate('/payments?status=pending')}>
            <Typography.Text strong>{t('dashboard.pendingPayment')}</Typography.Text>
            {payments.data?.items?.length ? <List size="small" dataSource={payments.data.items} renderItem={(item: any) => <List.Item><List.Item.Meta title={item.order_no} description={`${formatMoney(item.amount)} · ${t(`prescriptions.${String(item.channel).toLowerCase()}`, { defaultValue: item.channel })}`} /><StatusTag value={item.status} /></List.Item>} /> : <EmptyText />}
          </Card>
        </div>
        <Typography.Text type="secondary"><Activity size={14} /> {lowStock.length ? t('dashboard.lowStockCount', { count: lowStock.length }) : t('dashboard.inventoryNormal')}</Typography.Text>
      </Card>
    </div>
  );
}
