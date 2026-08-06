import axios from 'axios';
import { useAuth } from './stores';
export const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1' });
api.interceptors.request.use((config) => { const token = useAuth.getState().accessToken; if (token) config.headers.Authorization = `Bearer ${token}`; return config; });
let refreshing: Promise<string>|null = null;
api.interceptors.response.use((r) => r, async (error) => {
  const original = error.config as (typeof error.config & { _retry?: boolean }) | undefined;
  if (error.response?.status !== 401 || original?._retry) {
    return Promise.reject(error);
  }
  const refresh = useAuth.getState().refreshToken;
  if (!refresh || !original) {
    useAuth.getState().clear();
    return Promise.reject(error);
  }
  original._retry = true;
  refreshing ??= axios.post(`${api.defaults.baseURL}/auth/refresh`, { refresh_token: refresh })
    .then(({ data }) => {
      useAuth.getState().setSession(data.access_token, data.refresh_token);
      return data.access_token as string;
    })
    .finally(() => { refreshing = null; });
  try {
    const token = await refreshing;
    original.headers.Authorization = `Bearer ${token}`;
    return api(original);
  } catch (e) {
    useAuth.getState().clear();
    return Promise.reject(e);
  }
});
