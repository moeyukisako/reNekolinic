import { useEffect, useState } from 'react';
import { ConfigProvider, App as AntApp, theme as antTheme } from 'antd';
import enUS from 'antd/locale/en_US';
import zhCN from 'antd/locale/zh_CN';
import jaJP from 'antd/locale/ja_JP';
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
import { RetailPage } from './features/retail/RetailPage';
import './styles.css';

function AuthGate() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [checking, setChecking] = useState(true);
  useEffect(() => {
    if (!auth.accessToken) { navigate('/login', { replace: true }); setChecking(false); return; }
    api.get('/auth/me').then((userResponse) => {
      auth.setUser(userResponse.data);
      usePreferences.getState().setStorageScope(userResponse.data.id);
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
  useEffect(() => {
    document.documentElement.dataset.theme = mode;
  }, [mode]);
  const themeConfig = mode === 'dark'
    ? {
        algorithm: antTheme.darkAlgorithm,
        token: {
          colorPrimary: '#B30074',
          colorInfo: '#B30074',
          colorLink: '#E06AB5',
          colorBgBase: '#120A12',
          colorBgContainer: '#1C101B',
          colorBgElevated: '#261426',
          colorTextBase: '#F7EAF3',
          colorBorder: '#4A2543',
          colorBorderSecondary: '#321A2E',
          borderRadius: 8,
        },
      }
    : {
        algorithm: antTheme.defaultAlgorithm,
        token: {
          colorPrimary: '#24b7b2',
          colorInfo: '#24b7b2',
          colorBgBase: '#F5FAFC',
          borderRadius: 8,
        },
      };
  const locale = language === 'zh-CN' ? zhCN : language === 'ja-JP' ? jaJP : enUS;
  return <ConfigProvider locale={locale} componentSize="middle" renderEmpty={() => <EmptyText />} theme={themeConfig}><AntApp><BrowserRouter><Routes><Route path="/login" element={<LoginPage />} /><Route element={<AuthGate />}><Route path="/" element={<DashboardPage />} /><Route path="/patients" element={<PatientsPage />} /><Route path="/patients/:patientId" element={<PatientsPage />} /><Route path="/prescriptions" element={<PrescriptionsPage />} /><Route path="/prescriptions/:prescriptionId" element={<PrescriptionsPage />} /><Route path="/pharmacy" element={<PharmacyPage />} /><Route path="/retail" element={<RetailPage />} /><Route path="/retail/:orderId" element={<RetailPage />} /><Route path="/payments" element={<PaymentsPage />} /><Route path="/payments/:paymentId" element={<PaymentsPage />} /><Route path="/purchases" element={<PurchasesPage />} /><Route path="/purchases/:purchaseId" element={<PurchasesPage />} /><Route path="/audit" element={<AuditPage />} /><Route path="/settings" element={<SettingsPage />} /></Route><Route path="*" element={<Navigate to="/" replace />} /></Routes></BrowserRouter></AntApp></ConfigProvider>;
}
