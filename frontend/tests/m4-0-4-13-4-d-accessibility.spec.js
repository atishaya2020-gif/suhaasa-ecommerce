import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { loginStaff } from './admin-fixtures.js';

async function openOwnerApp(page, route = '/') {
  await loginStaff(page, '/admin/');
  await page.goto(`/admin-app${route}`);
  if (route === '/') await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  else await expect(page.getByRole('heading', { name: route === '/orders' ? 'Orders' : 'Inventory' })).toBeVisible();
}

async function scan(page, include) {
  const builder = new AxeBuilder({ page });
  if (include) builder.include(include);
  const results = await builder.analyze();
  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([]);
}

test.describe('M4.0.4.13.4-D owner accessibility checks', () => {
  test('dashboard and navigation have no automated axe violations', async ({ page }) => {
    await openOwnerApp(page);
    await scan(page);
    await expect(page.getByRole('navigation', { name: 'Admin navigation' })).toBeVisible();
  });

  test('Orders dialog has semantics, keyboard Escape and focus restoration', async ({ page }) => {
    await openOwnerApp(page, '/orders');
    const row = page.locator('table tbody tr').first();
    test.skip(!(await row.count()), 'Disposable order fixture was not returned.');
    await row.click();
    const dialog = page.getByRole('dialog', { name: 'Order detail' });
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAttribute('aria-modal', 'true');
    await expect(dialog.getByRole('button', { name: 'Close order details' })).toBeFocused();
    await scan(page, '[role="dialog"]');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(row).toBeFocused();
  });

  test('Inventory tables and adjustment form have no automated axe violations', async ({ page }) => {
    await openOwnerApp(page, '/inventory');
    await scan(page);
    await expect(page.getByRole('table')).toBeVisible();
  });

  test('Notifications dialog has semantics, keyboard Escape and focus restoration', async ({ page }) => {
    await openOwnerApp(page);
    const trigger = page.getByRole('button', { name: /Notifications/ });
    await trigger.click();
    const dialog = page.getByRole('dialog', { name: 'Notifications' });
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAttribute('aria-modal', 'true');
    await expect(dialog.getByRole('button', { name: 'Mark all read' })).toBeFocused();
    await scan(page, '[role="dialog"]');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
  });
});
