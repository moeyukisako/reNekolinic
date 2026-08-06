import i18n from '../i18n';

export function formatDate(value?: string | null) {
  if (!value) return '-';
  return new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

export function formatMoney(value?: number | string | null) {
  return new Intl.NumberFormat(i18n.language, { style: 'currency', currency: 'CNY' }).format(Number(value || 0));
}

export function shortId(value?: string | null) {
  return value ? `${value.slice(0, 8)}...` : '-';
}
