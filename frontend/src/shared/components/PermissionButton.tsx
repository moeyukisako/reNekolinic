import type { ButtonProps } from 'antd';
import { Button } from 'antd';
import { useAuth } from '../../stores';

type PermissionButtonProps = ButtonProps & { permission?: string; hideWhenDenied?: boolean };

export function PermissionButton({ permission, hideWhenDenied = false, disabled, ...props }: PermissionButtonProps) {
  const permissions = useAuth((state) => state.user?.permissions || []);
  const allowed = !permission || permissions.includes(permission);
  if (!allowed && hideWhenDenied) return null;
  return <Button {...props} disabled={disabled || !allowed} />;
}
