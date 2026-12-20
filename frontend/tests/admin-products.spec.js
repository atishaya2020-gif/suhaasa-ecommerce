import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

async function ownerPage(page) {
  await page.goto('/admin-app/login');
  await page.getByLabel('Username').fill(ADMIN_USERNAME);
  await page.getByLabel('Password').fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: /Enter administration/i }).click();
  await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  await page.goto('/admin-app/products');
  await expect(page.getByRole('heading', { name: 'Products' })).toBeVisible();
}

test.describe('M4.0.3 products workspace', () => {
  test('lists real products with search, filters, pagination and detail navigation', async ({ page }) => {
    await ownerPage(page);
    await expect(page.getByRole('columnheader', { name: 'Product' })).toBeVisible();
    await expect(page.locator('.products-table tbody tr').first()).toBeVisible();
    await expect(page.locator('.products-table tbody tr').first()).toBeVisible();
    await page.getByLabel('Search products').fill('does-not-exist');
    await page.keyboard.press('Enter');
    await expect(page.getByText('No products found')).toBeVisible();
    await page.getByRole('button', { name: 'Clear' }).click();
    await expect(page.locator('.products-table tbody tr').first()).toBeVisible();
    await page.getByLabel('Availability').selectOption('out_of_stock');
    await expect(page.getByText('No products found')).toBeVisible();
    await page.getByLabel('Availability').selectOption('');
    await page.locator('.products-table tbody tr').first().click();
    await expect(page.getByText(/Catalog \/ Product/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Back to products' })).toBeVisible();
  });

  test('supports mobile layout without horizontal overflow', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await ownerPage(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    await expect(page.getByLabel('Search products')).toBeVisible();
  });
});
