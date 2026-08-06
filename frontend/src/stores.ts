import { create } from 'zustand';
import i18n from './i18n';

export type User = {
  id: string;
  username: string;
  real_name: string;
  role: string;
  is_active: boolean;
  permissions: string[];
};

type AuthState = {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
  setSession: (accessToken: string, refreshToken: string, user?: User) => void;
  setUser: (user: User) => void;
  clear: () => void;
};

export const useAuth = create<AuthState>((set) => ({
  accessToken: sessionStorage.getItem('access_token'),
  refreshToken: sessionStorage.getItem('refresh_token'),
  user: null,
  setSession: (accessToken, refreshToken, user) => {
    sessionStorage.setItem('access_token', accessToken);
    sessionStorage.setItem('refresh_token', refreshToken);
    set({ accessToken, refreshToken, user: user ?? null });
  },
  setUser: (user) => set({ user }),
  clear: () => {
    sessionStorage.clear();
    set({ accessToken: null, refreshToken: null, user: null });
  },
}));

type Preferences = {
  theme: 'light' | 'dark';
  language: 'zh-CN' | 'en-US' | 'ja-JP';
  pageSize: number;
  backgroundImage: string;
  backgroundBrightness: number;
  backgroundBlur: number;
  backgroundOverlayStrength: number;
  backgroundRotationImages: string[];
  backgroundRotationEnabled: boolean;
  backgroundRotationInterval: number;
  toggleTheme: () => void;
  setTheme: (theme: Preferences['theme']) => void;
  setLanguage: (language: Preferences['language']) => void;
  setPageSize: (pageSize: number) => void;
  setBackgroundImage: (image: string) => void;
  setBackgroundBrightness: (brightness: number) => void;
  setBackgroundBlur: (blur: number) => void;
  setBackgroundOverlayStrength: (strength: number) => void;
  setBackgroundRotationImages: (images: string[]) => void;
  setBackgroundRotationEnabled: (enabled: boolean) => void;
  setBackgroundRotationInterval: (interval: number) => void;
  setStorageScope: (userId?: string) => void;
};

let preferenceScope = 'anonymous';
const preferenceKey = (key: string) => `nekolinic:${preferenceScope}:${key}`;

function readBackgroundRotationImages(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(preferenceKey('background_rotation_images')) || '[]');
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
  } catch {
    return [];
  }
}

export const usePreferences = create<Preferences>((set) => ({
  theme: (localStorage.getItem(preferenceKey('theme')) as 'light' | 'dark') || 'light',
  language: (localStorage.getItem(preferenceKey('language')) as 'zh-CN' | 'en-US' | 'ja-JP') || 'zh-CN',
  pageSize: Number(localStorage.getItem(preferenceKey('page_size')) || 20),
  backgroundImage: localStorage.getItem(preferenceKey('background_image')) || '/backgrounds/default.png',
  backgroundBrightness: Number(localStorage.getItem(preferenceKey('background_brightness')) || 100),
  backgroundBlur: Number(localStorage.getItem(preferenceKey('background_blur')) ?? import.meta.env.VITE_APP_BACKGROUND_BLUR ?? 0),
  backgroundOverlayStrength: Number(localStorage.getItem(preferenceKey('background_overlay_strength')) || 18),
  backgroundRotationImages: readBackgroundRotationImages(),
  backgroundRotationEnabled: localStorage.getItem(preferenceKey('background_rotation_enabled')) === 'true',
  backgroundRotationInterval: Number(localStorage.getItem(preferenceKey('background_rotation_interval')) || 30),
  toggleTheme: () => set((state) => {
    const theme = state.theme === 'light' ? 'dark' : 'light';
    localStorage.setItem(preferenceKey('theme'), theme);
    return { theme };
  }),
  setTheme: (theme) => { localStorage.setItem(preferenceKey('theme'), theme); set({ theme }); },
  setLanguage: (language) => { localStorage.setItem(preferenceKey('language'), language); void i18n.changeLanguage(language); set({ language }); },
  setPageSize: (pageSize) => { localStorage.setItem(preferenceKey('page_size'), String(pageSize)); set({ pageSize }); },
  setBackgroundImage: (backgroundImage) => { localStorage.setItem(preferenceKey('background_image'), backgroundImage); set({ backgroundImage }); },
  setBackgroundBrightness: (backgroundBrightness) => { localStorage.setItem(preferenceKey('background_brightness'), String(backgroundBrightness)); set({ backgroundBrightness }); },
  setBackgroundBlur: (backgroundBlur) => { localStorage.setItem(preferenceKey('background_blur'), String(backgroundBlur)); set({ backgroundBlur }); },
  setBackgroundOverlayStrength: (backgroundOverlayStrength) => { localStorage.setItem(preferenceKey('background_overlay_strength'), String(backgroundOverlayStrength)); set({ backgroundOverlayStrength }); },
  setBackgroundRotationImages: (backgroundRotationImages) => { localStorage.setItem(preferenceKey('background_rotation_images'), JSON.stringify(backgroundRotationImages)); set({ backgroundRotationImages }); },
  setBackgroundRotationEnabled: (backgroundRotationEnabled) => { localStorage.setItem(preferenceKey('background_rotation_enabled'), String(backgroundRotationEnabled)); set({ backgroundRotationEnabled }); },
  setBackgroundRotationInterval: (backgroundRotationInterval) => { localStorage.setItem(preferenceKey('background_rotation_interval'), String(backgroundRotationInterval)); set({ backgroundRotationInterval }); },
  setStorageScope: (userId) => {
    preferenceScope = userId || 'anonymous';
    set({
      theme: (localStorage.getItem(preferenceKey('theme')) as 'light' | 'dark') || 'light',
      language: (localStorage.getItem(preferenceKey('language')) as 'zh-CN' | 'en-US' | 'ja-JP') || 'zh-CN',
      pageSize: Number(localStorage.getItem(preferenceKey('page_size')) || 20),
      backgroundImage: localStorage.getItem(preferenceKey('background_image')) || '/backgrounds/default.png',
      backgroundBrightness: Number(localStorage.getItem(preferenceKey('background_brightness')) || 100),
      backgroundBlur: Number(localStorage.getItem(preferenceKey('background_blur')) || 0),
      backgroundOverlayStrength: Number(localStorage.getItem(preferenceKey('background_overlay_strength')) || 18),
      backgroundRotationImages: readBackgroundRotationImages(),
      backgroundRotationEnabled: localStorage.getItem(preferenceKey('background_rotation_enabled')) === 'true',
      backgroundRotationInterval: Number(localStorage.getItem(preferenceKey('background_rotation_interval')) || 30),
    });
  },
}));

export type AppNotification = { id: string; title: string; message: string; level: 'info' | 'success' | 'warning' | 'error'; createdAt: string };
type NotificationState = { items: AppNotification[]; push: (notification: Omit<AppNotification, 'id' | 'createdAt'>) => void; remove: (id: string) => void; clear: () => void };

export const useNotifications = create<NotificationState>((set) => ({
  items: [],
  push: (notification) => set((state) => ({ items: [{ ...notification, id: crypto.randomUUID(), createdAt: new Date().toISOString() }, ...state.items].slice(0, 50) })),
  remove: (id) => set((state) => ({ items: state.items.filter((item) => item.id !== id) })),
  clear: () => set({ items: [] }),
}));
