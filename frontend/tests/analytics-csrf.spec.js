import { test, expect } from '@playwright/test';

test('analytics bootstraps CSRF and posts a page view', async ({ page }) => {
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
  expect(csrfRequests.length).toBeGreaterThan(0);
  const token = await page.evaluate(() => document.cookie.split('; ').find(cookie => cookie.startsWith('csrftoken='))?.split('=').slice(1).join('='));
  expect(token).toBeTruthy();
  expect(analyticsPosts.at(-1).headers()['x-csrftoken']).toBeTruthy();

  await page.reload();
  await expect.poll(() => analyticsPosts.length).toBeGreaterThan(1);
  expect(csrfRequests.length).toBe(1);
  await expect.poll(() => responses.at(-1)?.status()).toBe(200);
});
