import axios from 'axios';
import { useAuth } from '../stores';

export const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
});

client.interceptors.request.use((config) => {
  const token = useAuth.getState().accessToken;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

let refreshing: Promise<string> | null = null;
client.interceptors.response.use((response) => response, async (error) => {
  const original = error.config as (typeof error.config & { _retry?: boolean }) | undefined;
  if (error.response?.status !== 401 || original?._retry) return Promise.reject(error);
  const refreshToken = useAuth.getState().refreshToken;
  if (!refreshToken || !original) {
    useAuth.getState().clear();
    return Promise.reject(error);
  }
  original._retry = true;
  refreshing ??= axios.post(`${client.defaults.baseURL}/auth/refresh`, { refresh_token: refreshToken })
    .then(({ data }) => {
      useAuth.getState().setSession(data.access_token, data.refresh_token);
      return data.access_token as string;
    })
    .finally(() => { refreshing = null; });
  try {
    const accessToken = await refreshing;
    original.headers.Authorization = `Bearer ${accessToken}`;
    return client(original);
  } catch (refreshError) {
    useAuth.getState().clear();
    return Promise.reject(refreshError);
  }
});
