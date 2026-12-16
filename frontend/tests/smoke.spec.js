import { test, expect } from '@playwright/test';

test('SVAASA storefront opens and loads products', async ({ page }) => {
  const pageErrors = [];
  const serverErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 500) serverErrors.push(`${response.status()} ${response.url()}`);
  });

  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#root')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Quietly special.' })).toBeVisible();
  await expect(page.locator('article').filter({ has: page.getByRole('heading', { name: 'Ivory Cloud Towel Set' }) }).first()).toBeVisible();

  expect(pageErrors, `Fatal page errors: ${pageErrors.join('; ')}`).toEqual([]);
  expect(serverErrors, `Server errors: ${serverErrors.join('; ')}`).toEqual([]);
});
