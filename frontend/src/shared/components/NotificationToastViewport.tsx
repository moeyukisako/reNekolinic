import { useEffect, useRef, useState } from 'react';
import { CircleAlert, CircleCheck, CircleX, Info } from 'lucide-react';
import { AppNotification, useNotifications } from '../../stores';

const levelIcon = {
  info: <Info size={18} />,
  success: <CircleCheck size={18} />,
  warning: <CircleAlert size={18} />,
  error: <CircleX size={18} />,
};

export function NotificationToastViewport() {
  const items = useNotifications((state) => state.items);
  const [visible, setVisible] = useState<AppNotification[]>([]);
  const seen = useRef(new Set<string>());
  const hydrated = useRef(false);

  useEffect(() => {
    if (!hydrated.current) {
      items.forEach((item) => seen.current.add(item.id));
      hydrated.current = true;
      return;
    }
    const fresh = items.filter((item) => !seen.current.has(item.id));
    if (!fresh.length) return;
    fresh.forEach((item) => {
      seen.current.add(item.id);
      setVisible((current) => [...current.filter((entry) => entry.id !== item.id), item].slice(-4));
      window.setTimeout(() => setVisible((current) => current.filter((entry) => entry.id !== item.id)), 3000);
    });
  }, [items]);

  return <div className="toast-viewport" aria-live="polite">{visible.map((item) => <div className={`toast-item ${item.level}`} key={item.id}><span className="toast-icon">{levelIcon[item.level]}</span><div><strong>{item.title}</strong><span>{item.message}</span></div></div>)}</div>;
}
