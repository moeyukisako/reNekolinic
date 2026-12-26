import { clearRecordDrafts } from './features/patients/recordDrafts';
import { requestId } from './shared/requestId';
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
    set(state => ({ accessToken, refreshToken, user: user ?? state.user }));
  },
  setUser: (user) => set({ user }),
  clear: () => {
    clearRecordDrafts();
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
  backgroundRotationInterval: number;
  toggleTheme: () => void;
  setTheme: (theme: Preferences['theme']) => void;
  setLanguage: (language: Preferences['language']) => void;
  setPageSize: (pageSize: number) => void;
  applyBackgrounds: (images: string[], interval?: number) => void;
  advanceBackground: () => void;
  setBackgroundBrightness: (brightness: number) => void;
  setBackgroundBlur: (blur: number) => void;
  setBackgroundOverlayStrength: (strength: number) => void;
  setStorageScope: (userId?: string) => void;
};

let preferenceScope = 'anonymous';
const preferenceKey = (key: string) => `nekolinic:${preferenceScope}:${key}`;

export const rotationMinutes = [1, 5, 10, 30, 60];

function readBackgrounds() {
  const image = localStorage.getItem(preferenceKey('background_image')) ?? '/backgrounds/default.png';
  const interval = Number(localStorage.getItem(preferenceKey('background_rotation_interval')));
  let images = image ? [image] : [];
  // Older clients stored checkbox selections independently of the applied image.
  if (localStorage.getItem(preferenceKey('background_rotation_enabled')) === 'true') {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem(preferenceKey('background_rotation_images')) || '[]');
      if (Array.isArray(stored)) {
        const valid = [...new Set(stored.filter((url): url is string => typeof url === 'string' && !!url.trim()))];
        if (valid.length) images = valid;
      }
    } catch { /* Keep the fixed background if the saved list is invalid. */ }
  }
  return {
    backgroundImage: images.includes(image) ? image : images[0] ?? '',
    backgroundRotationImages: images,
    backgroundRotationInterval: rotationMinutes.includes(interval) ? interval : 30,
  };
}

export const usePreferences = create<Preferences>((set) => ({
  theme: (localStorage.getItem(preferenceKey('theme')) as 'light' | 'dark') || 'light',
  language: (localStorage.getItem(preferenceKey('language')) as 'zh-CN' | 'en-US' | 'ja-JP') || 'zh-CN',
  pageSize: Number(localStorage.getItem(preferenceKey('page_size')) || 20),
  ...readBackgrounds(),
  backgroundBrightness: Number(localStorage.getItem(preferenceKey('background_brightness')) || 100),
  backgroundBlur: Number(localStorage.getItem(preferenceKey('background_blur')) ?? import.meta.env.VITE_APP_BACKGROUND_BLUR ?? 0),
  backgroundOverlayStrength: Number(localStorage.getItem(preferenceKey('background_overlay_strength')) || 18),
  toggleTheme: () => set((state) => {
    const theme = state.theme === 'light' ? 'dark' : 'light';
    localStorage.setItem(preferenceKey('theme'), theme);
    return { theme };
  }),
  setTheme: (theme) => { localStorage.setItem(preferenceKey('theme'), theme); set({ theme }); },
  setLanguage: (language) => { localStorage.setItem(preferenceKey('language'), language); void i18n.changeLanguage(language); set({ language }); },
  setPageSize: (pageSize) => { localStorage.setItem(preferenceKey('page_size'), String(pageSize)); set({ pageSize }); },
  applyBackgrounds: (images, interval) => set((state) => {
    const selection = [...new Set(images.filter(Boolean))];
    const image = selection.includes(state.backgroundImage) ? state.backgroundImage : selection[0] ?? '';
    const minutes = interval ?? state.backgroundRotationInterval;
    localStorage.setItem(preferenceKey('background_image'), image);
    localStorage.setItem(preferenceKey('background_rotation_images'), JSON.stringify(selection));
    localStorage.setItem(preferenceKey('background_rotation_enabled'), String(selection.length > 1));
    localStorage.setItem(preferenceKey('background_rotation_interval'), String(minutes));
    return { backgroundImage: image, backgroundRotationImages: selection, backgroundRotationInterval: minutes };
  }),
  advanceBackground: () => set(({ backgroundImage, backgroundRotationImages: images }) => {
    if (images.length < 2) return {};
    return { backgroundImage: images[(images.indexOf(backgroundImage) + 1) % images.length] };
  }),
  setBackgroundBrightness: (backgroundBrightness) => { localStorage.setItem(preferenceKey('background_brightness'), String(backgroundBrightness)); set({ backgroundBrightness }); },
  setBackgroundBlur: (backgroundBlur) => { localStorage.setItem(preferenceKey('background_blur'), String(backgroundBlur)); set({ backgroundBlur }); },
  setBackgroundOverlayStrength: (backgroundOverlayStrength) => { localStorage.setItem(preferenceKey('background_overlay_strength'), String(backgroundOverlayStrength)); set({ backgroundOverlayStrength }); },
  setStorageScope: (userId) => {
    preferenceScope = userId || 'anonymous';
    set({
      theme: (localStorage.getItem(preferenceKey('theme')) as 'light' | 'dark') || 'light',
      language: (localStorage.getItem(preferenceKey('language')) as 'zh-CN' | 'en-US' | 'ja-JP') || 'zh-CN',
      pageSize: Number(localStorage.getItem(preferenceKey('page_size')) || 20),
      ...readBackgrounds(),
      backgroundBrightness: Number(localStorage.getItem(preferenceKey('background_brightness')) || 100),
      backgroundBlur: Number(localStorage.getItem(preferenceKey('background_blur')) || 0),
      backgroundOverlayStrength: Number(localStorage.getItem(preferenceKey('background_overlay_strength')) || 18),
    });
  },
}));

export type AppNotification = { id: string; title: string; message: string; level: 'info' | 'success' | 'warning' | 'error'; createdAt: string };
type NotificationState = { items: AppNotification[]; push: (notification: Omit<AppNotification, 'id' | 'createdAt'>) => void; remove: (id: string) => void; clear: () => void };

export const useNotifications = create<NotificationState>((set) => ({
  items: [],
  push: (notification) => set((state) => ({ items: [{ ...notification, id: requestId(), createdAt: new Date().toISOString() }, ...state.items].slice(0, 50) })),
  remove: (id) => set((state) => ({ items: state.items.filter((item) => item.id !== id) })),
  clear: () => set({ items: [] }),
}));
