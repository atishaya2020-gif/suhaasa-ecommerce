import { test, expect } from '@playwright/test';
import { loginStaff } from './admin-fixtures.js';

const routes = [
  ['/admin/products/product/workspace/', 'Products'],
  ['/admin/products/category/workspace/', 'Categories'],
  ['/admin/products/inventoryadjustment/workspace/', 'Inventory'],
  ['/admin/orders/order/workspace/', 'Orders'],
];

test('all custom workspaces open for one authenticated staff session', async ({ page }) => {
  await loginStaff(page, routes[0][0]);
  for (const [route, heading] of routes) {
    await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}${route}`);
    await expect(page).not.toHaveURL(/\/admin\/login/);
    await expect(page.getByRole('heading', { name: heading, exact: true }).first()).toBeVisible();
  }
});

test('workspace shell remains usable across required viewports and themes', async ({ page }) => {
  await loginStaff(page, '/admin/products/product/workspace/');
  for (const colorScheme of ['light', 'dark']) {
    for (const width of [375, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme });
      await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/products/product/workspace/`);
      await expect(page.getByRole('heading', { name: 'Products', exact: true }).first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
      await page.goto(`${(process.env.PLAYWRIGHT_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/api\/?$/, '')}/admin/products/category/workspace/`);
      await expect(page.getByRole('heading', { name: 'Categories', exact: true }).first()).toBeVisible();
      await page.reload();
      await expect(page.getByRole('heading', { name: 'Categories', exact: true }).first()).toBeVisible();
    }
  }
});
