import { useState } from 'react';
import { Button, Popover, Typography } from 'antd';
import { Languages } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { api } from '../../api';
import { AppBackground } from '../../shared/components/AppBackground';
import { useAuth, usePreferences } from '../../stores';

const VERSION = '0.1.0';
export function LoginPage() {
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { language, setLanguage } = usePreferences();
  const setSession = useAuth((state) => state.setSession);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: React.FormEvent) { event.preventDefault(); setBusy(true); setError(''); try { const { data } = await api.post('/auth/login', { username, password }); setSession(data.access_token, data.refresh_token); navigate('/'); } catch { setError(t('login.invalid')); } finally { setBusy(false); } }
  return <div className="login-shell"><AppBackground className="login-background" /><section className="login-brand"><Typography.Title>{t('common.appName')}</Typography.Title></section><section className="login-panel"><div className="login-panel-content"><Typography.Title level={2}>{t('login.title')}</Typography.Title><Typography.Paragraph type="secondary">{t('login.hint')}</Typography.Paragraph><form className="login-form" onSubmit={submit}><label htmlFor="username">{t('login.username')}</label><input id="username" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required /><label htmlFor="password">{t('login.password')}</label><input id="password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />{error && <div className="error">{error}</div>}<Button type="primary" htmlType="submit" disabled={busy} block>{t('login.submit')}</Button></form></div><footer className="login-footer"><Popover trigger="click" placement="topLeft" content={<div className="language-menu"><button className={language === 'zh-CN' ? 'active' : ''} onClick={() => setLanguage('zh-CN')}>{t('common.languageChinese')}</button><button className={language === 'en-US' ? 'active' : ''} onClick={() => setLanguage('en-US')}>{t('common.languageEnglish')}</button><button className={language === 'ja-JP' ? 'active' : ''} onClick={() => setLanguage('ja-JP')}>{t('common.languageJapanese')}</button></div>}><Button type="text" icon={<Languages />} aria-label={t('login.language')} /></Popover><span>{t('login.version', { version: VERSION })}</span></footer></section></div>;
}
