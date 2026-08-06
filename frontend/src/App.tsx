import { useEffect, useState } from 'react';
import { ConfigProvider, App as AntApp, theme as antTheme } from 'antd';
import enUS from 'antd/locale/en_US';
import zhCN from 'antd/locale/zh_CN';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { useAuth, usePreferences } from './stores';
import { api } from './api';
import { LoginPage } from './features/auth/LoginPage';
import { AppLayout } from './layouts/AppLayout';
import { DashboardPage } from './features/dashboard/DashboardPage';
import { PatientsPage } from './features/patients/PatientsPage';
import { PrescriptionsPage } from './features/prescriptions/PrescriptionsPage';
import { PharmacyPage } from './features/pharmacy/PharmacyPage';
import { PaymentsPage } from './features/payments/PaymentsPage';
import { PurchasesPage } from './features/purchases/PurchasesPage';
import { SettingsPage } from './features/settings/SettingsPage';
import { AuditPage } from './features/audit/AuditPage';
import { EmptyText } from './shared/components/EmptyText';
import './styles.css';

function AuthGate() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [checking, setChecking] = useState(true);
  useEffect(() => {
    if (!auth.accessToken) { navigate('/login', { replace: true }); setChecking(false); return; }
    api.get('/auth/me').then((userResponse) => {
      auth.setUser(userResponse.data);
      return api.get('/auth/preferences').then(({ data }) => {
        usePreferences.getState().setTheme(data.theme);
        usePreferences.getState().setLanguage(data.language);
        usePreferences.getState().setPageSize(data.page_size);
      }).catch(() => undefined);
    }).catch(() => { auth.clear(); navigate('/login', { replace: true }); }).finally(() => setChecking(false));
  }, []);
  if (checking) return null;
  return auth.accessToken ? <AppLayout /> : null;
}

export default function App() {
  const mode = usePreferences((state) => state.theme);
  const language = usePreferences((state) => state.language);
  return <ConfigProvider locale={language === 'zh-CN' ? zhCN : enUS} componentSize="middle" renderEmpty={() => <EmptyText />} theme={{ token: { colorPrimary: '#24b7b2', borderRadius: 8 }, algorithm: mode === 'dark' ? antTheme.darkAlgorithm : antTheme.defaultAlgorithm }}><AntApp><BrowserRouter><Routes><Route path="/login" element={<LoginPage />} /><Route element={<AuthGate />}><Route path="/" element={<DashboardPage />} /><Route path="/patients" element={<PatientsPage />} /><Route path="/patients/:patientId" element={<PatientsPage />} /><Route path="/prescriptions" element={<PrescriptionsPage />} /><Route path="/prescriptions/:prescriptionId" element={<PrescriptionsPage />} /><Route path="/pharmacy" element={<PharmacyPage />} /><Route path="/payments" element={<PaymentsPage />} /><Route path="/payments/:paymentId" element={<PaymentsPage />} /><Route path="/purchases" element={<PurchasesPage />} /><Route path="/purchases/:purchaseId" element={<PurchasesPage />} /><Route path="/audit" element={<AuditPage />} /><Route path="/settings" element={<SettingsPage />} /></Route><Route path="*" element={<Navigate to="/" replace />} /></Routes></BrowserRouter></AntApp></ConfigProvider>;
}
