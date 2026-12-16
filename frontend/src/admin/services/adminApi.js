const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    credentials: 'include',
    headers: { Accept: 'application/json', ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  });
  let payload = null;
  try { payload = await response.json(); } catch (_) { /* empty response */ }
  if (!response.ok) {
    const error = new Error(payload?.detail || `Request failed (${response.status})`);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

export async function getCsrf() {
  const payload = await request('/admin/csrf/');
  return payload.csrfToken;
}

export async function login(username, password) {
  const csrfToken = await getCsrf();
  await request('/admin/login/', { method: 'POST', headers: { 'X-CSRFToken': csrfToken }, body: JSON.stringify({ username, password }) });
  return request('/admin/session/');
}

export const getSession = () => request('/admin/session/');
export const logout = async () => request('/admin/logout/', { method: 'POST', headers: { 'X-CSRFToken': await getCsrf() } });
export const getDashboard = (period = 30) => request(`/admin/dashboard/?period=${period}`);
export const getProducts = (query = '') => request(`/admin/products/${query}`);
export const getProduct = (slug) => request(`/admin/products/${encodeURIComponent(slug)}/`);
export const createProduct = async (formData) => request('/admin/products/create/', { method: 'POST', body: formData, headers: { 'X-CSRFToken': await getCsrf() } });
export const getCategories = (query = '') => request(`/admin/categories/${query}`);
export const getOrders = (query = '') => request(`/admin/orders/${query}`);
export const getInventory = (query = '') => request(`/admin/inventory/variants/${query}`);
export const isAuthError = (error) => error?.status === 401 || error?.status === 403;
