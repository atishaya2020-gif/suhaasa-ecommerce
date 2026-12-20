import { test, expect } from '@playwright/test';

test('analytics posts with a valid CSRF token and rejects an invalid token', async ({ page }) => {
  const csrfRequests = [];
  const analyticsPosts = [];
  page.on('request', request => {
    if (request.url().endsWith('/api/analytics/csrf/')) csrfRequests.push(request);
    if (request.url().endsWith('/api/analytics/track/')) analyticsPosts.push(request);
  });
  const responses = [];
  page.on('response', response => {
    if (response.url().endsWith('/api/analytics/track/')) responses.push(response);
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('button', { name: 'Open cart' })).toBeVisible();
  await expect.poll(() => analyticsPosts.length).toBeGreaterThan(0);
  await expect.poll(() => responses.at(-1)?.status()).toBe(200);
  const token = await page.evaluate(() => document.cookie.split('; ').find(cookie => cookie.startsWith('csrftoken='))?.split('=').slice(1).join('='));
  expect(token).toBeTruthy();
  expect(analyticsPosts.at(-1).headers()['x-csrftoken']).toBeTruthy();
  expect(csrfRequests.length).toBeLessThanOrEqual(1);

  const api = process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api';
  const invalid = await page.evaluate(async (baseUrl) => {
    const response = await fetch(`${baseUrl}/analytics/track/`, {
      method: 'POST', credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': 'invalid-token' },
      body: JSON.stringify({ visitor_id: 'csrf-invalid', session_id: 'csrf-invalid', path: '/' }),
    });
    return response.status;
  }, api);
  expect(invalid).toBe(403);
});
