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
// Prefer the dedicated analytics report (traffic, acquisition and product data), then
// enrich it with the owner dashboard contract (category and operational sales fields).
// The fallback keeps older deployments working while the reporting endpoint rolls out.
export const getAnalytics = async (period = 30) => {
  let report;
  try {
    report = await request(`/analytics/dashboard/?period=${period}`);
  } catch (error) {
    if (![404, 405].includes(error.status)) throw error;
  }

  const dashboard = await request(`/admin/dashboard/?period=${period}`);
  if (!report) return dashboard;

  return {
    ...dashboard,
    ...report,
    // Preserve dashboard values when both contracts expose the same field; the
    // dashboard is the owner-scoped source for its established commerce totals.
    sales: { ...(report.sales || {}), ...(dashboard.sales || {}) },
    traffic: { ...(dashboard.traffic || {}), ...(report.traffic || {}) },
    products: { ...(dashboard.products || {}), ...(report.products || {}) },
    acquisition: { ...(dashboard.acquisition || {}), ...(report.acquisition || {}) },
    // The admin dashboard remains authoritative for its existing category contract.
    category_revenue: dashboard.category_revenue || report.category_revenue || [],
  };
};
export const getProducts = (query = '') => request(`/admin/products/${query}`);
// Media is sourced from the existing product list/detail contracts; no separate media API is required.
export const getMediaProducts = (query = '') => request(`/admin/products/${query}`);
export const getPayments = (query = '') => request(`/payments/owner/payments/${query}`);
export const getPayment = (id) => request(`/payments/owner/payments/${encodeURIComponent(id)}/`);
export const getRefunds = (query = '') => request(`/payments/owner/refunds/${query}`);
export const getProduct = (slug) => request(`/admin/products/${encodeURIComponent(slug)}/`);
export const getProductForEdit = (slug) => request(`/admin/products/${encodeURIComponent(slug)}/edit/`);
export const updateProduct = async (slug, payload) => request(`/admin/products/${encodeURIComponent(slug)}/`, { method: 'PATCH', body: JSON.stringify(payload), headers: { 'X-CSRFToken': await getCsrf() } });
export const createProduct = async (formData) => request('/admin/products/create/', { method: 'POST', body: formData, headers: { 'X-CSRFToken': await getCsrf() } });
export const createProductVariant = async (slug, payload, idempotencyKey) => request(`/admin/products/${encodeURIComponent(slug)}/variants/`, { method: 'POST', body: JSON.stringify(payload), headers: { 'X-CSRFToken': await getCsrf(), 'Idempotency-Key': idempotencyKey } });
export const updateProductVariant = async (slug, id, payload) => request(`/admin/products/${encodeURIComponent(slug)}/variants/${id}/`, { method: 'PATCH', body: JSON.stringify(payload), headers: { 'X-CSRFToken': await getCsrf() } });
export const setProductVariantActive = async (slug, id, active) => request(`/admin/products/${encodeURIComponent(slug)}/variants/${id}/${active ? 'activate' : 'deactivate'}/`, { method: 'POST', body: JSON.stringify({}), headers: { 'X-CSRFToken': await getCsrf() } });
export const adjustProductInventory = async (slug, payload) => request(`/admin/products/${encodeURIComponent(slug)}/inventory/adjustments/`, { method: 'POST', body: JSON.stringify(payload), headers: { 'X-CSRFToken': await getCsrf() } });
export const uploadProductImage = async (slug, formData) => request(`/admin/products/${encodeURIComponent(slug)}/images/`, { method: 'POST', body: formData, headers: { 'X-CSRFToken': await getCsrf() } });
export const updateProductImage = async (slug, id, payload) => request(`/admin/products/${encodeURIComponent(slug)}/images/${id}/`, { method: 'PATCH', body: JSON.stringify(payload), headers: { 'X-CSRFToken': await getCsrf() } });
export const deleteProductImage = async (slug, id, policy = 'media_library') => request(`/admin/products/${encodeURIComponent(slug)}/images/${id}/`, { method: 'DELETE', headers: { 'X-CSRFToken': await getCsrf(), 'X-Product-Image-Delete-Policy': policy } });
export const setProductImagePrimary = async (slug, id) => request(`/admin/products/${encodeURIComponent(slug)}/images/${id}/primary/`, { method: 'POST', body: JSON.stringify({}), headers: { 'X-CSRFToken': await getCsrf() } });
export const reorderProductImages = async (slug, imageIds) => request(`/admin/products/${encodeURIComponent(slug)}/images/order/`, { method: 'PATCH', body: JSON.stringify({ image_ids: imageIds }), headers: { 'X-CSRFToken': await getCsrf() } });
export const getCategories = (query = '') => request(`/admin/categories/${query}`);
export const getCategory = (id) => request(`/admin/categories/${id}/`);
export const createCategory = async (formData) => request('/admin/categories/', { method: 'POST', body: formData, headers: { 'X-CSRFToken': await getCsrf() } });
export const updateCategory = async (id, formData) => request(`/admin/categories/${id}/`, { method: 'PATCH', body: formData, headers: { 'X-CSRFToken': await getCsrf() } });
export const getOrders = (query = '') => request(`/admin/orders/${query}`);
export const getOrder = (id) => request(`/admin/orders/${encodeURIComponent(id)}/`);
// Customer contracts are read-only owner endpoints. Keep order history separate so
// a customer profile can still render when history is unavailable.
export const getCustomers = (query = '') => request(`/admin/customers/${query}`);
export const getCustomer = (id) => request(`/admin/customers/${encodeURIComponent(id)}/`);
export const getCustomerOrders = (id, query = '') => request(`/admin/customers/${encodeURIComponent(id)}/orders/${query}`);
export const transitionOrder = async (id, status, note = '', expectedStatus) => request(`/admin/orders/${encodeURIComponent(id)}/status/`, { method: 'POST', body: JSON.stringify({ status, note, ...(expectedStatus ? { expected_status: expectedStatus } : {}) }), headers: { 'X-CSRFToken': await getCsrf() } });
export const getInventory = (query = '') => request(`/admin/inventory/variants/${query}`);
export const getInventoryHistory = (query = '') => request(`/admin/inventory/history/${query}`);
export const getNotifications = (limit = 30) => request(`/notifications/?limit=${limit}`);
export const markNotificationRead = async (id) => request(`/notifications/${id}/read/`, { method: 'POST', headers: { 'X-CSRFToken': await getCsrf() } });
export const markAllNotificationsRead = async () => request('/notifications/read-all/', { method: 'POST', headers: { 'X-CSRFToken': await getCsrf() } });
export const globalSearch = (query) => request(`/admin/search/?q=${encodeURIComponent(query)}`);
// Settings and promotion contracts are optional on older deployments; these wrappers keep the
// admin UI same-origin and surface 404s rather than inventing local persistence.
export const getSettings = async () => {
  const rows = await request('/owner/settings/');
  const list = Array.isArray(rows) ? rows : (rows.results || []);
  return { settings: Object.fromEntries(list.map(item => [item.key, item.value])) };
};
export const updateSettings = async (payload) => {
  const headers = { 'X-CSRFToken': await getCsrf() };
  const entries = Object.entries(payload).filter(([key]) => ['store_name', 'support_email', 'currency', 'low_stock_threshold', 'storefront_enabled'].includes(key));
  await Promise.all(entries.map(([key, value]) => request(`/owner/settings/${encodeURIComponent(key)}/`, { method: 'PATCH', body: JSON.stringify({ value }), headers })));
  return getSettings();
};
export const getPromotions = () => request('/marketing/owner/promotions/');
export const createPromotion = async (payload) => request('/marketing/owner/promotions/', { method: 'POST', body: JSON.stringify({ ...payload, discount_type: payload.discount_type === 'percentage' ? 'percentage' : 'fixed', value: payload.discount_value }) , headers: { 'X-CSRFToken': await getCsrf() } });
export const updatePromotion = async (id, payload) => request(`/marketing/owner/promotions/${encodeURIComponent(id)}/`, { method: 'PATCH', body: JSON.stringify({ ...payload, value: payload.discount_value }), headers: { 'X-CSRFToken': await getCsrf() } });
export const deletePromotion = async (id) => request(`/marketing/owner/promotions/${encodeURIComponent(id)}/`, { method: 'DELETE', headers: { 'X-CSRFToken': await getCsrf() } });
export const isAuthError = (error) => error?.status === 401 || error?.status === 403;
