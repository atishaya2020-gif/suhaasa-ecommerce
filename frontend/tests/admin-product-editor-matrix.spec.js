import { test, expect } from '@playwright/test';
import { ADMIN_USERNAME, ADMIN_PASSWORD } from './admin-fixtures.js';

const combinations = [
  ['Midnight Graphite', 'dark', 1440],
  ['Midnight Graphite', 'dark', 768],
  ['Midnight Graphite', 'dark', 375],
  ['Elegant Ivory', 'light', 1440],
  ['Elegant Ivory', 'light', 768],
  ['Elegant Ivory', 'light', 375],
];

async function openEditor(page, colorScheme, width) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(theme => localStorage.setItem('svaasa-admin-theme', theme), colorScheme);
  await page.goto('/admin-app/login');
  await page.getByLabel('Username').fill(ADMIN_USERNAME);
  await page.getByLabel('Password').fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: /Enter administration/i }).click();
  await expect(page.getByRole('heading', { name: /Good (morning|afternoon|evening)/i })).toBeVisible();
  await page.emulateMedia({ colorScheme });
  await page.goto('/admin-app/products');
  await expect(page.getByRole('heading', { name: 'Products' })).toBeVisible();
  await page.locator('.products-table tbody tr').filter({ hasText: 'PW-BASE-001' }).first().click();
  await page.getByRole('button', { name: 'Edit product' }).click();
  await expect(page.getByRole('heading', { name: 'Edit Product' })).toBeVisible();
}

for (const [themeName, colorScheme, width] of combinations) {
  test(`${themeName} product editor at ${width}px`, async ({ page }) => {
    await openEditor(page, colorScheme, width);
    await expect(page.getByLabel('Product name')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Variants' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Inventory adjustment' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Product images' })).toBeVisible();
    await expect(page.getByLabel('Quantity change')).toBeVisible();
    await expect(page.getByLabel('Upload additional images')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save changes' }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save changes' }).first()).toBeEnabled();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
    await page.screenshot({ path: `test-results/product-editor-${colorScheme}-${width}.png`, fullPage: true });
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Edit Product' })).toBeVisible();
  });
}
