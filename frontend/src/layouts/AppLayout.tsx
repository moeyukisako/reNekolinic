import { Suspense, useState } from 'react';
import type { CSSProperties } from 'react';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';
import { Badge, Button, Drawer, Layout, Menu, Popover, Space, theme as antTheme } from 'antd';
import {
  Bell,
  ClipboardList,
  ShoppingBag,
  CreditCard,
  Database,
  Menu as MenuIcon,
  Package,
  ScrollText,
  Settings,
  ShoppingCart,
  Users,
  X,
} from 'lucide-react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useAuth, useNotifications, usePreferences } from '../stores';
import { AppBackground } from '../shared/components/AppBackground';
import { NotificationToastViewport } from '../shared/components/NotificationToastViewport';
import { LoadingBar } from '../shared/components/LoadingBar';
import { EmptyText } from '../shared/components/EmptyText';
import { usePrintBodyGuard } from '../shared/print/PrintProvider';

const menu = [
  { key: '/', labelKey: 'nav.dashboard', icon: <Database size={18} /> },
  { key: '/patients', labelKey: 'nav.patients', icon: <Users size={18} />, permission: 'patient:read' },
  { key: '/prescriptions', labelKey: 'nav.prescriptions', icon: <ClipboardList size={18} />, permission: 'prescription:read' },
  { key: '/retail', labelKey: 'nav.retail', icon: <ShoppingBag size={18} />, permission: 'retail_order:read' },
  { key: '/pharmacy', labelKey: 'nav.pharmacy', icon: <Package size={18} />, permission: 'drug:dispense' },
  { key: '/payments', labelKey: 'nav.payments', icon: <CreditCard size={18} />, permission: 'payment:read' },
  { key: '/purchases', labelKey: 'nav.purchases', icon: <ShoppingCart size={18} />, permission: 'purchase:read' },
  { key: '/audit', labelKey: 'nav.audit', icon: <ScrollText size={18} />, permission: 'audit:read' },
  { key: '/settings', labelKey: 'nav.settings', icon: <Settings size={18} /> },
];

export function AppLayout() {
  const auth = useAuth();
  const { t } = useTranslation();
  const theme = usePreferences((state) => state.theme);
  const { token } = antTheme.useToken();
  const notifications = useNotifications();
  const isFetching = useIsFetching();
  const isMutating = useIsMutating();
  const location = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState<string[]>([]);
  // Printing releases the app's viewport scroll lock, which would otherwise clip
  // a multi-page document down to one screenful.
  usePrintBodyGuard();
  const visibleMenu = menu
    .filter((item) => !item.permission || auth.user?.permissions.includes(item.permission))
    .map(({ labelKey, ...item }) => ({ ...item, label: t(labelKey) }));
  const activeMenu = visibleMenu.find((item) =>
    item.key === '/' ? location.pathname === '/' : location.pathname.startsWith(item.key),
  );
  const current = activeMenu?.label || t('nav.dashboard');

  function removeNotification(id: string) {
    setRemoving((currentIds) => [...currentIds, id]);
    window.setTimeout(() => {
      notifications.remove(id);
      setRemoving((currentIds) => currentIds.filter((currentId) => currentId !== id));
    }, 220);
  }

  function clearNotifications() {
    const ids = notifications.items.map((item) => item.id);
    setRemoving(ids);
    window.setTimeout(() => {
      notifications.clear();
      setRemoving([]);
    }, 220);
  }

  const notificationContent = (
    <div className="notification-popover">
      {notifications.items.length === 0 ? (
        <EmptyText />
      ) : (
        <div className="notification-list">
          {notifications.items.map((item) => (
            <div
              className={`notification-item ${item.level} ${removing.includes(item.id) ? 'is-removing' : ''}`}
              key={item.id}
            >
              <div className="notification-item-copy">
                <strong>{item.title}</strong>
                <span>{item.message}</span>
              </div>
              <Button
                type="text"
                size="small"
                icon={<X size={14} />}
                aria-label={t('notifications.clearOne', { title: item.title })}
                onClick={() => removeNotification(item.id)}
              />
            </div>
          ))}
        </div>
      )}
      {notifications.items.length > 0 && (
        <Button type="link" onClick={clearNotifications}>
          {t('notifications.clearAll')}
        </Button>
      )}
    </div>
  );

  return (
    <Layout
      className={`app-shell ${theme}`}
      style={{
        '--app-accent': token.colorPrimary,
        '--app-accent-soft': token.colorPrimaryBg,
        '--app-border': token.colorBorderSecondary,
        '--app-text': token.colorText,
        '--app-text-secondary': token.colorTextSecondary,
        '--app-surface': token.colorBgContainer,
        '--app-surface-secondary': token.colorFillAlter,
        '--app-danger': token.colorError,
      } as CSSProperties}
    >
      {isFetching + isMutating > 0 ? <LoadingBar /> : null}
      <NotificationToastViewport />
      <header className="topbar">
        <Button
          type="text"
          icon={<MenuIcon />}
          onClick={() => setOpen(true)}
          aria-label={t('nav.open')}
        />
        <strong className="topbar-brand">{t('common.appName')}</strong>
        <span className="crumb">/ {current} · {auth.user?.real_name || auth.user?.username}</span>
        <Space className="top-actions">
          <Popover
            trigger="click"
            placement="bottomRight"
            content={notificationContent}
            title={t('notifications.title')}
          >
            <Badge dot={notifications.items.length > 0} className="notification-badge">
              <Button type="text" icon={<Bell />} aria-label={t('notifications.bell')} />
            </Badge>
          </Popover>
        </Space>
      </header>
      <AppBackground className="workspace-background" />
      <Drawer
        placement="left"
        open={open}
        onClose={() => setOpen(false)}
        closable={false}
        title={<span className="drawer-brand">{t('common.appName')}</span>}
        rootClassName={`app-drawer ${theme}`}
        rootStyle={{
          '--app-accent': token.colorPrimary,
          '--app-accent-soft': token.colorPrimaryBg,
        } as CSSProperties}
        styles={{
          wrapper: {
            backdropFilter: 'none',
          },
          content: {
            background: theme === 'dark'
              ? 'rgba(28, 16, 27, 0.75)'
              : 'rgba(255, 255, 255, 0.75)',
            backdropFilter: 'blur(28px) saturate(145%)',
            border: theme === 'dark'
              ? '1px solid rgba(179, 0, 116, 0.25)'
              : '1px solid rgba(255, 255, 255, 0.3)',
          },
        }}
      >
        <Menu
          mode="inline"
          selectedKeys={activeMenu ? [activeMenu.key] : []}
          items={visibleMenu}
          onClick={({ key }) => {
            navigate(key);
            setOpen(false);
          }}
        />
      </Drawer>
      <main className="workspace">
        <Suspense fallback={<LoadingBar />}><Outlet /></Suspense>
      </main>
    </Layout>
  );
}
