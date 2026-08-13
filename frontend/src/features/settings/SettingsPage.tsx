import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  App,
  Button,
  Checkbox,
  Dropdown,
  Form,
  Image,
  Input,
  Modal,
  Select,
  Slider,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
} from 'antd';
import type { TableColumnsType } from 'antd';
import {
  LockKeyhole,
  LogOut,
  Palette,
  Save,
  ShieldCheck,
  ChevronDown,
  Download,
  Images,
  RotateCw,
  Upload as UploadIcon,
  UserPlus,
  UserRound,
  Users,
  Info,
  FileText,
  Printer,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { endpoints } from '../../api/endpoints';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';
import { EmptyText } from '../../shared/components/EmptyText';
import { useAuth, usePreferences } from '../../stores';
import type { User } from '../../stores';

type PermissionCatalog = {
  permissions: string[];
  role_defaults: Record<string, string[]>;
};

type CreateUserValues = {
  username: string;
  real_name: string;
  role: 'doc' | 'nurse';
  password: string;
  confirm_password: string;
  permissions: string[];
};

type SettingsSection = 'appearance' | 'account' | 'users' | 'print' | 'security' | 'logs' | 'about';
type LogFile = { name: string; date: string; size_bytes: number; modified_at: number };

type BackgroundItem = { name: string; url: string };

export function SettingsPage() {
  const { t } = useTranslation();
  const user = useAuth((state) => state.user);
  const clearAuth = useAuth((state) => state.clear);
  const refreshToken = useAuth((state) => state.refreshToken);
  const navigate = useNavigate();
  const { message } = App.useApp();
  const queryClient = useQueryClient();
  const {
    theme,
    language,
    pageSize,
    backgroundImage,
    backgroundBlur,
    backgroundOverlayStrength,
    backgroundRotationImages,
    backgroundRotationEnabled,
    backgroundRotationInterval,
    setTheme,
    setLanguage,
    setPageSize,
    setBackgroundImage,
    setBackgroundBlur,
    setBackgroundOverlayStrength,
    setBackgroundRotationImages,
    setBackgroundRotationEnabled,
    setBackgroundRotationInterval,
  } = usePreferences();
  const canManageUsers = user?.role === 'admin';
  const [activeSection, setActiveSection] = useState<SettingsSection>('appearance');
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [selectedGallery, setSelectedGallery] = useState<string[]>(backgroundRotationImages);
  const [permissionTarget, setPermissionTarget] = useState<User | null>(null);
  const [passwordForm] = Form.useForm<{
    current_password: string;
    new_password: string;
    confirm_password: string;
  }>();
  const [createForm] = Form.useForm<CreateUserValues>();
  const [permissionForm] = Form.useForm<{ permissions: string[] }>();

  useQuery({
    queryKey: ['preferences'],
    queryFn: async () => (await api.get('/auth/preferences')).data,
  });
  const users = useQuery({
    queryKey: ['managed-users'],
    queryFn: async () => (await api.get('/users', { params: { page_size: 100 } })).data,
    enabled: canManageUsers,
  });
  const permissionCatalog = useQuery<PermissionCatalog>({
    queryKey: ['permission-options'],
    queryFn: async () => (await api.get('/users/permission-options')).data,
    enabled: canManageUsers,
  });
  const backgrounds = useQuery<{ items: BackgroundItem[] }>({
    queryKey: ['background-gallery'],
    queryFn: async () => (await api.get('/backgrounds')).data,
  });
  const serviceHealth = useQuery<{ status: string; database: string; version: string }>({
    queryKey: ['service-health'],
    queryFn: async () => (await api.get('/system/health')).data,
    enabled: activeSection === 'about',
    retry: 1,
  });
  const versionInfo = useQuery<{ current_version: string; latest_version: string; update_available: boolean; repository: string; release_url: string }>({
    queryKey: ['version-information'],
    queryFn: async () => (await api.get('/system/version')).data,
    enabled: activeSection === 'about',
  });
  const logFiles = useQuery<{ items: LogFile[] }>({
    queryKey: ['system-log-files'],
    queryFn: async () => (await api.get('/system/logs/files')).data,
    enabled: activeSection === 'logs' && canManageUsers,
  });
  const clinicProfile = useQuery<{
    clinic_name: string;
    license_no: string;
    address: string;
    phone: string;
    logo_path?: string | null;
    document_language: string;
    receipt_footer_note: string;
  }>({
    queryKey: ['clinic-profile'],
    queryFn: async () => (await api.get(endpoints.printing.clinicProfile)).data,
    enabled: activeSection === 'print' && canManageUsers,
  });

  const downloadLogFile = async (file: LogFile) => {
    try {
      const response = await api.get(`/system/logs/files/${encodeURIComponent(file.name)}`, { responseType: 'blob' });
      const url = URL.createObjectURL(response.data);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = file.name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch {
      message.error(t('settings.logDownloadFailed', { defaultValue: 'Log download failed.' }));
    }
  };

  const savePreferences = useMutation({
    mutationFn: async (values: Record<string, string | number>) => (
      await api.patch('/auth/preferences', values)
    ).data,
    onSuccess: (data) => {
      setTheme(data.theme);
      setLanguage(data.language);
      setPageSize(data.page_size);
      void queryClient.invalidateQueries({ queryKey: ['preferences'] });
      message.success(t('settings.preferencesSaved'));
    },
    onError: () => message.error(t('settings.preferencesFailed')),
  });
  const changePassword = useMutation({
    mutationFn: async (values: { current_password: string; new_password: string }) => (
      api.post('/auth/change-password', values)
    ),
    onSuccess: () => {
      message.success(t('settings.passwordChanged'));
      setPasswordOpen(false);
      passwordForm.resetFields();
      clearAuth();
      navigate('/login', { replace: true });
    },
    onError: () => message.error(t('settings.passwordFailed')),
  });
  const logout = useMutation({
    mutationFn: async () => api.post('/auth/logout', { refresh_token: refreshToken }),
    onSettled: () => {
      clearAuth();
      navigate('/login', { replace: true });
    },
  });
  const createUser = useMutation({
    mutationFn: async ({ confirm_password: _confirmation, ...values }: CreateUserValues) => (
      await api.post('/users', values)
    ).data,
    onSuccess: () => {
      setCreateOpen(false);
      createForm.resetFields();
      void queryClient.invalidateQueries({ queryKey: ['managed-users'] });
      message.success(t('settings.userCreated'));
    },
    onError: () => message.error(t('settings.userCreateFailed')),
  });
  const updateStatus = useMutation({
    mutationFn: async ({ id, is_active }: { id: string; is_active: boolean }) => (
      await api.patch(`/users/${id}/status`, { is_active })
    ).data,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['managed-users'] });
      message.success(t('settings.userStatusUpdated'));
    },
    onError: () => message.error(t('settings.userStatusFailed')),
  });
  const updatePermissions = useMutation({
    mutationFn: async (values: { permissions: string[] }) => (
      await api.patch(`/users/${permissionTarget?.id}/permissions`, values)
    ).data,
    onSuccess: () => {
      setPermissionTarget(null);
      permissionForm.resetFields();
      void queryClient.invalidateQueries({ queryKey: ['managed-users'] });
      message.success(t('settings.permissionsUpdated'));
    },
    onError: () => message.error(t('settings.permissionsFailed')),
  });
  const uploadBackground = useMutation({
    mutationFn: async (file: File) => {
      const body = new FormData();
      body.append('file', file);
      return (await api.post<BackgroundItem>('/backgrounds', body)).data;
    },
    onSuccess: (item) => {
      void queryClient.invalidateQueries({ queryKey: ['background-gallery'] });
      setBackgroundImage(item.url);
      message.success(t('settings.backgroundUploaded'));
    },
    onError: () => message.error(t('settings.backgroundUploadFailed')),
  });
  const deleteBackgrounds = useMutation({
    mutationFn: async (urls: string[]) => Promise.all(urls.map((url) => api.delete(`/backgrounds/${encodeURIComponent(url.split('/').pop() || url)}`))),
    onSuccess: (_result, urls) => {
      void queryClient.invalidateQueries({ queryKey: ['background-gallery'] });
      const deleted = new Set(urls);
      const remaining = backgroundRotationImages.filter((url) => !deleted.has(url));
      setBackgroundRotationImages(remaining);
      if (backgroundImage && deleted.has(backgroundImage)) setBackgroundImage(remaining[0] || '');
      setSelectedGallery([]);
      message.success(t('settings.backgroundDeleted'));
    },
    onError: () => message.error(t('settings.backgroundDeleteFailed')),
  });
  const updateClinicProfile = useMutation({
    // PUT replaces the whole profile, but the form has no logo field. Carrying the
    // loaded logo_path through keeps a save from clearing an uploaded logo.
    mutationFn: async (values: Record<string, string>) => (
      await api.put(endpoints.printing.clinicProfile, { logo_path: clinicProfile.data?.logo_path ?? null, ...values })
    ).data,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['clinic-profile'] });
      void queryClient.invalidateQueries({ queryKey: ['print-provider'] });
      message.success(t('settings.clinicProfileSaved'));
    },
    onError: () => message.error(t('settings.clinicProfileFailed')),
  });

  const updatePreference = (values: Record<string, string | number>) => {
    savePreferences.mutate(values);
  };
  const openGallery = () => {
    setSelectedGallery(backgroundRotationImages);
    setGalleryOpen(true);
  };
  const applyGallerySelection = () => {
    if (selectedGallery.length !== 1) return;
    setBackgroundRotationImages(selectedGallery);
    setBackgroundImage(selectedGallery[0]);
    setGalleryOpen(false);
    message.success(t('settings.backgroundApplied'));
  };
  const permissionLabel = (permission: string) => t(
    `settings.permissionLabels.${permission.replace(':', '_')}`,
    { defaultValue: permission },
  );
  const roleLabel = (role: string) => t(`settings.roles.${role}`, { defaultValue: role });
  const permissionOptions = (permissionCatalog.data?.permissions || []).map((permission) => ({
    label: permissionLabel(permission),
    value: permission,
  }));

  const userColumns: TableColumnsType<User> = [
    {
      title: t('settings.userAccount'),
      key: 'account',
      width: 380,
      render: (_, record) => (
        <div className="managed-user-account">
          <strong>{record.real_name}</strong>
          <span>@{record.username}</span>
          <span>{record.id}</span>
        </div>
      ),
    },
    {
      title: t('settings.role'),
      dataIndex: 'role',
      width: 130,
      render: (role: string) => <Tag>{roleLabel(role)}</Tag>,
    },
    {
      title: t('settings.status'),
      dataIndex: 'is_active',
      width: 140,
      render: (isActive: boolean, record) => (
        <Switch
          checked={isActive}
          disabled={record.id === user?.id || updateStatus.isPending}
          checkedChildren={t('settings.active')}
          unCheckedChildren={t('settings.inactive')}
          onChange={(checked) => updateStatus.mutate({ id: record.id, is_active: checked })}
        />
      ),
    },
    {
      title: t('common.actions'),
      key: 'actions',
      width: 96,
      align: 'center',
      render: (_, record) => record.role === 'admin' ? null : (
        <Tooltip title={t('settings.editPermissions')}>
          <Button
            type="text"
            icon={<ShieldCheck size={17} />}
            aria-label={t('settings.editPermissions')}
            onClick={() => {
              setPermissionTarget(record);
              permissionForm.setFieldsValue({ permissions: record.permissions });
            }}
          />
        </Tooltip>
      ),
    },
  ];

  return (
    <div className="page-content settings-page">
      <div className="settings-frame">
        <aside className="settings-sidebar">
          <div className="settings-sidebar-heading">
            <Typography.Title level={4}>{t('settings.title')}</Typography.Title>
            <Typography.Text type="secondary">@{user?.username}</Typography.Text>
          </div>
          <nav className="settings-nav" aria-label={t('settings.sections')}>
            <button
              type="button"
              className={activeSection === 'appearance' ? 'active' : ''}
              onClick={() => setActiveSection('appearance')}
            >
              <Palette size={18} />
              <span>{t('settings.display')}</span>
            </button>
            <button
              type="button"
              className={activeSection === 'account' ? 'active' : ''}
              onClick={() => setActiveSection('account')}
            >
              <UserRound size={18} />
              <span>{t('settings.account')}</span>
            </button>
            {canManageUsers ? (
              <button
                type="button"
                className={activeSection === 'users' ? 'active' : ''}
                onClick={() => setActiveSection('users')}
              >
                <Users size={18} />
                <span>{t('settings.userManagement')}</span>
              </button>
            ) : null}
            {canManageUsers ? (
              <button
                type="button"
                className={activeSection === 'print' ? 'active' : ''}
                onClick={() => setActiveSection('print')}
              >
                <Printer size={18} />
                <span>{t('settings.print')}</span>
              </button>
            ) : null}
            {canManageUsers ? (
              <button type="button" className={activeSection === 'logs' ? 'active' : ''} onClick={() => setActiveSection('logs')}>
                <FileText size={18} />
                <span>{t('settings.logs', { defaultValue: 'Logs' })}</span>
              </button>
            ) : null}
            <button
              type="button"
              className={activeSection === 'security' ? 'active' : ''}
              onClick={() => setActiveSection('security')}
            >
              <ShieldCheck size={18} />
              <span>{t('settings.security')}</span>
            </button>
            <button
              type="button"
              className={activeSection === 'about' ? 'active' : ''}
              onClick={() => setActiveSection('about')}
            >
              <Info size={18} />
              <span>{t('settings.about')}</span>
            </button>
          </nav>
        </aside>

        <main className="settings-main">
          {activeSection === 'appearance' ? (
            <section className="settings-section">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.display')}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.displayDescription')}</Typography.Text>
              </div>
              <div className="settings-row">
                <div>
                  <strong>{t('settings.theme')}</strong>
                  <Typography.Text type="secondary">{t('settings.themeDescription')}</Typography.Text>
                </div>
                <Dropdown
                  trigger={['click']}
                  menu={{
                    selectedKeys: [theme],
                    items: [
                      { key: 'light', label: t('settings.light') },
                      { key: 'dark', label: t('settings.dark') },
                    ],
                    onClick: ({ key }) => {
                      const value = key as 'light' | 'dark';
                      setTheme(value);
                      updatePreference({ theme: value });
                    },
                  }}
                >
                  <Button>{theme === 'dark' ? t('settings.dark') : t('settings.light')} <ChevronDown size={14} /></Button>
                </Dropdown>
              </div>
              <div className="settings-row">
                <div>
                  <strong>{t('settings.language')}</strong>
                  <Typography.Text type="secondary">{t('settings.languageDescription')}</Typography.Text>
                </div>
                <Dropdown
                  trigger={['click']}
                  menu={{
                    selectedKeys: [language],
                    items: [
                      { key: 'zh-CN', label: t('common.languageChinese') },
                      { key: 'en-US', label: t('common.languageEnglish') },
                      { key: 'ja-JP', label: t('common.languageJapanese') },
                    ],
                    onClick: ({ key }) => {
                      const next = key as 'zh-CN' | 'en-US' | 'ja-JP';
                      setLanguage(next);
                      updatePreference({ language: next });
                    },
                  }}
                >
                  <Button>{language === 'zh-CN' ? t('common.languageChinese') : language === 'ja-JP' ? t('common.languageJapanese') : t('common.languageEnglish')} <ChevronDown size={14} /></Button>
                </Dropdown>
              </div>
              <div className="settings-row">
                <div>
                  <strong>{t('settings.pageSize')}</strong>
                  <Typography.Text type="secondary">{t('settings.pageSizeDescription')}</Typography.Text>
                </div>
                <Select
                  value={pageSize}
                  options={[10, 20, 50, 100].map((value) => ({ label: String(value), value }))}
                  onChange={(value) => {
                    setPageSize(value);
                    updatePreference({ page_size: value });
                  }}
                />
              </div>
              <div className="settings-row settings-row-wide-control">
                <div>
                  <strong>{t('settings.backgroundImage')}</strong>
                  <Typography.Text type="secondary">{t('settings.backgroundImageDescription')}</Typography.Text>
                </div>
                <div className="background-image-controls">
                  <Upload
                    disabled={!canManageUsers}
                    accept="image/*"
                    showUploadList={false}
                    beforeUpload={(file) => {
                      uploadBackground.mutate(file);
                      return false;
                    }}
                  >
                    <Button icon={<UploadIcon size={15} />} loading={uploadBackground.isPending}>
                      {t('settings.uploadBackground')}
                    </Button>
                  </Upload>
                  <Button icon={<Images size={15} />} onClick={openGallery}>
                    {t('settings.openBackgroundGallery')}
                  </Button>
                  <Typography.Text className="background-current-image" type="secondary">
                    {backgroundImage ? t('settings.backgroundImageSelected') : t('settings.backgroundImageNone')}
                  </Typography.Text>
                </div>
              </div>
              <div className="settings-row settings-row-wide-control">
                <div>
                  <strong>{t('settings.backgroundBlur')}</strong>
                  <Typography.Text type="secondary">{t('settings.backgroundBlurDescription')}</Typography.Text>
                </div>
                <Slider className="settings-slider" min={0} max={48} value={backgroundBlur} onChange={setBackgroundBlur} />
              </div>
              <div className="settings-row settings-row-wide-control">
                <div>
                  <strong>{t('settings.backgroundOverlayStrength')}</strong>
                  <Typography.Text type="secondary">{t('settings.backgroundOverlayStrengthDescription')}</Typography.Text>
                </div>
                <Slider className="settings-slider" min={0} max={80} value={backgroundOverlayStrength} onChange={setBackgroundOverlayStrength} />
              </div>
            </section>
          ) : null}

          {activeSection === 'account' ? (
            <section className="settings-section">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.account')}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.accountDescription')}</Typography.Text>
              </div>
              <div className="settings-account">
                <div className="settings-account-row"><span>{t('settings.userId')}</span><strong>{user?.id}</strong></div>
                <div className="settings-account-row"><span>{t('settings.username')}</span><strong>{user?.username}</strong></div>
                <div className="settings-account-row"><span>{t('settings.name')}</span><strong>{user?.real_name}</strong></div>
                <div className="settings-account-row"><span>{t('settings.role')}</span><strong>{roleLabel(user?.role || '')}</strong></div>
                <div className="settings-account-row"><span>{t('settings.permissions')}</span><div className="current-permissions">{user?.permissions?.map((permission) => <Tag key={permission}>{permissionLabel(permission)}</Tag>)}</div></div>
              </div>
            </section>
          ) : null}

          {activeSection === 'users' && canManageUsers ? (
            <section className="settings-section settings-users">
              <div className="settings-main-header settings-users-header">
                <div>
                  <Typography.Title level={3}>{t('settings.userManagement')}</Typography.Title>
                  <Typography.Text type="secondary">{t('settings.userManagementDescription')}</Typography.Text>
                </div>
                <Button
                  type="primary"
                  icon={<UserPlus size={16} />}
                  onClick={() => {
                    const role = 'doc';
                    createForm.setFieldsValue({
                      role,
                      permissions: permissionCatalog.data?.role_defaults[role] || [],
                    });
                    setCreateOpen(true);
                  }}
                >
                  {t('settings.registerUser')}
                </Button>
              </div>
              <Table<User>
                rowKey="id"
                columns={userColumns}
                dataSource={users.data?.items || []}
                locale={{ emptyText: <EmptyText /> }}
                pagination={{
                  pageSize,
                  showSizeChanger: false,
                  hideOnSinglePage: true,
                }}
                scroll={{ x: 746 }}
              />
            </section>
          ) : null}

          {activeSection === 'print' && canManageUsers ? (
            <section className="settings-section settings-print">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.print')}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.printDescription')}</Typography.Text>
              </div>
              <Form
                layout="vertical"
                className="clinic-profile-form"
                // The profile arrives after mount and `initialValues` is only read
                // once, so the form is remounted when the query resolves.
                key={clinicProfile.dataUpdatedAt}
                initialValues={clinicProfile.data || {}}
                onFinish={(values) => updateClinicProfile.mutate(values)}
              >
                <Form.Item name="clinic_name" label={t('settings.clinicName')} rules={[{ required: true }]}>
                  <Input />
                </Form.Item>
                <Form.Item name="license_no" label={t('settings.licenseNo')} rules={[{ required: true }]}>
                  <Input />
                </Form.Item>
                <Form.Item name="address" label={t('settings.address')} rules={[{ required: true }]}>
                  <Input.TextArea rows={2} />
                </Form.Item>
                <Form.Item name="phone" label={t('settings.phone')} rules={[{ required: true }]}>
                  <Input />
                </Form.Item>
                <Form.Item name="document_language" label={t('settings.documentLanguage')} rules={[{ required: true }]}>
                  <Select
                    options={[
                      { label: t('common.languageChinese'), value: 'zh-CN' },
                      { label: t('common.languageEnglish'), value: 'en-US' },
                      { label: t('common.languageJapanese'), value: 'ja-JP' },
                    ]}
                  />
                </Form.Item>
                <Form.Item name="receipt_footer_note" label={t('settings.receiptFooterNote')}>
                  <Input.TextArea rows={2} placeholder={t('settings.receiptFooterNotePlaceholder')} />
                </Form.Item>
                <Form.Item>
                  <Button type="primary" htmlType="submit" icon={<Save size={16} />} loading={updateClinicProfile.isPending}>
                    {t('common.save')}
                  </Button>
                </Form.Item>
              </Form>
            </section>
          ) : null}

          {activeSection === 'security' ? (
            <section className="settings-section">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.security')}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.securityDescription')}</Typography.Text>
              </div>
              <div className="settings-security-actions">
                <Button icon={<LockKeyhole size={16} />} onClick={() => setPasswordOpen(true)}>
                  {t('settings.password')}
                </Button>
                <Button danger icon={<LogOut size={16} />} disabled={logout.isPending} onClick={() => logout.mutate()}>
                  {t('settings.logout')}
                </Button>
              </div>
            </section>
          ) : null}

          {activeSection === 'logs' && canManageUsers ? (
            <section className="settings-section settings-logs">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.logs', { defaultValue: 'Application logs' })}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.logsDescription', { defaultValue: 'Recent structured logs retained in the logs directory.' })}</Typography.Text>
              </div>
              <Table<LogFile>
                rowKey="name"
                loading={logFiles.isLoading}
                dataSource={logFiles.data?.items || []}
                locale={{ emptyText: <EmptyText /> }}
                pagination={false}
                columns={[
                  { title: t('settings.logFileName', { defaultValue: 'Log file' }), dataIndex: 'name', ellipsis: true },
                  { title: t('settings.logDate', { defaultValue: 'Date' }), dataIndex: 'date', width: 150 },
                  { title: t('settings.logSize', { defaultValue: 'Size' }), dataIndex: 'size_bytes', width: 130, render: (value: number) => `${(value / 1024).toFixed(1)} KB` },
                  { title: t('settings.logUpdated', { defaultValue: 'Updated' }), dataIndex: 'modified_at', width: 220, render: (value: number) => new Date(value * 1000).toLocaleString() },
                  { title: t('settings.logDownload', { defaultValue: 'Download' }), key: 'download', width: 130, render: (_value: unknown, file: LogFile) => <Button icon={<Download size={15} />} onClick={() => void downloadLogFile(file)}>{t('settings.logDownload', { defaultValue: 'Download' })}</Button> },
                ]}
              />
            </section>
          ) : null}

          {activeSection === 'about' ? (
            <section className="settings-section settings-about">
              <div className="settings-main-header">
                <Typography.Title level={3}>{t('settings.about')}</Typography.Title>
                <Typography.Text type="secondary">{t('settings.aboutDescription')}</Typography.Text>
              </div>
              <div className="settings-about-grid">
                <div className="settings-about-card"><strong>{t('settings.aboutProduct')}</strong><span>Nekolinic</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutVersion')}</strong><span>{versionInfo.data?.current_version || import.meta.env.VITE_APP_VERSION || '0.1.0'}</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutUpdate')}</strong><a href={versionInfo.data?.release_url || 'https://github.com/moeyukisako/reNekolinic/releases'} target="_blank" rel="noreferrer">{versionInfo.data?.update_available ? t('settings.aboutUpdateAvailable', { version: versionInfo.data.latest_version }) : t('settings.aboutUpToDate')}</a></div>
                <div className="settings-about-card"><strong>{t('settings.aboutService')}</strong><span className={serviceHealth.data?.status === 'ok' ? 'about-status-ok' : 'about-status-degraded'}>{serviceHealth.isPending ? t('settings.aboutChecking') : serviceHealth.data?.status === 'ok' ? t('settings.aboutOnline') : t('settings.aboutOffline')}</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutDatabase')}</strong><span className={serviceHealth.data?.database === 'ok' ? 'about-status-ok' : 'about-status-degraded'}>{serviceHealth.isPending ? t('settings.aboutChecking') : serviceHealth.data?.database === 'ok' ? t('settings.aboutConnected') : t('settings.aboutUnavailable')}</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutEnvironment')}</strong><span>{import.meta.env.MODE}</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutStack')}</strong><span>React · Vite · FastAPI · PostgreSQL</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutSecurity')}</strong><span>{t('settings.aboutSecurityValue')}</span></div>
                <div className="settings-about-card"><strong>{t('settings.aboutRepository')}</strong><a href="https://github.com/moeyukisako/reNekolinic" target="_blank" rel="noreferrer">moeyukisako/reNekolinic</a></div>
                <div className="settings-about-card"><strong>{t('settings.aboutCopyright')}</strong><span>© {new Date().getFullYear()} moeyukisako</span></div>
              </div>
            </section>
          ) : null}
        </main>
      </div>

      <Modal
        className="background-gallery-modal"
        title={t('settings.backgroundGallery')}
        open={galleryOpen}
        width={860}
        onCancel={() => setGalleryOpen(false)}
        onOk={applyGallerySelection}
        okText={t('settings.applyBackground')}
        okButtonProps={{ disabled: selectedGallery.length !== 1 }}
        footer={(_, { OkBtn, CancelBtn }) => (
          <div className="background-gallery-footer">
            <Button
              danger
              disabled={!canManageUsers || selectedGallery.length === 0 || deleteBackgrounds.isPending}
              onClick={() => deleteBackgrounds.mutate(selectedGallery)}
            >
              {t('settings.deleteSelectedBackgrounds')}
            </Button>
            <div className="background-gallery-footer-options">
              <span>{t('settings.backgroundRotation')}</span>
              <Switch
                checked={backgroundRotationEnabled}
                checkedChildren={t('settings.enabled')}
                unCheckedChildren={t('settings.disabled')}
                onChange={setBackgroundRotationEnabled}
              />
              <Select
                size="small"
                aria-label={t('settings.backgroundRotationInterval')}
                value={backgroundRotationInterval}
                options={[1, 5, 10, 30, 60].map((value) => ({ value, label: t('settings.minutes', { count: value }) }))}
                onChange={setBackgroundRotationInterval}
              />
            </div>
            <span />
            <CancelBtn />
            <OkBtn />
          </div>
        )}
      >
        <div className="background-gallery-grid">
          {(backgrounds.data?.items || []).map((item) => (
            <label className={`background-gallery-item ${selectedGallery.includes(item.url) ? 'selected' : ''}`} key={item.url}>
              <Checkbox
                checked={selectedGallery.includes(item.url)}
                onChange={(event) => {
                  const next = event.target.checked
                    ? [...selectedGallery, item.url]
                    : selectedGallery.filter((url) => url !== item.url);
                  setSelectedGallery(next);
                  setBackgroundRotationImages(next);
                }}
              />
              <Image preview src={item.url} alt={item.name} />
              <span>{item.name}</span>
            </label>
          ))}
        </div>
        {(backgrounds.data?.items || []).length === 0 ? <EmptyText /> : null}
        <div className="background-gallery-rotation">
          <RotateCw size={16} />
          <Typography.Text type="secondary">{t('settings.backgroundRotationSelectionHint')}</Typography.Text>
        </div>
      </Modal>

      <Modal
        title={t('settings.password')}
        open={passwordOpen}
        onCancel={() => setPasswordOpen(false)}
        onOk={() => passwordForm.submit()}
        okButtonProps={{ disabled: changePassword.isPending }}
        okText={<><Save size={14} /> {t('common.save')}</>}
      >
        <Form
          form={passwordForm}
          layout="vertical"
          onFinish={({ confirm_password, ...values }) => {
            if (values.new_password !== confirm_password) {
              message.error(t('settings.passwordsMismatch'));
              return;
            }
            changePassword.mutate(values);
          }}
        >
          <Form.Item name="current_password" label={t('settings.currentPassword')} rules={[{ required: true }]}>
            <Input.Password />
          </Form.Item>
          <Form.Item name="new_password" label={t('settings.newPassword')} rules={[{ required: true, min: 8 }]}>
            <Input.Password />
          </Form.Item>
          <Form.Item name="confirm_password" label={t('settings.confirmPassword')} rules={[{ required: true, min: 8 }]}>
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        className="settings-form-modal"
        title={t('settings.registerUser')}
        open={createOpen}
        width={720}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        okButtonProps={{ disabled: createUser.isPending }}
      >
        <Form
          form={createForm}
          layout="vertical"
          className="user-create-form"
          onFinish={(values) => {
            if (values.password !== values.confirm_password) {
              message.error(t('settings.passwordsMismatch'));
              return;
            }
            createUser.mutate(values);
          }}
        >
          <Form.Item name="username" label={t('settings.username')} rules={[{ required: true }]}>
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item name="real_name" label={t('settings.name')} rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="role" label={t('settings.role')} rules={[{ required: true }]}>
            <Select
              options={[
                { label: roleLabel('doc'), value: 'doc' },
                { label: roleLabel('nurse'), value: 'nurse' },
              ]}
              onChange={(role) => createForm.setFieldValue(
                'permissions',
                permissionCatalog.data?.role_defaults[role] || [],
              )}
            />
          </Form.Item>
          <div />
          <Form.Item name="password" label={t('settings.newPassword')} rules={[{ required: true, min: 8 }]}>
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item name="confirm_password" label={t('settings.confirmPassword')} rules={[{ required: true, min: 8 }]}>
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item className="user-permission-field" name="permissions" label={t('settings.permissions')}>
            <Checkbox.Group options={permissionOptions} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        className="settings-form-modal"
        title={t('settings.editPermissionsFor', { name: permissionTarget?.real_name || '' })}
        open={permissionTarget !== null}
        onCancel={() => setPermissionTarget(null)}
        onOk={() => permissionForm.submit()}
        okButtonProps={{ disabled: updatePermissions.isPending }}
      >
        <Form form={permissionForm} layout="vertical" onFinish={(values) => updatePermissions.mutate(values)}>
          <Form.Item name="permissions">
            <Checkbox.Group className="permission-checkboxes" options={permissionOptions} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
