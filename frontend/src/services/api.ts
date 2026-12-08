import axios from 'axios';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('uhi_access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && !original?._retry && localStorage.getItem('uhi_refresh_token')) {
      original._retry = true;
      try {
        const refresh = localStorage.getItem('uhi_refresh_token');
        const res = await axios.post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refresh });
        localStorage.setItem('uhi_access_token', res.data.access_token);
        localStorage.setItem('uhi_refresh_token', res.data.refresh_token);
        original.headers.Authorization = `Bearer ${res.data.access_token}`;
        return api(original);
      } catch {
        localStorage.removeItem('uhi_access_token');
        localStorage.removeItem('uhi_refresh_token');
      }
    }
    return Promise.reject(error);
  }
);

export function getAuthImageUrl(path: string): string {
  // Append base URL for backend image routes
  if (path.startsWith('http')) return path;
  if (path.startsWith('/api/v1')) return path;
  return `${API_BASE_URL}${path}`;
}
