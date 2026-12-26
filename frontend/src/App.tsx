import { lazy, useEffect, useState } from 'react';
import { ConfigProvider, App as AntApp, theme as antTheme } from 'antd';
import enUS from 'antd/locale/en_US';
import zhCN from 'antd/locale/zh_CN';
import jaJP from 'antd/locale/ja_JP';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { useAuth, usePreferences } from './stores';
import { api } from './api';
import { LoginPage } from './features/auth/LoginPage';
import { AppLayout } from './layouts/AppLayout';
import { EmptyText } from './shared/components/EmptyText';
import { PrintProvider } from './shared/print/PrintProvider';
import './styles.css';

const DashboardPage = lazy(() => import('./features/dashboard/DashboardPage').then(module => ({ default: module.DashboardPage })));
const PatientsPage = lazy(() => import('./features/patients/PatientsPage').then(module => ({ default: module.PatientsPage })));
const PrescriptionsPage = lazy(() => import('./features/prescriptions/PrescriptionsPage').then(module => ({ default: module.PrescriptionsPage })));
const PharmacyPage = lazy(() => import('./features/pharmacy/PharmacyPage').then(module => ({ default: module.PharmacyPage })));
const PaymentsPage = lazy(() => import('./features/payments/PaymentsPage').then(module => ({ default: module.PaymentsPage })));
const PurchasesPage = lazy(() => import('./features/purchases/PurchasesPage').then(module => ({ default: module.PurchasesPage })));
const SettingsPage = lazy(() => import('./features/settings/SettingsPage').then(module => ({ default: module.SettingsPage })));
const AuditPage = lazy(() => import('./features/audit/AuditPage').then(module => ({ default: module.AuditPage })));
const RetailPage = lazy(() => import('./features/retail/RetailPage').then(module => ({ default: module.RetailPage })));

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
  // Surfaces that must always be frosted glass. Overriding the component tokens
  // (not just CSS) means antd emits `transparent` in its own generated styles,
  // so there is no opaque colorBgContainer left to fall back to if a CSS rule
  // stops matching. styles.css paints the single glass layer on the wrapper.
  const glassComponents = {
    Table: {
      colorBgContainer: 'transparent',
      // Filter dropdowns derive from the same token but float over content,
      // so they keep an opaque surface of their own to stay readable.
      filterDropdownBg: mode === 'dark' ? '#261426' : '#ffffff',
      filterDropdownMenuBg: mode === 'dark' ? '#261426' : '#ffffff',
      headerBg: 'transparent',
      footerBg: 'transparent',
      rowHoverBg: 'transparent',
      rowSelectedBg: 'transparent',
      rowSelectedHoverBg: 'transparent',
      rowExpandedBg: 'transparent',
      bodySortBg: 'transparent',
      headerSortActiveBg: 'transparent',
      headerSortHoverBg: 'transparent',
      fixedHeaderSortActiveBg: 'transparent',
      headerFilterHoverBg: 'transparent',
      expandIconBg: 'transparent',
      stickyScrollBarBg: 'transparent',
    },
    Collapse: { contentBg: 'transparent', headerBg: 'transparent', borderlessContentBg: 'transparent' },
    Card: { headerBg: 'transparent', actionsBg: 'transparent' },
    List: { headerBg: 'transparent', footerBg: 'transparent' },
    Tabs: { cardBg: 'transparent' },
    // Card / List / Descriptions have no own background token 鈥?they inherit
    // colorBgContainer, which styles.css overrides on the wrapper instead.
  };
  const themeConfig = mode === 'dark'
    ? {
        algorithm: antTheme.darkAlgorithm,
        components: glassComponents,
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
        components: glassComponents,
        token: {
          colorPrimary: '#24b7b2',
          colorInfo: '#24b7b2',
          colorBgBase: '#F5FAFC',
          borderRadius: 8,
        },
      };
  const locale = language === 'zh-CN' ? zhCN : language === 'ja-JP' ? jaJP : enUS;
  return <ConfigProvider locale={locale} componentSize="middle" renderEmpty={() => <EmptyText />} theme={themeConfig}><AntApp><PrintProvider><BrowserRouter><Routes><Route path="/login" element={<LoginPage />} /><Route element={<AuthGate />}><Route path="/" element={<DashboardPage />} /><Route path="/patients" element={<PatientsPage />} /><Route path="/patients/:patientId" element={<PatientsPage />} /><Route path="/prescriptions" element={<PrescriptionsPage />} /><Route path="/prescriptions/:prescriptionId" element={<PrescriptionsPage />} /><Route path="/pharmacy" element={<PharmacyPage />} /><Route path="/retail" element={<RetailPage />} /><Route path="/retail/:orderId" element={<RetailPage />} /><Route path="/payments" element={<PaymentsPage />} /><Route path="/payments/:paymentId" element={<PaymentsPage />} /><Route path="/purchases" element={<PurchasesPage />} /><Route path="/purchases/:purchaseId" element={<PurchasesPage />} /><Route path="/audit" element={<AuditPage />} /><Route path="/settings" element={<SettingsPage />} /></Route><Route path="*" element={<Navigate to="/" replace />} /></Routes></BrowserRouter></PrintProvider></AntApp></ConfigProvider>;
}
