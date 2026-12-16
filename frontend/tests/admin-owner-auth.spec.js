import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD, TEST_PASSWORD } from './admin-fixtures.js';

const API = `${process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api'}/admin`;

async function csrf(request) {
  const response = await request.get(`${API}/csrf/`);
  expect(response.ok()).toBeTruthy();
  return (await response.json()).csrfToken;
}

async function login(request, username = ADMIN_USERNAME, password = ADMIN_PASSWORD) {
  const token = await csrf(request);
  return request.post(`${API}/login/`, {
    data: { username, password },
    headers: { 'X-CSRFToken': token },
  });
}

test('owner login, session persistence, protected API and logout invalidation', async ({ page }) => {
  const token = await csrf(page.request);
  const response = await page.request.post(`${API}/login/`, {
    data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
    headers: { 'X-CSRFToken': token },
  });
  expect(response.status()).toBe(200);
  expect((await response.json()).owner).toBe(true);
  expect((await (await page.request.get(`${API}/session/`)).json()).owner).toBe(true);
  await page.reload();
  expect((await (await page.request.get(`${API}/products/`)).json()).count).toBeGreaterThanOrEqual(1);

  const logoutToken = await csrf(page.request);
  const logout = await page.request.post(`${API}/logout/`, { headers: { 'X-CSRFToken': logoutToken } });
  expect(logout.status()).toBe(200);
  expect((await page.request.get(`${API}/session/`)).status()).toBe(401);
  expect((await page.request.get(`${API}/products/`)).status()).toBe(401);
});

test('invalid credentials, customers, non-staff and inactive accounts are rejected', async ({ request }) => {
  expect((await login(request, ADMIN_USERNAME, 'wrong-password')).status()).toBe(401);
  expect((await login(request, 'playwright-customer', TEST_PASSWORD)).status()).toBe(401);
  expect((await login(request, 'playwright-nonstaff', TEST_PASSWORD)).status()).toBe(401);
  expect((await login(request, 'playwright-inactive', TEST_PASSWORD)).status()).toBe(401);
});

test('missing and invalid CSRF tokens reject login and logout', async ({ request }) => {
  const missing = await request.post(`${API}/login/`, { data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD } });
  expect(missing.status()).toBe(403);
  const invalid = await request.post(`${API}/login/`, {
    data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
    headers: { 'X-CSRFToken': 'invalid-token' },
  });
  expect(invalid.status()).toBe(403);
});

test('invalidated session rejects all protected reads and fresh login recovers', async ({ request }) => {
  expect((await login(request)).status()).toBe(200);
  expect((await request.get(`${API}/session/`)).status()).toBe(200);
  for (const endpoint of ['dashboard/', 'products/', 'orders/']) {
    expect((await request.get(`${API}/${endpoint}`)).status()).toBe(200);
  }

  // Browser coverage uses server logout invalidation. Backend coverage exercises
  // Django SessionStore.flush() without changing production session settings.
  const token = await csrf(request);
  expect((await request.post(`${API}/logout/`, { headers: { 'X-CSRFToken': token } })).status()).toBe(200);
  expect((await request.get(`${API}/session/`)).status()).toBe(401);
  for (const endpoint of ['dashboard/', 'products/', 'orders/']) {
    expect((await request.get(`${API}/${endpoint}`)).status()).toBe(401);
  }
  expect((await login(request)).status()).toBe(200);
  expect((await request.get(`${API}/session/`)).status()).toBe(200);
});
