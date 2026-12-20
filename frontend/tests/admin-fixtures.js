import { expect } from '@playwright/test';

export const ADMIN_USERNAME = process.env.PLAYWRIGHT_ADMIN_USERNAME;
export const ADMIN_PASSWORD = process.env.PLAYWRIGHT_ADMIN_PASSWORD;
export const TEST_PASSWORD = process.env.PLAYWRIGHT_TEST_PASSWORD;
const BACKEND_BASE = process.env.PLAYWRIGHT_API_BASE_URL?.replace(/\/api\/?$/, '') || 'http://127.0.0.1:8001';

export async function loginStaff(page, destination = '/admin/') {
  // Use the application's API login for each test context rather than sharing a
  // mutable Django admin storage state. This keeps logout tests isolated and
  // avoids consuming the HTML admin-login throttle during the full suite.
  await page.context().clearCookies();
  const csrfResponse = await page.request.get(`${BACKEND_BASE}/api/admin/csrf/`);
  expect(csrfResponse.ok()).toBeTruthy();
  const { csrfToken } = await csrfResponse.json();
  const loginResponse = await page.request.post(`${BACKEND_BASE}/api/admin/login/`, {
    data: { username: ADMIN_USERNAME, password: ADMIN_PASSWORD },
    headers: { 'X-CSRFToken': csrfToken },
  });
  expect(loginResponse.status()).toBe(200);
  await page.goto(`${BACKEND_BASE}${destination}`);
  await expect(page).not.toHaveURL(/\/admin\/login/);
}
