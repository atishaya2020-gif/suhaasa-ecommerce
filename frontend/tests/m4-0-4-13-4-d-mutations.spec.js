import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const API = () => (process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api');

async function ownerApi(page) {
  await loginStaff(page, '/admin/');
  const csrf = await page.request.get(`${API()}/admin/csrf/`);
  expect(csrf.ok()).toBeTruthy();
  return { request: page.request, csrf: (await csrf.json()).csrfToken };
}

async function post(api, path, body) {
  return api.request.post(`${API()}${path}`, {
    data: body,
    headers: { 'X-CSRFToken': api.csrf },
  });
}

async function getJson(api, path) {
  const response = await api.request.get(`${API()}${path}`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

test.describe('M4.0.4.13.4-D mutation persistence', () => {
  test('order transition persists history and rejects invalid and stale updates', async ({ page }) => {
    const api = await ownerApi(page);
    const order = await getJson(api, '/admin/orders/SH-PLAYWRIGHT-MUTATE/');
    expect(order.status).toBe('placed');

    const transition = await post(api, `/admin/orders/${order.order_number}/status/`, {
      status: 'processing', expected_status: 'placed', note: 'Mutation persistence transition',
    });
    expect(transition.status()).toBe(200);
    const updated = await transition.json();
    expect(updated.status).toBe('processing');
    expect(updated.status_history.some(item => item.new_status === 'processing' && item.note === 'Mutation persistence transition')).toBeTruthy();

    const invalid = await post(api, `/admin/orders/${order.order_number}/status/`, {
      status: 'delivered', expected_status: 'processing',
    });
    expect(invalid.status()).toBe(409);
    expect((await getJson(api, `/admin/orders/${order.order_number}/`)).status).toBe('processing');

    const stale = await post(api, `/admin/orders/${order.order_number}/status/`, {
      status: 'shipped', expected_status: 'placed',
    });
    expect(stale.status()).toBe(409);
    const reloaded = await getJson(api, `/admin/orders/${order.order_number}/`);
    expect(reloaded.status).toBe('processing');
    expect(reloaded.status_history.filter(item => item.new_status === 'shipped')).toHaveLength(0);
  });

  test('cancellation does not issue a refund or mutate inventory for a demo order', async ({ page }) => {
    const api = await ownerApi(page);
    const beforeHistory = await getJson(api, '/admin/inventory/history/?search=SH-PLAYWRIGHT-DEMO');
    const before = await getJson(api, '/admin/orders/SH-PLAYWRIGHT-DEMO/');
    expect(before.is_demo_order).toBeTruthy();
    expect(before.payment_status).toBe('pending');

    const response = await post(api, '/admin/orders/SH-PLAYWRIGHT-DEMO/status/', {
      status: 'cancelled', expected_status: 'placed', note: 'Demo cancellation safeguard',
    });
    expect(response.status()).toBe(200);
    const after = await response.json();
    expect(after.status).toBe('cancelled');
    expect(after.payment_status).toBe('pending');
    const afterHistory = await getJson(api, '/admin/inventory/history/?search=SH-PLAYWRIGHT-DEMO');
    expect(afterHistory.count).toBe(beforeHistory.count);
  });

  test('inventory adjustment persists quantity and complete audit history', async ({ page }) => {
    const api = await ownerApi(page);
    const before = await getJson(api, '/admin/inventory/variants/?search=PW-BASE-001-STD');
    const row = before.results.find(item => item.sku === 'PW-BASE-001-STD');
    expect(row).toBeTruthy();
    const note = `Mutation persistence ${Date.now()}`;
    const response = await post(api, `/admin/products/${row.product_slug}/inventory/adjustments/`, {
      variant_id: row.id, quantity_change: 3, reason: 'restock', note,
    });
    expect(response.status()).toBe(201);
    const payload = await response.json();
    expect(payload.variant.stock_quantity).toBe(row.stock_quantity + 3);
    expect(payload.adjustment.quantity_change).toBe(3);
    expect(payload.adjustment.reason).toBe('restock');
    expect(payload.adjustment.note).toBe(note);

    const reloaded = await getJson(api, '/admin/inventory/variants/?search=PW-BASE-001-STD');
    expect(reloaded.results.find(item => item.id === row.id).stock_quantity).toBe(row.stock_quantity + 3);
    const history = await getJson(api, `/admin/inventory/history/?search=${encodeURIComponent(note)}`);
    expect(history.results).toHaveLength(1);
    expect(history.results[0].note).toBe(note);
  });

  test('inventory rejects invalid quantities and unauthorized mutation requests', async ({ page }) => {
    const api = await ownerApi(page);
    const invalid = await post(api, '/admin/products/playwright-base-product/inventory/adjustments/', {
      variant_id: 1, quantity_change: 0, reason: 'restock', note: 'invalid zero',
    });
    expect(invalid.status()).toBe(400);

    const anonymous = await page.request.post(`${API()}/admin/products/playwright-base-product/inventory/adjustments/`, {
      data: { variant_id: 1, quantity_change: 1, reason: 'restock' },
    });
    expect([401, 403]).toContain(anonymous.status());
  });

  test('notification read and mark-all state persists with unread count updates', async ({ page }) => {
    const api = await ownerApi(page);
    const initial = await getJson(api, '/notifications/?limit=50');
    const unread = initial.notifications.filter(item => !item.is_read);
    expect(unread.length).toBeGreaterThanOrEqual(1);
    const target = unread[0];

    const one = await post(api, `/notifications/${target.id}/read/`, {});
    expect(one.status()).toBe(200);
    const afterOne = await getJson(api, '/notifications/?limit=50');
    expect(afterOne.notifications.find(item => item.id === target.id).is_read).toBeTruthy();
    expect(afterOne.unread_count).toBe(initial.unread_count - 1);

    const all = await post(api, '/notifications/read-all/', {});
    expect(all.status()).toBe(200);
    const afterAll = await getJson(api, '/notifications/?limit=50');
    expect(afterAll.unread_count).toBe(0);
    expect(afterAll.notifications.every(item => item.is_read)).toBeTruthy();
  });
});
